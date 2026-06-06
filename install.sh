#!/usr/bin/env bash
# install.sh — install smbmount on any Linux system
#
# Strategy: create a self-contained venv at /usr/local/lib/smbmount and place
# a thin wrapper script at /usr/local/bin/smbmount so the user never has to
# think about virtual environments.  This works on every distro regardless of
# PEP 668 / externally-managed-environment restrictions.
set -euo pipefail

VENV_DIR="/usr/local/lib/smbmount"
BIN_LINK="/usr/local/bin/smbmount"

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
    die "Could not detect package manager. Please install cifs-utils manually, then re-run."
  fi
  success "cifs-utils installed."
fi

# ── Create isolated venv at /usr/local/lib/smbmount ──────────────────────────
# Using a dedicated venv avoids every distro's PEP 668 / externally-managed
# restrictions without requiring pip on the system Python.
info "Creating isolated environment at ${VENV_DIR}…"
if [[ -d "$VENV_DIR" ]]; then
  info "Existing environment found — upgrading in place."
fi

# python3 -m venv is part of the stdlib; no extra tool needed
python3 -m venv "$VENV_DIR"
success "Virtual environment ready."

# Ensure pip + wheel are up to date inside the venv
"$VENV_DIR/bin/python3" -m pip install --quiet --upgrade pip wheel setuptools

# ── Install smbmount into the venv ───────────────────────────────────────────
info "Installing smbmount and dependencies (rich, questionary)…"
"$VENV_DIR/bin/pip" install --quiet --upgrade .
success "smbmount package installed."

# ── Drop a wrapper script at /usr/local/bin/smbmount ─────────────────────────
# The wrapper invokes the venv Python directly so the user never needs to
# activate anything — just run 'sudo smbmount'.
info "Installing command at ${BIN_LINK}…"
cat > "$BIN_LINK" <<EOF
#!/usr/bin/env bash
exec "${VENV_DIR}/bin/python3" -m smbmount.main "\$@"
EOF
chmod 755 "$BIN_LINK"
success "Command installed: ${BIN_LINK}"

# ── Final check ───────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${GREEN}Installation complete!${RESET}"
echo -e "Run ${BOLD}${CYAN}sudo smbmount${RESET} to get started."
echo ""
