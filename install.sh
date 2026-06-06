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

# ── Choose installer: pip, uv, or pipx ───────────────────────────────────────
INSTALLER=""
if python3 -m pip --version &>/dev/null 2>&1; then
  INSTALLER="pip"
elif command -v uv &>/dev/null; then
  INSTALLER="uv"
elif command -v pipx &>/dev/null; then
  INSTALLER="pipx"
else
  info "pip not found — attempting to install…"
  if   command -v apt-get &>/dev/null; then apt-get install -y python3-pip && INSTALLER="pip"
  elif command -v dnf     &>/dev/null; then dnf install -y python3-pip && INSTALLER="pip"
  elif command -v pacman  &>/dev/null; then pacman -S --noconfirm python-pip && INSTALLER="pip"
  else
    die "No Python package manager found (pip/uv/pipx). Please install python3-pip and re-run."
  fi
fi
info "Using installer: ${INSTALLER}"

# ── Install smbmount Python package ──────────────────────────────────────────
info "Installing smbmount and its Python dependencies (rich, questionary)…"
case "$INSTALLER" in
  pip)  python3 -m pip install --upgrade . ;;
  uv)   uv pip install --system . 2>/dev/null || uv pip install . ;;
  pipx) pipx install . ;;
esac
success "smbmount installed."

# ── Confirm binary is reachable ──────────────────────────────────────────────
if command -v smbmount &>/dev/null; then
  success "smbmount is ready — run it with: sudo smbmount"
else
  info "The 'smbmount' command may not be on your PATH yet."
  info "You can also run it with:  sudo python3 -m smbmount.main"
fi

echo ""
echo -e "${BOLD}${GREEN}Installation complete!${RESET}"
echo -e "Run ${BOLD}${CYAN}sudo smbmount${RESET} to get started."
echo ""
