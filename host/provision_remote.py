#!/usr/bin/env python3
"""Provision Auth Token, VPS endpoint, and Wi-Fi (PSK + Enterprise 802.1X eduroam) to Spacelink over USB.
Never logs or prints passwords or tokens.
"""
from __future__ import annotations

import argparse
import getpass
import glob
import os
import re
import struct
import subprocess
import time
from pathlib import Path

import serial

MAGIC = b"SLV1"
PKT_NET_INFO = 0x0B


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


def find_port(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    by_id = sorted(glob.glob("/dev/serial/by-id/usb-Espressif*"))
    if by_id:
        return os.path.realpath(by_id[0])
    acm = sorted(glob.glob("/dev/ttyACM*"))
    if acm:
        return acm[0]
    raise RuntimeError("No Spacelink USB serial device found (/dev/ttyACM0)")


def get_active_wifi_dev() -> str:
    try:
        out = subprocess.check_output(
            ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev"], text=True
        )
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) >= 3 and parts[1] == "wifi" and parts[2] == "connected":
                return parts[0]
    except Exception:
        pass
    return ""


def get_local_lan_ip() -> str:
    # Prefer active Wi-Fi interface IPv4 directly (never return Mihomo TUN 198.18.x.x)
    dev = get_active_wifi_dev()
    if dev:
        try:
            out = subprocess.check_output(
                ["ip", "-4", "-o", "addr", "show", "dev", dev], text=True
            )
            m = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", out)
            if m and not m.group(1).startswith("198.18."):
                return m.group(1)
        except Exception:
            pass
    try:
        out = subprocess.check_output(["ip", "-4", "-o", "addr", "show", "scope", "global"], text=True)
        for line in out.splitlines():
            if "Mihomo" in line or "docker" in line or "tailscale" in line:
                continue
            m = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", line)
            if m and not m.group(1).startswith(("198.18.", "127.")):
                return m.group(1)
    except Exception:
        pass
    return ""


def get_active_wifi_profile() -> dict[str, str]:
    """Read active NetworkManager Wi-Fi connection (PSK or WPA2-Enterprise) in memory."""
    out = subprocess.check_output(["nmcli", "-t", "-f", "NAME,TYPE", "con", "show", "--active"], text=True)
    for line in out.splitlines():
        parts = line.rsplit(":", 1)
        if len(parts) == 2 and parts[1] == "802-11-wireless":
            con = parts[0]

            def g(field: str) -> str:
                try:
                    return subprocess.check_output(
                        ["nmcli", "-s", "-g", field, "con", "show", con],
                        text=True,
                        stderr=subprocess.DEVNULL,
                    ).strip()
                except Exception:
                    return ""

            ssid = g("802-11-wireless.ssid")
            key_mgmt = g("802-11-wireless-security.key-mgmt")
            if key_mgmt == "wpa-eap":
                eap = g("802-1x.eap").lower()
                p2 = g("802-1x.phase2-auth").lower()
                method = "0"  # TTLS+MSCHAPv2 / auto
                if eap == "peap":
                    method = "1"
                elif eap == "ttls" and p2 == "pap":
                    method = "2"
                return {
                    "type": "eap",
                    "ssid": ssid,
                    "identity": g("802-1x.identity"),
                    "password": g("802-1x.password"),
                    "method": method,
                }
            return {
                "type": "psk",
                "ssid": ssid,
                "password": g("802-11-wireless-security.psk"),
            }
    return {}


def query_net_info(ser: serial.Serial, timeout_s: float = 1.5) -> str:
    ser.reset_input_buffer()
    ser.write(b"SLV:NET?\n")
    ser.flush()
    buf = bytearray()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        chunk = ser.read(256)
        if chunk:
            buf.extend(chunk)
            while True:
                idx = buf.find(MAGIC)
                if idx < 0:
                    if len(buf) > 3:
                        del buf[:-3]
                    break
                if idx > 0:
                    del buf[:idx]
                if len(buf) < 9:
                    break
                ptype = buf[4]
                plen = struct.unpack_from("<H", buf, 5)[0]
                total = 9 + plen
                if len(buf) < total:
                    break
                frame = bytes(buf[:total])
                del buf[:total]
                got_crc = struct.unpack_from("<H", frame, 7 + plen)[0]
                if crc16_ccitt(frame[4 : 7 + plen]) != got_crc:
                    continue
                if ptype == PKT_NET_INFO:
                    return frame[7 : 7 + plen].decode("utf-8", errors="replace")
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision Spacelink v5.1 remote & Wi-Fi credentials over USB")
    parser.add_argument("--port", help="Serial port")
    parser.add_argument("--vps", default=os.environ.get("SPACELINK_VPS", ""), help="VPS host:port (optional)")
    parser.add_argument("--sync-home-wifi", action="store_true", help="Alias for --sync-active-wifi")
    parser.add_argument("--sync-active-wifi", action="store_true", help="Sync active laptop Wi-Fi (PSK or Enterprise eduroam)")
    parser.add_argument("--iphone-ssid", help="Hotspot SSID for slot 1")
    parser.add_argument("--iphone-pass", help="Hotspot password (or omit to prompt securely)")
    parser.add_argument("--prompt-iphone", action="store_true", help="Prompt for hotspot SSID & hidden password")
    parser.add_argument("--wait-wifi", type=int, default=0, help="Wait up to N seconds for card Wi-Fi IP and print status")
    parser.add_argument("--status-only", action="store_true", help="Only query SLV:NET? status without writing NVS")
    args = parser.parse_args()

    token_file = Path.home() / ".config" / "spacelink-voice" / "auth_token"
    if not token_file.exists():
        raise RuntimeError(f"Missing auth token file: {token_file}")
    token = token_file.read_text(encoding="utf-8").strip()

    iphone_ssid = args.iphone_ssid or ""
    iphone_pass = args.iphone_pass or ""
    if args.prompt_iphone and not iphone_ssid:
        iphone_ssid = input("Hotspot SSID: ").strip()
    if iphone_ssid and not iphone_pass:
        iphone_pass = getpass.getpass(f"Password for {iphone_ssid!r} (hidden): ")

    port = find_port(args.port)
    lan_ip = get_local_lan_ip()

    was_active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", "spacelink-voice.service"]).returncode == 0
    if was_active:
        subprocess.run(["systemctl", "--user", "stop", "spacelink-voice.service"], check=False)
        time.sleep(0.4)

    try:
        ser = serial.Serial(port=None, baudrate=115200, timeout=0.2, write_timeout=1.0)
        ser.dtr = False
        ser.rts = False
        ser.port = port
        with ser:
            time.sleep(0.25)
            if not args.status_only:
                if lan_ip:
                    ser.write(f"SLV:HOST:{lan_ip}\n".encode("ascii"))
                    ser.flush()
                    time.sleep(0.08)
                    print(f"Synced LAN Host IP: {lan_ip}")
                ser.write(f"SLV:AUTH:{token}\n".encode("ascii"))
                ser.flush()
                time.sleep(0.08)
                if args.vps:
                    ser.write(f"SLV:VPS:{args.vps}\n".encode("ascii"))
                    ser.flush()
                    time.sleep(0.08)
                if args.sync_active_wifi or args.sync_home_wifi:
                    prof = get_active_wifi_profile()
                    if prof.get("type") == "eap" and prof.get("ssid") and prof.get("identity") and prof.get("password"):
                        cmd = f"SLV:EAP:{prof['ssid']}\t{prof['identity']}\t{prof['password']}\t{prof['method']}\n"
                        ser.write(cmd.encode("utf-8"))
                        ser.flush()
                        time.sleep(0.2)
                        print(f"Synced Enterprise Wi-Fi slot 2: {prof['ssid']!r} (identity={prof['identity']!r}, password not logged)")
                    elif prof.get("type") == "psk" and prof.get("ssid"):
                        cmd = f"SLV:WIFI:{prof['ssid']}\t{prof['password']}\n"
                        ser.write(cmd.encode("utf-8"))
                        ser.flush()
                        time.sleep(0.2)
                        print(f"Synced Home Wi-Fi slot 0: {prof['ssid']!r} (password not logged)")
                    else:
                        print("Warning: Could not read active Wi-Fi profile from NetworkManager.")
                if iphone_ssid:
                    ser.write(f"SLV:WIFI2:{iphone_ssid}\t{iphone_pass}\n".encode("utf-8"))
                    ser.flush()
                    time.sleep(0.15)
                    print(f"Synced Hotspot slot 1: {iphone_ssid!r} (password not logged)")
                print(f"Provisioned Auth Token + VPS ({args.vps}) to {port}!")

            if args.status_only or args.wait_wifi > 0:
                deadline = time.monotonic() + max(args.wait_wifi, 2)
                last_info = ""
                while True:
                    info = query_net_info(ser, timeout_s=1.2)
                    if info:
                        last_info = info
                        if args.status_only or "got_ip=1" in info:
                            break
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(1.0)
                print(f"Card Net Status: {last_info or '(no response)'}")
    finally:
        if was_active:
            subprocess.run(["systemctl", "--user", "start", "spacelink-voice.service"], check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
