#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run as root: sudo bash scripts/uninstall_linux.sh"
  exit 1
fi

systemctl stop echogroup 2>/dev/null || true
systemctl disable echogroup 2>/dev/null || true
rm -f /etc/systemd/system/echogroup.service
systemctl daemon-reload
rm -rf /opt/echogroup

echo "EchoGroup application files removed."
echo "User data was preserved:"
echo "  /var/lib/echogroup"
echo "  /etc/echogroup"
echo "  /var/log/echogroup"
echo "Remove those manually only if you are sure you no longer need them."
