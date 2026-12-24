# Checking CapForge against a real Resolve (development only)

Automated tests run against a fake Resolve (`tests/lua/runner.lua`). These scripts check the things only a real
Resolve can answer. They work on a **throwaway timeline** and leave your own timelines alone.

| File | What it does |
|---|---|
| `make_testcard.sh` | Makes a 1920×1080 ProRes card with colour blocks at known places, in CapForge's cache folder. The free Resolve on Linux can't decode H.264, and it can't see private `/tmp` folders. |
| `rc.py` | Calls one Connect handler: `python rc.py <action> '<json>'`. It retries, because the CapForge window pings Connect every 6 s through the same mailbox. |
| `analyze.py` | Finds the bounding boxes of the red, green, yellow and white blocks in an exported frame, in timeline pixels. |
| `verify.py` | `layout`: applies the starter layout one layer at a time and measures it. `caption <timeline_id>`: places a known Text+ and measures it on 9:16, 16:9 and 1:1. |

## Steps

```sh
cd <repo>
PY=~/.local/share/capforge/venv/bin/python          # the venv install.sh makes
export CAPFORGE_DEV=1                               # builds the "dev" handler into Connect

$PY -c "from capforge import resolve_link; resolve_link.install_scripts()"
# In Resolve: Workspace → Scripts → CapForge 0 - Connect (it now has the dev handler).
# Keep the CapForge window closed, or restart it with CAPFORGE_DEV=1 too: at startup it reinstalls the scripts.

CARD=$(tools/resolve_check/make_testcard.sh)
$PY tools/resolve_check/rc.py dev "{\"op\":\"begin\",\"name\":\"CapForge Layout Test\",\"w\":1080,\"h\":1920,\"paths\":[\"$CARD\"]}"
#   → timeline_id, start (216000 at 60 fps / 01:00:00:00), imported 1, placed [...]

$PY tools/resolve_check/verify.py layout
$PY tools/resolve_check/verify.py caption <timeline_id from begin>

# Clean up: delete the scratch timeline and the clip, then go back to the timeline that was open.
$PY tools/resolve_check/rc.py dev '{"op":"end","name":"CapForge Layout Test","clip":"cf_testcard_1080p.mov"}'
#   "begin" remembers the timeline that was open. If Connect was restarted in between, add "back":"<that timeline's id>".
rm -f ~/.local/share/capforge/cache/cf_*
unset CAPFORGE_DEV
$PY -c "from capforge import resolve_link; resolve_link.install_scripts()"
# Then click CapForge 0 - Connect again, so the normal build runs.
```

`verify.py layout` assumes the scratch timeline starts at frame 216000. It looks at frame 216090.

## Expected numbers (starter layout "Facecam top · gameplay below", 1080×1920)

Values are timeline pixels: x from the left, y from the top.

- **camera alone** (crop `[0.72, 0, 0.28, 0.3]` = exactly the red block): red at x 0..1080, y ≈1..652.
- **gameplay alone** (crop `[0.2, 0, 0.6, 1]`, scale 0.9375):
  - green at x 0..540, y ≈988..1494;
  - the left edge of the red block at x ≈936..1080, y ≈684..988.
- **full stack**: the camera covers the top 652 px and the gameplay band sits at y 684..1697. The rest is the blurred, darkened card.

`layout.box_rect()` prints these numbers too. A miss of more than a couple of pixels means the measured model in
`capforge/layout.py` (comment block at the top) doesn't match this Resolve.
