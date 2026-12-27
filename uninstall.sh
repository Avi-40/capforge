#!/usr/bin/env bash
# Removes CapForge's commands, menu entry, Python environment and Resolve script.
# Your looks, captions and settings are kept unless you pass --all.
set -euo pipefail
if [[ "$(uname)" == "Darwin" ]]; then
  DATA="$HOME/Library/Application Support/CapForge"; CONF="$DATA/config"
  SCRIPTS="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"
else
  DATA="${XDG_DATA_HOME:-$HOME/.local/share}/capforge"; CONF="${XDG_CONFIG_HOME:-$HOME/.config}/capforge"
  SCRIPTS="$HOME/.local/share/DaVinciResolve/Fusion/Scripts/Utility"
fi
rm -f "$HOME/.local/bin/capforge" "$HOME/.local/bin/capforge-transcribe" "$HOME/.local/bin/capforge-ass" "$HOME/.local/bin/capforge-render"
rm -f "$HOME/.local/share/applications/capforge.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/capforge.svg"
rm -f "$SCRIPTS"/CapForge\ *.lua
rm -rf "$DATA/venv" "$DATA/bridge" "$DATA/cache"
if [[ "${1:-}" == "--all" ]]; then
  rm -rf "$DATA" "$CONF"
  PREFS="${SCRIPTS%/Scripts/Utility}/Profiles/Default/Fusion.prefs"  # take CapForge's fonts off Fusion's font path
  [[ "$(uname)" == "Linux" && -f "$PREFS" ]] && sed -i "s|;$DATA/fonts\"|\"|" "$PREFS"
  echo "CapForge and all its data are removed."
else
  echo "CapForge is removed. Your looks, captions, fonts and settings are still in $DATA (use --all to delete them)."
fi
