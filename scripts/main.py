#!/usr/bin/env python3
"""
XR BGP Neighbor Check — IAG Python Service

Connects to a Cisco IOS-XR device via Netmiko, runs 'show bgp ipv4 unicast summary',
and returns a JSON report with BGP neighbor states.

Inputs (via IAG decorator → argparse):
  --device_ip       Target device IP
  --device_type     Netmiko device type (default: cisco_xr)

Credentials (via IAG secrets → env vars):
  DEVICE_USERNAME   SSH username
  DEVICE_PASSWORD   SSH password
"""

import argparse
import json
import os
import re
import sys

from netmiko import ConnectHandler, NetmikoTimeoutException, NetmikoAuthenticationException


def parse_bgp_summary(raw: str) -> list:
    """Parse 'show bgp ipv4 unicast summary' output into structured data."""
    neighbors = []
    # Match lines like: 10.0.0.1  4  65001  ...  0  0  0  Established
    # IOS-XR format: Neighbor  Spk  AS  MsgRcvd  MsgSent  TblVer  InQ  OutQ  Up/Down  St/PfxRcd
    for line in raw.splitlines():
        line = line.strip()
        # Skip header/separator lines
        if not line or line.startswith("Neighbor") or line.startswith("BGP") or line.startswith("Process"):
            continue
        parts = line.split()
        if len(parts) >= 10:
            # Check if first field looks like an IP
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", parts[0]):
                neighbor = {
                    "neighbor_ip": parts[0],
                    "speaker": parts[1],
                    "remote_as": parts[2],
                    "messages_received": int(parts[3]) if parts[3].isdigit() else 0,
                    "messages_sent": int(parts[4]) if parts[4].isdigit() else 0,
                    "up_down": parts[8],
                    "state_pfx_received": parts[9],
                }
                # Determine if neighbor is established
                neighbor["is_established"] = parts[9].isdigit()
                neighbors.append(neighbor)
    return neighbors


def main():
    parser = argparse.ArgumentParser(description="XR BGP Neighbor Check")
    parser.add_argument("--device_ip", required=True, help="Target device IP")
    parser.add_argument("--device_type", default="cisco_xr", help="Netmiko device type")
    args = parser.parse_args()

    username = os.environ.get("DEVICE_USERNAME")
    password = os.environ.get("DEVICE_PASSWORD")
    if not username or not password:
        print(json.dumps({"success": False, "error": "DEVICE_USERNAME and DEVICE_PASSWORD env vars required"}))
        sys.exit(1)

    report = {
        "success": True,
        "device_ip": args.device_ip,
        "device_type": args.device_type,
        "neighbors": [],
        "summary": {
            "total": 0,
            "established": 0,
            "down": 0,
        },
    }

    try:
        device = {
            "device_type": args.device_type,
            "host": args.device_ip,
            "username": username,
            "password": password,
            "timeout": 30,
        }
        conn = ConnectHandler(**device)
        output = conn.send_command("show bgp ipv4 unicast summary", read_timeout=30)
        conn.disconnect()

        neighbors = parse_bgp_summary(output)
        report["neighbors"] = neighbors
        report["summary"]["total"] = len(neighbors)
        report["summary"]["established"] = sum(1 for n in neighbors if n["is_established"])
        report["summary"]["down"] = sum(1 for n in neighbors if not n["is_established"])
        report["raw_output"] = output

    except NetmikoTimeoutException:
        report["success"] = False
        report["error"] = f"Connection timed out to {args.device_ip}"
    except NetmikoAuthenticationException:
        report["success"] = False
        report["error"] = f"Authentication failed for {args.device_ip}"
    except Exception as e:
        report["success"] = False
        report["error"] = str(e)

    print(json.dumps(report))


if __name__ == "__main__":
    main()
