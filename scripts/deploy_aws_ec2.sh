#!/usr/bin/env bash
# Automated single-command deployment script for AWS EC2 (Ubuntu 22.04 / 24.04, amd64 or arm64).
# Installs K3s, Prometheus, Python dependencies, deploys the TaskFlow microservice pod,
# and configures persistent systemd daemons under PID 1.
#
# Usage (as root or via sudo / AWS EC2 User Data):
#   curl -fsSL https://raw.githubusercontent.com/devnittu/ppo-k8s/main/scripts/deploy_aws_ec2.sh | sudo bash
# Or with custom Admin credentials:
#   curl -fsSL https://raw.githubusercontent.com/devnittu/ppo-k8s/main/scripts/deploy_aws_ec2.sh | sudo ADMIN_USERNAME=nitin ADMIN_PASSWORD='StrongPassword#2026' bash

set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/devnittu/ppo-k8s.git}"
BRANCH="${BRANCH:-main}"
APP_DIR="${APP_DIR:-/opt/autoscaler-model}"
VENV_DIR="${VENV_DIR:-/opt/autoscaler-venv}"
PROM_DIR="${PROM_DIR:-/opt/prometheus-bin}"
PROM_VER="${PROM_VER:-2.53.0}"

ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-Admin@2026}"
ADMIN_EMAIL="${ADMIN_EMAIL:-admin@autoscaler.local}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run as root (e.g. sudo bash deploy_aws_ec2.sh)" >&2
  exit 1
fi

ARCH_RAW="$(uname -m)"
case "$ARCH_RAW" in
  x86_64|amd64) PROM_ARCH="amd64" ;;
  aarch64|arm64) PROM_ARCH="arm64" ;;
  *) echo "Unsupported CPU architecture: $ARCH_RAW" >&2; exit 1 ;;
esac

echo "=== [1/6] Installing system prerequisites ==="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git curl tar openssl ca-certificates

echo "=== [2/6] Installing / verifying K3s Kubernetes ==="
if ! command -v k3s >/dev/null 2>&1; then
  curl -sfL https://get.k3s.io | sh -s - --write-kubeconfig-mode 644
else
  mkdir -p /etc/rancher/k3s
  if ! grep -q "write-kubeconfig-mode" /etc/rancher/k3s/config.yaml 2>/dev/null; then
    echo 'write-kubeconfig-mode: "0644"' >> /etc/rancher/k3s/config.yaml
  fi
  chmod 644 /etc/rancher/k3s/k3s.yaml 2>/dev/null || true
  systemctl restart k3s || true
fi

export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
for _ in $(seq 1 30); do
  if kubectl get nodes >/dev/null 2>&1; then
    break
  fi
  sleep 2
done
kubectl get nodes

echo "=== [3/6] Cloning / updating repository ($BRANCH) ==="
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" fetch origin "$BRANCH"
  git -C "$APP_DIR" checkout -f "$BRANCH"
  git -C "$APP_DIR" reset --hard "origin/$BRANCH"
else
  git clone --branch "$BRANCH" --depth 1 "$REPO_URL" "$APP_DIR"
fi

mkdir -p "$APP_DIR/data" "$APP_DIR/.logs" "$APP_DIR/.prometheus-data"

echo "=== [4/6] Setting up Python virtualenv and dependencies ==="
if [[ ! -d "$VENV_DIR" ]]; then
  python3 -m venv "$VENV_DIR"
fi
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch || true
"$VENV_DIR/bin/pip" install --no-cache-dir -r "$APP_DIR/requirements.txt"

echo "=== [5/6] Installing Prometheus v${PROM_VER} (${PROM_ARCH}) ==="
if [[ ! -x "$PROM_DIR/prometheus" ]]; then
  TMP_PROM="$(mktemp -d)"
  curl -fsSL -o "$TMP_PROM/prom.tar.gz" \
    "https://github.com/prometheus/prometheus/releases/download/v${PROM_VER}/prometheus-${PROM_VER}.linux-${PROM_ARCH}.tar.gz"
  tar xzf "$TMP_PROM/prom.tar.gz" -C "$TMP_PROM"
  mkdir -p "$PROM_DIR"
  cp "$TMP_PROM/prometheus-${PROM_VER}.linux-${PROM_ARCH}/prometheus" "$PROM_DIR/prometheus"
  chmod +x "$PROM_DIR/prometheus"
  rm -rf "$TMP_PROM"
fi

sed -i "s|/home/itinn/.kube/config|/etc/rancher/k3s/k3s.yaml|g" "$APP_DIR/prometheus.yml"

echo "=== [6/6] Deploying TaskFlow app in Kubernetes & configuring systemd services ==="
KUBECONFIG=/etc/rancher/k3s/k3s.yaml bash "$APP_DIR/scripts/deploy_k3s.sh"

SECRET_FILE="$APP_DIR/data/.auth_secret"
if [[ ! -s "$SECRET_FILE" ]]; then
  openssl rand -hex 32 > "$SECRET_FILE"
  chmod 600 "$SECRET_FILE"
fi
AUTH_SECRET_KEY="$(cat "$SECRET_FILE")"

cat > /etc/systemd/system/autoscaler-prometheus.service <<EOF
[Unit]
Description=Prometheus Observability Engine for Predictive Autoscaler
After=network.target k3s.service

[Service]
Type=simple
WorkingDirectory=$APP_DIR
ExecStart=$PROM_DIR/prometheus --config.file=$APP_DIR/prometheus.yml --web.listen-address=0.0.0.0:9090 --web.external-url=/prom --web.route-prefix=/prom --storage.tsdb.path=$APP_DIR/.prometheus-data
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/autoscaler-controller.service <<EOF
[Unit]
Description=PPO Controller API for Predictive Autoscaler
After=network.target k3s.service autoscaler-prometheus.service

[Service]
Type=simple
WorkingDirectory=$APP_DIR
Environment="PYTHONPATH=$APP_DIR"
Environment="TARGET_URL=http://127.0.0.1:30081"
Environment="PROMETHEUS_URL=http://127.0.0.1:9090/prom"
Environment="ENABLE_KUBERNETES=true"
Environment="KUBE_API=true"
Environment="KUBE_IN_CLUSTER=false"
Environment="KUBECONFIG=/etc/rancher/k3s/k3s.yaml"
Environment="K8S_NAMESPACE=autoscaling-demo"
Environment="K8S_DEPLOYMENT=demo-app"
Environment="MAX_REPLICAS=6"
Environment="MAX_REQUEST_RATE=600"
Environment="MODEL_PATH=$APP_DIR/results/ppo_sb3.zip"
Environment="FORECAST_ALPHA=100.0"
Environment="FORECAST_LAGS=6"
Environment="FORECAST_WINDOW=0"
ExecStart=$VENV_DIR/bin/python -m uvicorn autoscaler.controller:app --host 0.0.0.0 --port 8003
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/autoscaler-dashboard.service <<EOF
[Unit]
Description=Operations Dashboard & Auth Gateway for Predictive Autoscaler
After=network.target autoscaler-controller.service

[Service]
Type=simple
WorkingDirectory=$APP_DIR
Environment="PYTHONPATH=$APP_DIR"
Environment="TARGET_URL=http://127.0.0.1:30081"
Environment="CONTROLLER_URL=http://127.0.0.1:8003"
Environment="PROMETHEUS_URL=http://127.0.0.1:9090/prom"
Environment="ADMIN_USERNAME=$ADMIN_USERNAME"
Environment="ADMIN_PASSWORD=$ADMIN_PASSWORD"
Environment="ADMIN_EMAIL=$ADMIN_EMAIL"
Environment="AUTH_SECRET_KEY=$AUTH_SECRET_KEY"
ExecStart=$VENV_DIR/bin/python -m uvicorn autoscaler.dashboard_api:app --host 0.0.0.0 --port 8002
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now autoscaler-prometheus autoscaler-controller autoscaler-dashboard
systemctl restart autoscaler-prometheus autoscaler-controller autoscaler-dashboard

for _ in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8002/api/health >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

echo "=== [7/7] Installing & starting Cloudflare HTTPS Quick Tunnel ==="
CLOUDFLARED_BIN="$(command -v cloudflared || true)"
if [[ -z "$CLOUDFLARED_BIN" ]]; then
  CLOUDFLARED_BIN="/usr/local/bin/cloudflared"
  curl -fsSL -o "$CLOUDFLARED_BIN" \
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${PROM_ARCH}"
  chmod +x "$CLOUDFLARED_BIN"
fi

cat > /etc/systemd/system/cloudflared-quick.service <<EOF
[Unit]
Description=Cloudflare Quick Tunnel for Predictive Autoscaler
After=network-online.target autoscaler-dashboard.service
Wants=network-online.target

[Service]
Type=simple
ExecStart=${CLOUDFLARED_BIN} tunnel --no-autoupdate --url http://127.0.0.1:8002
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

TUNNEL_SINCE="$(date '+%Y-%m-%d %H:%M:%S')"
systemctl daemon-reload
systemctl enable --now cloudflared-quick
systemctl restart cloudflared-quick

TUNNEL_URL=""
for _ in $(seq 1 15); do
  TUNNEL_URL="$(journalctl --since "$TUNNEL_SINCE" -u cloudflared-quick --no-pager 2>/dev/null | grep -oE 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' | tail -n 1 || true)"
  if [[ -n "$TUNNEL_URL" ]]; then
    break
  fi
  sleep 2
done

IMDS_TOK="$(curl -fsS --max-time 2 -X PUT 'http://169.254.169.254/latest/api/token' -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null || true)"
if [[ -n "$IMDS_TOK" ]]; then
  PUBLIC_IP="$(curl -fsS --max-time 2 -H "X-aws-ec2-metadata-token: $IMDS_TOK" http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || true)"
else
  PUBLIC_IP="$(curl -fsS --max-time 2 http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || true)"
fi
PUBLIC_IP="${PUBLIC_IP:-$(hostname -I | awk '{print $1}')}"

echo ""
echo "============================================================"
echo "  DEPLOYMENT COMPLETE"
echo "============================================================"
echo "  Dashboard URL (HTTPS):   ${TUNNEL_URL:-Check journalctl -u cloudflared-quick}"
echo "  Dashboard URL (Direct):  http://${PUBLIC_IP}:8002/"
echo "  Prometheus Graph UI:     ${TUNNEL_URL:-http://${PUBLIC_IP}:8002}/prom/graph?g0.expr=autoscaler_request_rate_rps&g0.tab=0"
echo "  TaskFlow Demo App:       ${TUNNEL_URL:-http://${PUBLIC_IP}:8002}/target/"
echo "  Admin Login:             ${ADMIN_USERNAME}"
echo "  Reviewer Login:          reviewer (or Reviewer Sign Up tab)"
echo "============================================================"
