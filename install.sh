#!/usr/bin/env bash
# install.sh — install smbmount on any Linux system
set -euo pipefail

# ── Colour helpers ────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'
BOLD='\033[1m'; RESET='\033[0m'
info()    { echo -e "${CYAN}${BOLD}[INFO]${RESET}  $*"; }
success() { echo -e "${GREEN}${BOLD}[ OK ]${RESET}  $*"; }
error()   { echo -e "${RED}${BOLD}[FAIL]${RESET}  $*" >&2; }
die()     { error "$*"; exit 1; }

# ── Require root ─────────────────────────────────────────────────────────────
[[ $EUID -eq 0 ]] || die "Please run as root: sudo bash install.sh"

# ── Check Python 3.8+ ────────────────────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
  die "Python 3 is not installed. Please install python3 (>= 3.8)."
fi

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}{sys.version_info.minor}')")
[[ $PY_VER -ge 38 ]] || die "Python 3.8 or newer is required (found $(python3 --version))."
info "Python version: $(python3 --version)"

# ── Install cifs-utils (system package) ──────────────────────────────────────
info "Checking for cifs-utils (mount.cifs)…"
if command -v mount.cifs &>/dev/null; then
  success "cifs-utils already installed."
else
  info "Installing cifs-utils…"
  if   command -v apt-get &>/dev/null; then apt-get install -y cifs-utils
  elif command -v dnf     &>/dev/null; then dnf install -y cifs-utils
  elif command -v pacman  &>/dev/null; then pacman -S --noconfirm cifs-utils
  elif command -v zypper  &>/dev/null; then zypper install -y cifs-utils
  else
    die "Could not detect package manager. Please install cifs-utils manually, then re-run this script."
  fi
  success "cifs-utils installed."
fi

# ── Install pip if missing ────────────────────────────────────────────────────
if ! python3 -m pip --version &>/dev/null; then
  info "pip not found — installing…"
  if   command -v apt-get &>/dev/null; then apt-get install -y python3-pip
  elif command -v dnf     &>/dev/null; then dnf install -y python3-pip
  elif command -v pacman  &>/dev/null; then pacman -S --noconfirm python-pip
  else
    die "Could not install pip. Please install python3-pip manually."
  fi
fi

# ── Install smbmount Python package ──────────────────────────────────────────
info "Installing smbmount Python package…"
python3 -m pip install --upgrade . 2>&1 | tail -5
success "smbmount installed."

# ── Confirm binary is reachable ──────────────────────────────────────────────
if command -v smbmount &>/dev/null; then
  success "smbmount is ready — run it with: sudo smbmount"
else
  # pip may install to a location not on root's PATH in some distros
  BIN=$(python3 -m pip show smbmount 2>/dev/null | grep ^Location | awk '{print $2}')
  info "Binary may be at: ${BIN}/../../../bin/smbmount"
  info "Or run:  sudo python3 -m smbmount.main"
fi

echo ""
echo -e "${BOLD}${GREEN}Installation complete!${RESET}"
echo -e "Run ${BOLD}${CYAN}sudo smbmount${RESET} to get started."
echo ""
