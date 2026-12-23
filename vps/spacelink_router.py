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
        self.switch_lock = asyncio.Lock()
        self.cur_target: str = ""
        self.closed = False

    async def send_card_line(self, line: str) -> None:
        if self.closed:
            return
        try:
            self.card_w.write((line + "\n").encode("utf-8"))
            await self.card_w.drain()
        except Exception:
            pass

    async def _close_backend(self) -> None:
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

    async def _backend_to_card_loop(self, name: str, br: asyncio.StreamReader) -> None:
        was_cancelled = False
        try:
            while not self.closed:
                try:
                    data = await asyncio.wait_for(br.read(4096), timeout=15.0)
                except asyncio.TimeoutError:
                    print(f"[ROUTER] Backend {name} silent/frozen >15s for {self.peer}, failing over", flush=True)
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
                # Unexpected backend drop or freeze: attempt automatic failover after brief backoff
                asyncio.create_task(self._failover_after_drop(name))

    async def _failover_after_drop(self, dropped_name: str) -> None:
        await asyncio.sleep(0.5)
        if not self.closed and self.cur_target == dropped_name:
            await self.connect_backend(prefer_next=True)

    async def connect_backend(self, prefer_next: bool = False) -> bool:
        async with self.switch_lock:
            return await self._connect_backend_locked(prefer_next=prefer_next)

    async def _connect_backend_locked(self, prefer_next: bool = False) -> bool:
        await self._close_backend()
        online = await probe_online_backends(self.auth_frame)
        if not online:
            self.cur_target = ""
            await self.send_card_line("SLV:TGT:NONE:0")
            print(f"[ROUTER] No live backend computers for {self.peer}", flush=True)
            return False

        names = [x[0] for x in online]
        if prefer_next and self.cur_target in names:
            idx = (names.index(self.cur_target) + 1) % len(online)
            ordered = online[idx:] + online[:idx]
        else:
            pref = self.cur_target or load_preferred_target()
            pref_idx = next((i for i, x in enumerate(online) if x[0] == pref), 0)
            ordered = online[pref_idx:] + online[:pref_idx]

        for name, host, port in ordered:
            bw: asyncio.StreamWriter | None = None
            try:
                br, bw = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=2.0)
                sock = bw.get_extra_info("socket")
                if sock is not None:
                    import socket as _s
                    sock.setsockopt(_s.IPPROTO_TCP, _s.TCP_NODELAY, 1)
                # Replay verified PKT_AUTH and confirm live SLV:PING before committing!
                bw.write(self.auth_frame)
                await bw.drain()
                first_data = await asyncio.wait_for(br.read(512), timeout=2.0)
                if not first_data:
                    raise RuntimeError("empty response after auth")
            except Exception as exc:
                print(f"[ROUTER] Backend {name} ({host}:{port}) unhealthy: {exc}", flush=True)
                if bw is not None:
                    try:
                        bw.close()
                        await bw.wait_closed()
                    except Exception:
                        pass
                continue

            self.be_r = br
            self.be_w = bw
            self.cur_target = name
            save_preferred_target(name)
            print(f"[ROUTER] {self.peer} -> {name} ({host}:{port}) [online={','.join(names)}]", flush=True)
            await self.send_card_line(f"SLV:TGT:{name}:{len(online)}")
            try:
                self.card_w.write(first_data)
                await self.card_w.drain()
            except Exception:
                pass
            self.be_task = asyncio.create_task(self._backend_to_card_loop(name, br))
            return True

        self.cur_target = ""
        await self.send_card_line("SLV:TGT:NONE:0")
        return False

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
                        print(f"[ROUTER] {self.peer} requested target switch!", flush=True)
                        await self.connect_backend(prefer_next=True)
                        continue

                    if self.be_w is None:
                        await self.connect_backend(prefer_next=False)
                    if self.be_w is not None:
                        try:
                            self.be_w.write(frame)
                            await self.be_w.drain()
                        except Exception:
                            await self.connect_backend(prefer_next=True)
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
