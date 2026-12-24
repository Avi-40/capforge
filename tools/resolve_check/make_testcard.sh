#!/usr/bin/env bash
# A 1920x1080 ProRes test card with colour blocks at known places, for checking layouts in a real Resolve.
# (ProRes: the free Resolve on Linux can't decode H.264.) It goes in CapForge's cache folder because Resolve
# must be able to read it.
#   red    x 1382..1920  y 0..324     (= the "camera" crop of the starter layout: 0.72, 0, 0.28, 0.3)
#   green  x 384..960    y 324..864
#   yellow x 0..192      y 972..1080
#   white  4 px border
set -euo pipefail
OUT="${XDG_DATA_HOME:-$HOME/.local/share}/capforge/cache/cf_testcard_1080p.mov"
mkdir -p "$(dirname "$OUT")"
ffmpeg -nostdin -loglevel error -y -f lavfi -i "color=c=0x303030:s=1920x1080:r=60:d=4" \
  -vf "drawbox=x=1382:y=0:w=538:h=324:color=0xff0000:t=fill,drawbox=x=384:y=324:w=576:h=540:color=0x00ff00:t=fill,drawbox=x=0:y=972:w=192:h=108:color=0xffff00:t=fill,drawbox=x=0:y=0:w=1920:h=1080:color=0xffffff:t=4" \
  -c:v prores_ks -profile:v 0 -pix_fmt yuv422p10le "$OUT"
echo "$OUT"
