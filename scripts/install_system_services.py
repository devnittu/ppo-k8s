#!/usr/bin/env python3
"""Install Autoscaler Control Plane as persistent systemd system services (under PID 1)."""

import os
import subprocess
from pathlib import Path

SYSTEMD_DIR = Path("/etc/systemd/system")
USER_DIR = Path("/home/itinn/.config/systemd/user")

services = [
    "autoscaler-prometheus.service",
    "autoscaler-controller.service",
    "autoscaler-dashboard.service"
]

for s_name in services:
    src_file = USER_DIR / s_name
    if not src_file.exists():
        continue
    content = src_file.read_text()
    
    # Add User=itinn if not present
    if "User=" not in content:
        content = content.replace("[Service]\n", "[Service]\nUser=itinn\n")
        
    # Replace default.target with multi-user.target
    content = content.replace("WantedBy=default.target", "WantedBy=multi-user.target")
    
    dst_file = SYSTEMD_DIR / s_name
    dst_file.write_text(content)
    print(f"Installed {dst_file}")

# Disable user-level ones to avoid collision
subprocess.run(["systemctl", "--user", "stop"] + [s.replace(".service", "") for s in services], check=False)
subprocess.run(["systemctl", "--user", "disable"] + [s.replace(".service", "") for s in services], check=False)

# Enable and start system-level ones
subprocess.run(["systemctl", "daemon-reload"], check=True)
for s_name in services:
    s_base = s_name.replace(".service", "")
    subprocess.run(["systemctl", "enable", "--now", s_base], check=True)
    print(f"Enabled and started {s_base}")

print("\nAll services installed and started as system daemons under PID 1!")
