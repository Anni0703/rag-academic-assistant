#!/usr/bin/env bash
# =============================================================================
#  Install or update the Academic Query Assistant on an Ubuntu server
#  (tested on Ubuntu 24.04; works on a 1 GB machine).
#
#    sudo bash deploy/setup.sh <web address>
#    e.g. sudo bash deploy/setup.sh dbuu-assistant.centralindia.cloudapp.azure.com
#
#  Run it from the unpacked project folder. It installs Python packages, Tesseract
#  (OCR) and Caddy (HTTPS), copies the app to /opt/rag-assistant, keeps any existing
#  data and .env there, and starts the app as a service behind HTTPS.
#  Running it again updates the code and keeps the data.
# =============================================================================
set -euo pipefail

DOMAIN="${1:?Give the web address, e.g. sudo bash deploy/setup.sh myname.centralindia.cloudapp.azure.com}"
APP_DIR=/opt/rag-assistant
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "Please run with sudo."; exit 1; }

step() { echo; echo "==> $*"; }

step "Swap space (keeps a 1 GB server stable)"
if ! swapon --show | grep -q '/swapfile'; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

step "System packages: Python, Tesseract OCR, Caddy"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip tesseract-ocr caddy >/dev/null

step "Application files -> $APP_DIR"
id -u assistant >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/rag-assistant \
  --shell /usr/sbin/nologin assistant
mkdir -p "$APP_DIR"
for item in app scripts knowledge_base deploy run.py requirements-deploy.txt README.md; do
  [ -e "$SRC_DIR/$item" ] || continue
  rm -rf "${APP_DIR:?}/$item"
  cp -a "$SRC_DIR/$item" "$APP_DIR/$item"
done
if [ ! -f "$APP_DIR/data/app.db" ] && [ -d "$SRC_DIR/data" ]; then
  echo "   first install: copying the documents, passages, accounts and question log"
  mkdir -p "$APP_DIR/data" && cp -a "$SRC_DIR/data/." "$APP_DIR/data/"
fi
mkdir -p "$APP_DIR/data"

step "Settings (.env)"
if [ ! -f "$APP_DIR/.env" ]; then
  if [ -f "$SRC_DIR/.env" ]; then cp "$SRC_DIR/.env" "$APP_DIR/.env"; else cp "$SRC_DIR/.env.example" "$APP_DIR/.env" 2>/dev/null || touch "$APP_DIR/.env"; fi
fi
# Production values: lightweight embeddings, no auto-reload, no legacy admin header,
# per-visitor question limits. Other settings (LLM key etc.) are kept as they are.
python3 - "$APP_DIR/.env" <<'PY'
import sys, re
path = sys.argv[1]
wanted = {
    "EMBEDDING_BACKEND": "onnx", "ONNX_THREADS": "2",
    "HOST": "127.0.0.1", "PORT": "8000", "RELOAD": "false",
    "ALLOW_ADMIN_KEY_HEADER": "false", "SEED_SAMPLE_DOCS": "false",
    "QUESTIONS_PER_MINUTE": "5", "QUESTIONS_PER_DAY": "40", "OCR_ENABLED": "true",
}
lines = open(path).read().splitlines()
seen = set()
for i, line in enumerate(lines):
    m = re.match(r"\s*([A-Z_]+)\s*=", line)
    if m and m.group(1) in wanted:
        lines[i] = f"{m.group(1)}={wanted[m.group(1)]}"
        seen.add(m.group(1))
lines += ["", "# Server settings (deploy/setup.sh)"] + [f"{k}={v}" for k, v in wanted.items() if k not in seen]
open(path, "w").write("\n".join(lines) + "\n")
PY
grep -q '^LLM_API_KEY=.\+' "$APP_DIR/.env" || echo "   NOTE: LLM_API_KEY is empty in $APP_DIR/.env - answers will show passages only."

step "Python environment (no PyTorch)"
[ -x "$APP_DIR/venv/bin/python" ] || python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install -q --upgrade pip
"$APP_DIR/venv/bin/pip" install -q -r "$APP_DIR/requirements-deploy.txt"
chown -R assistant:assistant "$APP_DIR"
chmod 600 "$APP_DIR/.env"

step "Embedding model (ONNX, about 90 MB, once)"
sudo -u assistant -H bash -c "cd '$APP_DIR' && EMBEDDING_BACKEND=onnx venv/bin/python scripts/get_onnx_model.py"

step "Service: rag-assistant"
cat > /etc/systemd/system/rag-assistant.service <<UNIT
[Unit]
Description=RAG Academic Query Assistant
After=network-online.target
Wants=network-online.target

[Service]
User=assistant
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/venv/bin/python run.py
Environment=PYTHONUNBUFFERED=1
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q rag-assistant
systemctl restart rag-assistant

step "HTTPS: Caddy for https://$DOMAIN"
cat > /etc/caddy/Caddyfile <<CADDY
$DOMAIN {
    encode gzip
    request_body {
        max_size 30MB
    }
    reverse_proxy 127.0.0.1:8000
}
CADDY
systemctl enable -q caddy
systemctl restart caddy

step "Waiting for the app to start"
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/api/health 2>/dev/null | grep -q '"ready":true'; then break; fi
  sleep 3
done
curl -fsS http://127.0.0.1:8000/api/health | head -c 300; echo
echo
echo "Done. Open https://$DOMAIN  (the HTTPS certificate can take a minute on first start)."
echo "Logs: sudo journalctl -u rag-assistant -f"
