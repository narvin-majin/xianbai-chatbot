#!/usr/bin/env bash
set -euo pipefail

# Personal AI Chatbot V1.0 — Fresh Debian/Ubuntu setup script
# Usage: ./scripts/install-debian.sh [--docker | --local] [--with-tailscale]

MODE="docker"
WITH_TAILSCALE=0

print_usage() {
  cat <<'EOF'
Usage: ./scripts/install-debian.sh [OPTIONS]

Install prerequisites for Personal AI Chatbot V1.0 on a fresh Debian/Ubuntu machine.

Options:
  --docker          Install Docker Engine + docker-compose-plugin (default, recommended)
  --local           Install Python 3 + venv + Node.js 22.x for non-Docker local runs
  --with-tailscale  Also install Tailscale for private HTTPS access
  -h, --help        Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --docker)
      MODE="docker"
      shift
      ;;
    --local)
      MODE="local"
      shift
      ;;
    --with-tailscale)
      WITH_TAILSCALE=1
      shift
      ;;
    -h|--help)
      print_usage
      exit 0
      ;;
    *)
      echo "[install] Error: Unknown option '$1'" >&2
      print_usage >&2
      exit 1
      ;;
  esac
done

if [[ ! -r /etc/os-release ]]; then
  echo "[install] Error: /etc/os-release not found. This script targets Debian/Ubuntu." >&2
  exit 1
fi

# shellcheck disable=SC1091
source /etc/os-release
DISTRO_ID="${ID:-debian}"
DISTRO_CODENAME="${VERSION_CODENAME:-}"

if [[ "${DISTRO_ID}" != "debian" && "${DISTRO_ID}" != "ubuntu" ]]; then
  echo "[install] Warning: Detected ID='${DISTRO_ID}'. Continuing with Debian-compatible steps..."
fi

if [[ "${EUID}" -eq 0 ]]; then
  SUDO=""
  TARGET_USER="${SUDO_USER:-root}"
else
  SUDO="sudo"
  TARGET_USER="${USER}"
fi

echo "[install] Updating apt package index..."
${SUDO} apt-get update -y

if [[ "${MODE}" == "docker" ]]; then
  echo "[install] Installing Docker mode prerequisites..."
  ${SUDO} apt-get install -y \
    curl \
    ca-certificates \
    git \
    python3 \
    tar \
    coreutils \
    gnupg

  echo "[install] Adding Docker's official apt repository..."
  ${SUDO} install -m 0755 -d /etc/apt/keyrings
  DOCKER_REPO_URL="https://download.docker.com/linux/${DISTRO_ID}"
  if [[ "${DISTRO_ID}" != "ubuntu" && "${DISTRO_ID}" != "debian" ]]; then
    DOCKER_REPO_URL="https://download.docker.com/linux/debian"
  fi
  curl -fsSL "${DOCKER_REPO_URL}/gpg" | ${SUDO} gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
  ${SUDO} chmod a+r /etc/apt/keyrings/docker.gpg

  ARCH="$(dpkg --print-architecture)"
  echo \
    "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.gpg] ${DOCKER_REPO_URL} ${DISTRO_CODENAME} stable" | \
    ${SUDO} tee /etc/apt/sources.list.d/docker.list > /dev/null

  ${SUDO} apt-get update -y
  ${SUDO} apt-get install -y \
    docker-ce \
    docker-ce-cli \
    containerd.io \
    docker-buildx-plugin \
    docker-compose-plugin

  ${SUDO} systemctl enable --now docker
  if [[ "${TARGET_USER}" != "root" ]]; then
    ${SUDO} usermod -aG docker "${TARGET_USER}"
  fi
else
  echo "[install] Installing local (non-Docker) mode prerequisites..."
  ${SUDO} apt-get install -y \
    python3 \
    python3-venv \
    python3-pip \
    git \
    curl \
    ca-certificates \
    sqlite3

  echo "[install] Installing Node.js 22.x via NodeSource..."
  curl -fsSL https://deb.nodesource.com/setup_22.x | ${SUDO} -E bash -
  ${SUDO} apt-get install -y nodejs
fi

if [[ "${WITH_TAILSCALE}" -eq 1 ]]; then
  echo "[install] Installing Tailscale..."
  curl -fsSL https://tailscale.com/install.sh | sh
  ${SUDO} systemctl enable --now tailscaled
fi

echo ""
echo "[install] Setup complete (mode: ${MODE})."
echo ""
echo "Next steps:"
if [[ "${MODE}" == "docker" ]]; then
  if [[ "${TARGET_USER}" != "root" ]]; then
    echo "  1. Log out and back in (or run: newgrp docker) so '${TARGET_USER}' can use Docker without sudo."
  fi
  echo "  2. Copy and configure env:   cp .env.example .env && nano .env"
  echo "  3. Build and start:          docker compose build && docker compose up -d"
  echo "  4. Open locally:             http://127.0.0.1:8080"
else
  echo "  1. Start the app locally:    ./scripts/run-local.sh"
  echo "     (Creates .env, backend/.venv, frontend/node_modules on first run)"
  echo "  2. Open locally:             http://127.0.0.1:5173"
fi

if [[ "${WITH_TAILSCALE}" -eq 1 ]]; then
  echo ""
  echo "Tailscale private HTTPS:"
  echo "  1. Authenticate:             sudo tailscale up"
  if [[ "${MODE}" == "docker" ]]; then
    echo "  2. Expose app over HTTPS:    sudo tailscale serve --bg http://127.0.0.1:8080"
    echo "  3. Set SESSION_COOKIE_SECURE=true in .env and restart Docker Compose."
  else
    echo "  2. Expose app over HTTPS:    sudo tailscale serve --bg http://127.0.0.1:5173"
  fi
fi
