#!/usr/bin/env bash
# Install Sensor Nexus on a Raspberry Pi (run this script ON the target device).
#
# Usage:
#   sudo ./deploy/install.sh            # install/upgrade files, enable systemd unit
#   sudo ./deploy/install.sh --start    # also start (or restart) the service now
#
# Notes:
# - Never overwrites an existing /etc/sensor-nexus/config.json.
# - Never kills other processes occupying the HTTP port.
set -euo pipefail

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "Error: please run as root (sudo $0 $*)" >&2
  exit 1
fi

START_SERVICE=0
if [[ ${1:-} == "--start" ]]; then
  START_SERVICE=1
elif [[ $# -gt 0 ]]; then
  echo "Usage: $0 [--start]" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

INSTALL_DIR="/opt/sensor-nexus"
CONFIG_DIR="/etc/sensor-nexus"
CONFIG_FILE="$CONFIG_DIR/config.json"
SERVICE_NAME="sensor-nexus.service"
SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 not found." >&2
  exit 1
fi

APT_UPDATED=0
apt_update_once() {
  if [[ "$APT_UPDATED" -eq 0 ]]; then
    apt-get update
    APT_UPDATED=1
  fi
}

if ! python3 -c "import smbus2" >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    echo "smbus2 not found; installing python3-smbus2 via apt..."
    apt_update_once
    apt-get install -y python3-smbus2
  else
    echo "Error: Python module 'smbus2' is required for I2C sensors but not installed." >&2
    exit 1
  fi
fi

# spidev is only needed for SPI sensors (interface: "spi"); do not fail I2C-only installs.
if ! python3 -c "import spidev" >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    echo "spidev not found; installing python3-spidev via apt (used for SPI sensors)..."
    apt_update_once
    if ! apt-get install -y python3-spidev; then
      echo "WARNING: could not install python3-spidev via apt; install it (apt or pip) if using SPI sensors." >&2
    fi
  else
    echo "NOTE: Python module 'spidev' is not installed; it is only required for SPI sensors." >&2
  fi
fi

# gpiod (python3-libgpiod) is only needed for GPIO sensors (driver: "dht11"); warn only.
if ! python3 -c "import gpiod" >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    echo "gpiod not found; installing python3-libgpiod via apt (used for DHT11 GPIO sensors)..."
    apt_update_once
    if ! apt-get install -y python3-libgpiod; then
      echo "WARNING: could not install python3-libgpiod via apt; install it (apt or pip) if using DHT11 sensors." >&2
    fi
  else
    echo "NOTE: Python module 'gpiod' is not installed; it is only required for DHT11 GPIO sensors." >&2
  fi
fi

echo "Installing package files into $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
rm -rf "$INSTALL_DIR/sensor_nexus"
cp -R "$PROJECT_DIR/sensor_nexus" "$INSTALL_DIR/sensor_nexus"
find "$INSTALL_DIR/sensor_nexus" -type d -name __pycache__ -prune -exec rm -rf {} +
for doc_file in README.md README-en.md; do
  if [[ -f "$PROJECT_DIR/$doc_file" ]]; then
    cp "$PROJECT_DIR/$doc_file" "$INSTALL_DIR/$doc_file"
  fi
done
if [[ -d "$PROJECT_DIR/docs" ]]; then
  rm -rf "$INSTALL_DIR/docs"
  cp -R "$PROJECT_DIR/docs" "$INSTALL_DIR/docs"
fi

mkdir -p "$CONFIG_DIR"
if [[ -f "$CONFIG_FILE" ]]; then
  echo "Keeping existing configuration at $CONFIG_FILE"
else
  cp "$PROJECT_DIR/config.example.json" "$CONFIG_FILE"
  echo "Created default configuration at $CONFIG_FILE (edit it to match your wiring/calibration)."
fi

cp "$PROJECT_DIR/deploy/sensor-nexus.service" "$SERVICE_FILE"
systemctl daemon-reload
systemctl enable "$SERVICE_NAME"

# Warn about port conflicts without touching any foreign process.
CONFIG_PORT="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("server", {}).get("port", 8000))' "$CONFIG_FILE" 2>/dev/null || echo 8000)"
if command -v ss >/dev/null 2>&1; then
  if ss -tln 2>/dev/null | awk '{print $4}' | grep -Eq ":${CONFIG_PORT}$"; then
    echo "WARNING: TCP port $CONFIG_PORT is already in use. Stop the process using it before starting Sensor Nexus." >&2
  fi
fi

if [[ "$START_SERVICE" -eq 1 ]]; then
  systemctl restart "$SERVICE_NAME"
  systemctl --no-pager status "$SERVICE_NAME" || true
else
  echo
  echo "Installed. Start the service with:"
  echo "  sudo systemctl start $SERVICE_NAME"
  echo "Or re-run with --start: sudo $0 --start"
fi
