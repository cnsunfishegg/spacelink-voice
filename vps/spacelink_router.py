#!/usr/bin/env python3
"""Spacelink Multi-Computer VPS Router (asyncio, stdlib-only).

Listens on 0.0.0.0:18765, verifies the card's 32-char PKT_AUTH (0x0A) first frame,
and transparently routes the card to one of multiple backend computers connected
via loopback SSH reverse tunnels (MAC:18801, LNX:18802, WIN:18803, ...).

Card presses Long-DOWN -> sends PKT_TARGET_NEXT (0x0D) -> router switches live
to the next online computer, replays PKT_AUTH to it, and notifies card via
`SLV:TGT:<NAME>:<ONLINE_COUNT>\n`.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import signal
import struct
import sys
from pathlib import Path

MAGIC = b"SLV1"
PKT_AUTH = 0x0A
PKT_TARGET_NEXT = 0x0D

DEFAULT_BACKENDS = [
    ("MAC", "127.0.0.1", 18801),
    ("LNX", "127.0.0.1", 18802),
    ("WIN", "127.0.0.1", 18803),
]
# Primary computers always included in manual Long-DOWN rotation even when sleeping;
# WIN is automatically included whenever its tunnel is online.
PRIMARY_TARGETS = ("MAC", "LNX")

LISTEN_HOST = os.environ.get("SLV_ROUTER_HOST", "0.0.0.0")
LISTEN_PORT = int(os.environ.get("SLV_ROUTER_PORT", "18765"))
TOKEN_FILE = Path(os.environ.get("SLV_TOKEN_FILE", "/opt/spacelink-router/auth_token"))
STATE_FILE = Path(os.environ.get("SLV_STATE_FILE", "/opt/spacelink-router/state.json"))


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def load_token() -> bytes:
    tok = TOKEN_FILE.read_text(encoding="utf-8").strip().encode("ascii")
    if len(tok) < 16:
        raise RuntimeError(f"Invalid auth_token in {TOKEN_FILE}")
    return tok


def load_preferred_target() -> str:
    try:
        if STATE_FILE.exists():
            return str(json.loads(STATE_FILE.read_text(encoding="utf-8")).get("target", "MAC"))
    except Exception:
        pass
    return "MAC"


def save_preferred_target(name: str) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps({"target": name}), encoding="utf-8")
    except Exception:
        pass


async def read_first_auth_frame(reader: asyncio.StreamReader, expected_token: bytes) -> bytes | None:
    """Read and strictly validate the initial SLV1 PKT_AUTH frame."""
    body = bytes((PKT_AUTH, len(expected_token) & 0xFF, (len(expected_token) >> 8) & 0xFF)) + expected_token
    expected = MAGIC + body + struct.pack("<H", crc16_ccitt(body))
    try:
        raw = await asyncio.wait_for(reader.readexactly(len(expected)), timeout=4.0)
    except Exception:
        return None
    if hmac.compare_digest(raw, expected):
        return raw
    return None


async def _probe_single_backend(
    name: str, host: str, port: int, auth_frame: bytes
) -> tuple[str, str, int] | None:
    """Verify not just an open SSH tunnel port, but a live voice_daemon answering SLV:PING."""
    w: asyncio.StreamWriter | None = None
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=0.6)
        w.write(auth_frame)
        await w.drain()
        data = await asyncio.wait_for(r.read(256), timeout=1.5)
        if b"SLV:PING" in data:
            return (name, host, port)
        return None
    except Exception:
        return None
    finally:
        if w is not None:
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass


async def probe_online_backends(auth_frame: bytes) -> list[tuple[str, str, int]]:
    results = await asyncio.gather(
        *(_probe_single_backend(n, h, p, auth_frame) for n, h, p in DEFAULT_BACKENDS),
        return_exceptions=False,
    )
    return [x for x in results if x is not None]


class CardRouterSession:
    def __init__(
        self,
        card_r: asyncio.StreamReader,
        card_w: asyncio.StreamWriter,
        auth_frame: bytes,
        peer: str,
    ) -> None:
        self.card_r = card_r
        self.card_w = card_w
        self.auth_frame = auth_frame
        self.peer = peer
        self.be_r: asyncio.StreamReader | None = None
        self.be_w: asyncio.StreamWriter | None = None
        self.be_task: asyncio.Task | None = None
        self.standby_task: asyncio.Task | None = None
        self.switch_lock = asyncio.Lock()
        self.cur_target: str = load_preferred_target()
        if not any(n == self.cur_target for n, _, _ in DEFAULT_BACKENDS):
            self.cur_target = DEFAULT_BACKENDS[0][0]
        self.target_online: bool = False
        self.closed = False

    async def send_card_line(self, line: str) -> None:
        if self.closed:
            return
        try:
            self.card_w.write((line + "\n").encode("utf-8"))
            await self.card_w.drain()
        except Exception:
            pass

    async def _stop_standby(self) -> None:
        if self.standby_task:
            self.standby_task.cancel()
            try:
                await self.standby_task
            except BaseException:
                pass
            self.standby_task = None

    async def _close_backend(self) -> None:
        await self._stop_standby()
        if self.be_task:
            self.be_task.cancel()
            try:
                await self.be_task
            except BaseException:
                pass
            self.be_task = None
        if self.be_w:
            try:
                self.be_w.close()
                await self.be_w.wait_closed()
            except Exception:
                pass
            self.be_w = None
        self.be_r = None
        self.target_online = False

    async def _backend_to_card_loop(self, name: str, br: asyncio.StreamReader) -> None:
        was_cancelled = False
        try:
            while not self.closed:
                try:
                    data = await asyncio.wait_for(br.read(4096), timeout=15.0)
                except asyncio.TimeoutError:
                    print(f"[ROUTER] Backend {name} silent/sleeping >15s for {self.peer}", flush=True)
                    break
                if not data:
                    print(f"[ROUTER] Backend {name} closed connection for {self.peer}", flush=True)
                    break
                self.card_w.write(data)
                await self.card_w.drain()
        except asyncio.CancelledError:
            was_cancelled = True
            raise
        except Exception as exc:
            print(f"[ROUTER] Backend {name} -> card error: {exc}", flush=True)
        finally:
            if not was_cancelled and not self.closed and self.cur_target == name:
                # Never auto-switch to another computer! Show sleeping/offline state & wait for THIS PC to wake.
                asyncio.create_task(self._mark_target_sleeping(name))

    async def _mark_target_sleeping(self, name: str) -> None:
        async with self.switch_lock:
            if self.closed or self.cur_target != name:
                return
            await self._close_backend()
            await self._enter_sleeping_state_locked(name)

    async def _enter_sleeping_state_locked(self, name: str) -> None:
        self.target_online = False
        print(f"[ROUTER] {self.peer} target {name} is SLEEPING/OFFLINE (staying on {name}, no auto-switch)", flush=True)
        # Keep top-left clearly showing VPS:<NAME>-OFF and show red sleeping hint on screen
        await self.send_card_line(f"SLV:TGT:{name}-OFF:1")
        await self.send_card_line(f"SLV:ERR:{name} sleeping (Hold DN)")
        self.standby_task = asyncio.create_task(self._standby_watch_loop(name))

    async def _standby_watch_loop(self, name: str) -> None:
        """Keep card VPS link alive while target PC sleeps, and auto-reconnect ONLY when THIS same PC wakes."""
        entry = next((x for x in DEFAULT_BACKENDS if x[0] == name), None)
        if entry is None:
            return
        _, host, port = entry
        tick = 0
        try:
            while not self.closed and self.cur_target == name and not self.target_online:
                await self.send_card_line("SLV:PING")
                await asyncio.sleep(2.5)
                tick += 1
                if tick % 2 == 0:
                    alive = await _probe_single_backend(name, host, port, self.auth_frame)
                    if alive is not None and not self.closed and self.cur_target == name:
                        print(f"[ROUTER] {name} woke up! Reconnecting {self.peer} -> {name}", flush=True)
                        asyncio.create_task(self.connect_backend(prefer_next=False))
                        return
        except asyncio.CancelledError:
            return

    async def connect_backend(self, prefer_next: bool = False) -> bool:
        async with self.switch_lock:
            return await self._connect_backend_locked(prefer_next=prefer_next)

    async def _connect_backend_locked(self, prefer_next: bool = False) -> bool:
        await self._close_backend()

        # Build manual rotation list: MAC, LNX, plus any other listening PC (e.g. WIN)
        cycle_names = list(PRIMARY_TARGETS)
        for n, h, p in DEFAULT_BACKENDS:
            if n not in cycle_names:
                try:
                    _, tw = await asyncio.wait_for(asyncio.open_connection(h, p), timeout=0.15)
                    tw.close()
                    cycle_names.append(n)
                except Exception:
                    pass
        if self.cur_target not in cycle_names:
            cycle_names.append(self.cur_target)

        if prefer_next:
            idx = (cycle_names.index(self.cur_target) + 1) % len(cycle_names)
            target_name = cycle_names[idx]
        else:
            target_name = self.cur_target

        self.cur_target = target_name
        save_preferred_target(target_name)

        entry = next((x for x in DEFAULT_BACKENDS if x[0] == target_name), None)
        if entry is None:
            await self._enter_sleeping_state_locked(target_name)
            return False

        name, host, port = entry
        bw: asyncio.StreamWriter | None = None
        try:
            br, bw = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=1.5)
            sock = bw.get_extra_info("socket")
            if sock is not None:
                import socket as _s
                sock.setsockopt(_s.IPPROTO_TCP, _s.TCP_NODELAY, 1)
            bw.write(self.auth_frame)
            await bw.drain()
            first_data = await asyncio.wait_for(br.read(512), timeout=1.8)
            if not first_data or b"SLV:PING" not in first_data:
                raise RuntimeError("no SLV:PING after auth")
        except Exception as exc:
            print(f"[ROUTER] Target {name} ({host}:{port}) sleeping/unavailable: {exc}", flush=True)
            if bw is not None:
                try:
                    bw.close()
                    await bw.wait_closed()
                except Exception:
                    pass
            await self._enter_sleeping_state_locked(target_name)
            return False

        self.be_r = br
        self.be_w = bw
        self.target_online = True
        print(f"[ROUTER] {self.peer} -> {name} ({host}:{port}) [targets={','.join(cycle_names)}]", flush=True)
        await self.send_card_line(f"SLV:TGT:{name}:{len(cycle_names)}")
        try:
            self.card_w.write(first_data)
            await self.card_w.drain()
        except Exception:
            pass
        self.be_task = asyncio.create_task(self._backend_to_card_loop(name, br))
        return True

    async def run(self) -> None:
        await self.connect_backend(prefer_next=False)
        rx_buf = bytearray()
        try:
            while not self.closed:
                data = await self.card_r.read(4096)
                if not data:
                    break
                rx_buf.extend(data)
                # Parse SLV1 frames so we can intercept PKT_TARGET_NEXT (0x0D) cleanly
                # and forward all other frames verbatim to the active backend!
                while True:
                    idx = rx_buf.find(MAGIC)
                    if idx < 0:
                        if len(rx_buf) > 3:
                            del rx_buf[:-3]
                        break
                    if idx > 0:
                        del rx_buf[:idx]
                    if len(rx_buf) < 9:
                        break
                    ptype = rx_buf[4]
                    plen = rx_buf[5] | (rx_buf[6] << 8)
                    if plen > 2048:
                        del rx_buf[:1]
                        continue
                    total = 9 + plen
                    if len(rx_buf) < total:
                        break
                    frame = bytes(rx_buf[:total])
                    del rx_buf[:total]
                    body = frame[4 : 7 + plen]
                    rx_crc = frame[7 + plen] | (frame[8 + plen] << 8)
                    if rx_crc != crc16_ccitt(body):
                        continue

                    if ptype == PKT_TARGET_NEXT:
                        print(f"[ROUTER] {self.peer} requested manual target switch!", flush=True)
                        await self.connect_backend(prefer_next=True)
                        continue

                    if self.be_w is not None and self.target_online:
                        try:
                            self.be_w.write(frame)
                            await self.be_w.drain()
                        except Exception:
                            asyncio.create_task(self._mark_target_sleeping(self.cur_target))
                    elif ptype in (0x03, 0x07):  # PKT_END or PKT_CONFIRM while target PC is sleeping
                        await self.send_card_line(f"SLV:ERR:{self.cur_target} sleeping (Hold DN)")
        except Exception as exc:
            print(f"[ROUTER] Card {self.peer} error: {exc}", flush=True)
        finally:
            self.closed = True
            await self._close_backend()
            try:
                self.card_w.close()
                await self.card_w.wait_closed()
            except Exception:
                pass
            print(f"[ROUTER] Card disconnected: {self.peer}", flush=True)


async def main() -> None:
    expected_token = load_token()
    print(
        f"[ROUTER] Spacelink Multi-Host Router listening on {LISTEN_HOST}:{LISTEN_PORT} "
        f"(backends: {', '.join(f'{n}:{p}' for n, _, p in DEFAULT_BACKENDS)})",
        flush=True,
    )

    active_sessions: set[CardRouterSession] = set()

    async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer_info = writer.get_extra_info("peername")
        peer = f"{peer_info[0]}:{peer_info[1]}" if peer_info else "?"
        sock = writer.get_extra_info("socket")
        if sock is not None:
            import socket as _s
            sock.setsockopt(_s.IPPROTO_TCP, _s.TCP_NODELAY, 1)

        auth_frame = await read_first_auth_frame(reader, expected_token)
        if auth_frame is None:
            print(f"[ROUTER][AUTH] Rejected unauthenticated client: {peer}", flush=True)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            return

        print(f"[ROUTER][AUTH] Card verified: {peer}", flush=True)
        sess = CardRouterSession(reader, writer, auth_frame, peer)
        active_sessions.add(sess)
        try:
            await sess.run()
        finally:
            active_sessions.discard(sess)

    server = await asyncio.start_server(handle_client, LISTEN_HOST, LISTEN_PORT)
    stop_ev = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_ev.set)
        except NotImplementedError:
            pass
    try:
        await stop_ev.wait()
    finally:
        server.close()
        for sess in list(active_sessions):
            sess.closed = True
            try:
                sess.card_w.close()
            except Exception:
                pass
            if sess.be_w is not None:
                try:
                    sess.be_w.close()
                except Exception:
                    pass
        try:
            await asyncio.wait_for(server.wait_closed(), timeout=1.5)
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())
