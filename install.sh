#!/usr/bin/env bash
# CapForge installer for Linux and macOS. Safe to run again (that's also how you update).
#
#   ./install.sh            everything: local Hinglish/Whisper engine + offline English engine
#   ./install.sh --light    only the app (use the free Groq cloud engine; much smaller download)
#   ./install.sh --cpu      never install the NVIDIA GPU libraries
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
LIGHT=0; CPU=0
for a in "$@"; do
  case "$a" in
    --light) LIGHT=1 ;;
    --cpu) CPU=1 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Unknown option: $a (try --help)"; exit 1 ;;
  esac
done

if [[ "$(uname)" == "Darwin" ]]; then
  OS=mac; DATA="$HOME/Library/Application Support/CapForge"
else
  OS=linux; DATA="${XDG_DATA_HOME:-$HOME/.local/share}/capforge"
fi
VENV="$DATA/venv"
BIN="$HOME/.local/bin"

say()  { printf '\033[1;35m>>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mError:\033[0m %s\n' "$*"; exit 1; }

hint_install() {  # how to install a system package on this machine
  local pkg="$1"
  if   [[ $OS == mac ]];               then echo "brew install $pkg"
  elif command -v apt  >/dev/null; then echo "sudo apt install $pkg"
  elif command -v dnf  >/dev/null; then echo "sudo dnf install $pkg"
  elif command -v pacman >/dev/null; then echo "sudo pacman -S $pkg"
  elif command -v zypper >/dev/null; then echo "sudo zypper install $pkg"
  else echo "install \"$pkg\" with your package manager"; fi
}

# ---- requirements
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    PY="$c"; break
  fi
done
[[ -n $PY ]] || fail "CapForge needs Python 3.10 or newer. Install it: $(hint_install python3)"
"$PY" -c 'import venv, ensurepip' 2>/dev/null || fail "Python's venv module is missing. Install it: $(hint_install python3-venv)"
command -v ffmpeg >/dev/null || fail "ffmpeg is missing. Install it: $(hint_install ffmpeg)"

# ---- Python environment
say "Python environment: $VENV"
mkdir -p "$DATA" "$BIN"
[[ -x "$VENV/bin/python" ]] || "$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install -q --upgrade pip

EXTRAS=""
if [[ $LIGHT == 0 ]]; then
  EXTRAS="local,english"
  if [[ $CPU == 0 && $OS == linux ]] && command -v nvidia-smi >/dev/null; then
    say "NVIDIA GPU found: adding the CUDA libraries for the local engine"
    EXTRAS="$EXTRAS,gpu"
  fi
fi
say "Installing CapForge${EXTRAS:+ with: $EXTRAS} (the first time takes a few minutes)"
"$VENV/bin/python" -m pip install -q -e "$APP_DIR${EXTRAS:+[$EXTRAS]}"

# ---- Resolve script + launchers
say "Adding 'CapForge 0 - Connect' to Resolve's Workspace → Scripts menu"
"$VENV/bin/python" -c "from capforge import resolve_link; resolve_link.install_scripts(); print('   ', resolve_link.SCRIPTS_DIR)"

say "Commands in $BIN: capforge, capforge-transcribe, capforge-ass, capforge-render"
ln -sf "$VENV/bin/capforge" "$BIN/capforge"
ln -sf "$VENV/bin/capforge-transcribe" "$BIN/capforge-transcribe"
ln -sf "$VENV/bin/capforge-ass" "$BIN/capforge-ass"
ln -sf "$VENV/bin/capforge-render" "$BIN/capforge-render"

if [[ $OS == linux ]]; then
  mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
  cp "$APP_DIR/capforge/assets/capforge.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/capforge.svg"
  cat > "$HOME/.local/share/applications/capforge.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=CapForge
Comment=AI captions for DaVinci Resolve
Exec=$BIN/capforge
Icon=capforge
Categories=AudioVideo;Video;
DESK
fi

case ":$PATH:" in *":$BIN:"*) ;; *) echo; echo "Note: $BIN is not on your PATH. Add it, or start CapForge with: $BIN/capforge";; esac

cat <<DONE

Done! Next steps:
  1. Restart DaVinci Resolve if it's open (it only looks for new scripts when it starts).
  2. Start CapForge: from your app menu, or type  capforge
  3. The "Get set up" card in CapForge walks you through the rest (about a minute).
DONE
[[ $LIGHT == 1 ]] && echo "  (Light install: use a Groq engine and paste a free key in Settings. Run ./install.sh again any time for the local engines.)"
exit 0
