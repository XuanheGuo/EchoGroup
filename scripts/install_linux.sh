#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run as root: sudo bash scripts/install_linux.sh"
  exit 1
fi

python_bin="${PYTHON_BIN:-python3}"
"$python_bin" - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11+ is required")
PY

if ! id echogroup >/dev/null 2>&1; then
  useradd --system --home /var/lib/echogroup --shell /usr/sbin/nologin echogroup
fi

install -d -m 0755 /opt/echogroup /opt/echogroup/app /opt/echogroup/scripts
install -d -m 0750 -o echogroup -g echogroup /etc/echogroup
install -d -m 0750 -o echogroup -g echogroup /var/lib/echogroup /var/lib/echogroup/data /var/lib/echogroup/personas /var/lib/echogroup/stickers /var/lib/echogroup/raw_data
install -d -m 0750 -o echogroup -g echogroup /var/log/echogroup

rsync -a --delete \
  --exclude '.git' \
  --exclude '.env' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  --exclude '.pytest_cache' \
  --exclude 'data' \
  --exclude 'raw_data' \
  --exclude 'logs' \
  ./ /opt/echogroup/app/

"$python_bin" -m venv /opt/echogroup/venv
/opt/echogroup/venv/bin/pip install --upgrade pip
/opt/echogroup/venv/bin/pip install /opt/echogroup/app

cp -n /opt/echogroup/app/config/example.yaml /etc/echogroup/config.yaml
cp -n /opt/echogroup/app/.env.example /etc/echogroup/.env
cp /opt/echogroup/app/packaging/systemd/echogroup.service /etc/systemd/system/echogroup.service

chown -R echogroup:echogroup /var/lib/echogroup /var/log/echogroup /etc/echogroup
systemctl daemon-reload

echo "EchoGroup installed."
echo "Next:"
echo "  sudo nano /etc/echogroup/.env"
echo "  sudo systemctl enable --now echogroup"
echo "  sudo systemctl status echogroup"
