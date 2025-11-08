#!/usr/bin/env python3
"""
Lightweight UDP JSON telemetry sender for Raspberry Pi.
Sends battery percentage and status to a target (laptop) at a fixed interval.

Usage examples:
  python3 telemetry_sender.py --target-ip 192.168.137.1 --target-port 9999 --status "OK"
  python3 telemetry_sender.py --target-ip 192.168.137.1 --interval 1.0 --status "FLIGHT"

Battery source:
- By default, a simulated battery is used (starts at 100% and slowly decreases).
- Optionally, read CPU temperature and include it in the packet.
- You can extend `get_battery_percent()` to query a real sensor (INA219/ADC) if available.
"""
import argparse
import json
import random
import socket
import time
from datetime import datetime
from pathlib import Path


def read_cpu_temp_c() -> float:
    # Standard path on Raspberry Pi OS
    p = Path("/sys/class/thermal/thermal_zone0/temp")
    try:
        v = float(p.read_text().strip()) / 1000.0
        return v
    except Exception:
        return float("nan")


def get_battery_percent(sim_batt: float) -> float:
    """Return current battery percent. Uses simulated value by default."""
    # In real builds, replace this with sensor reading code.
    # Clamp and return
    return max(0.0, min(100.0, sim_batt))


def main():
    ap = argparse.ArgumentParser(description="UDP JSON telemetry sender")
    ap.add_argument("--target-ip", type=str, required=True, help="Laptop IP (e.g., 192.XXX.XXX.X for Windows hotspot)")
    ap.add_argument("--target-port", type=int, default=9999, help="UDP port on laptop (match hi_robust.py --telemetry-port)")
    ap.add_argument("--interval", type=float, default=1.0, help="Send interval seconds")
    ap.add_argument("--status", type=str, default="OK", help="Status string to include in telemetry")
    ap.add_argument("--simulate-drain", type=float, default=0.1, help="Percent per message to decrease simulated battery")
    ap.add_argument("--include-cpu-temp", action="store_true", help="Include CPU temperature in packet")

    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    target = (args.target_ip, args.target_port)

    sim_batt = 100.0

    print(f"[telemetry] Sending to {target} every {args.interval}s; status='{args.status}'")
    try:
        while True:
            sim_batt = max(0.0, sim_batt - args.simulate_drain)
            packet = {
                "ts": datetime.utcnow().isoformat() + "Z",
                "battery": round(get_battery_percent(sim_batt), 1),
                "status": args.status,
            }
            if args.include_cpu_temp:
                packet["temp_c"] = round(read_cpu_temp_c(), 2)

            data = json.dumps(packet).encode("utf-8")
            sock.sendto(data, target)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("Exiting telemetry sender.")
    finally:
        sock.close()


if __name__ == "__main__":
    main()
