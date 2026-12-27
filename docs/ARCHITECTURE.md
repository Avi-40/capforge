# How CapForge works

This is for contributors. It explains how CapForge talks to a Resolve that doesn't allow normal scripting, where
each part of the code lives, and the Resolve behaviour we've measured and rely on.

## The big picture

```
 ┌──────────────── CapForge (Python, Qt) ───────────────┐          ┌──────── DaVinci Resolve ─────────┐
 │ ui/        the window: Transcribe · Edit · Style      │          │                                  │
 │ engines/   speech → words with timings                │          │  "CapForge 0 - Connect" (Lua)    │
 │ captions   group words, edit with undo, .srt          │  files   │  a resident loop in Resolve's    │
 │ motion     animation maths → per-caption spec         │ ───────▶ │  script sandbox; runs handlers:  │
 │ pipeline   build payloads, call Resolve               │ ◀─────── │  get_audio, place, clear, grab,  │
 │ resolve_link  write Lua scripts, file mailbox          │          │  edits, jump, inspect, layout    │
 └───────────────────────────────────────────────────────┘          └──────────────────────────────────┘
```

### Why files?

The free Resolve runs menu scripts **only as Lua, in a sandbox**: no `io`, no `require`, no `os.execute`, no
network, no Python, and the external scripting API is Studio-only. What the sandbox *does* allow is Fusion's
`fu:OpenFile`, which can read and write a file line by line. So:

1. CapForge writes **`CapForge 0 - Connect.lua`** into Resolve's `Fusion/Scripts/Utility` folder. The script is
   generated: the handler code from `capforge/lua/*.lua`, plus a small config table (`CF`) with the mailbox path
   and a build fingerprint.
2. The user runs it once per Resolve session. It stays running: it polls
   `<data>/bridge/request.json` and answers in `response.json`.
3. A request is one line, `<id> <json>`, split into lines of at most 30,000 characters. Requests older than
   60 s are ignored. `owner.txt` lets a newly started Connect take over from an old one, and `status.json` says
   running or stopped.
4. Each answer is also saved as `bridge/last_<action>.json`, which helps a lot when debugging.

**Fallback without Connect**: the numbered *step scripts* (Settings → Step scripts) have their data embedded in
the script itself. They report back by raising `error("CAPFORGE_RESULT <nonce> <json>")`, which Resolve writes
into `logs/ResolveDebug.txt`, where CapForge reads it.

**Build fingerprint**: `resolve_link.lua_build()` is a hash of `capforge/lua/*.lua`. Connect reports it in
every ping. If it differs from the code on disk, CapForge asks it to reload. So after editing any `.lua`
file, a running Connect loads the new code by itself (`reload` in `bridge.lua`).

**Fonts**: `capforge/fonts.py` ships the fonts of the built-in looks (`assets/fonts`, with their licences) and copies them to
`DATA/fonts`. Resolve on Linux only reads `/usr/share/fonts`, so that folder is added to the `Fonts:` line of `Fusion.prefs`
(read when Resolve starts) and a look's font is loaded into a running Resolve when captions are placed.

## Code map

| Path | What it does |
|---|---|
| `capforge/app.py` | The window: header, the 1-2-3 step bar, page wiring, connection pings (every 6 s, in a thread). |
| `capforge/ui/captions_page.py` | Transcribe (setup checklist, Short/Long, options) and Edit (the caption list). |
| `capforge/ui/style_page.py` | The live `Preview` (draws the same spec Resolve gets, in a 9:16 or 16:9 frame), the looks gallery, and the Text / Motion / Effects / Expert tabs. |
| `capforge/ui/settings_page.py` | Settings and About. |
| `capforge/ui/widgets.py` | Theme (all colours in one place), and building blocks: `Segmented`, `SliderRow`, `ChoiceCard`, `Collapsible`, `CheckItem`, `StepBar`, `Worker` (background thread). |
| `capforge/captions.py` | Pure Python, no Qt: `Word`, `Caption`, grouping, display formatting, `CaptionDoc` (editing with undo, learned fixes), `.srt` and closed-caption export. |
| `capforge/motion.py` | Animation presets and maths. `spec()` builds one Text+ per caption; `recipe()` builds the older layer stack. Also the evaluators the preview uses. |
| `capforge/store.py` | Looks ("kits" in the code): built-in, saved, imported. `Project`: everything needed to re-place captions without transcribing again. |
| `capforge/pipeline.py` | The actions: `generate`, `place`, `pull_edits`, `clear`, `grab_style`, layouts. Builds the payloads Lua reads. |
| `capforge/resolve_link.py` | Generates the Lua scripts, installs them, runs the file mailbox, reads results from the log. |
| `capforge/engines/` | `groq.py` (cloud, stdlib HTTP only), `local_hinglish.py` + `_fw_worker.py` (faster-whisper in a child process, so GPU memory is freed afterwards), `parakeet.py` (onnx-asr). |
| `capforge/lua/` | `common.lua` (JSON, Resolve helpers, keyframe writers, `build_single`, `build_layers`), one file per handler, `bridge.lua` (the Connect loop). |
| `capforge/layout.py` | Layout presets (facecam box + gameplay + blurred background), backend only for now. |
| `capforge/config.py` | Paths for each OS, settings, the Groq key. |
| `tests/` | pytest. `tests/lua/runner.lua` is a **fake Resolve/Fusion** run under `luajit`, in the same kind of sandbox. |
| `tools/resolve_check/` | Scripts for checking things against a real Resolve on a throwaway timeline. |

## How a caption is built

Each caption is **one Text+** (the default "single" build). In Fusion it looks like this:

```
Template (Text+) → [Shake] → [Blur] → CF_Glow → CF_Grow → CF_Fade → MediaOut1
   └─ Modifiers: Follower (word timing), Character Level Styling (word colours)
```

- **Word timing** is a Follower modifier with `Order = 6` (a manual curve). Its `DelayByCharacterPosition` keys
  hold each word's start frame, with x = character index.
- **Word colours** come from Character Level Styling, keyed by a BezierSpline whose values are `StyledText`
  arrays. CLS codes: Enabled 2000, Red 2401, Green 2402, Blue 2403; style `Index` 0 is the fill. Character
  indices are 0-based, inclusive, and count spaces.
- **Line fade-out** is its own node (`CF_Fade`, BrightnessContrast with `Gain` keyed 1→0), so it always gets
  its full time.
- Every placed comp is tagged with `comp:SetData("CapForge.index", n)`. That's how *Read changes from Resolve*
  matches clips to captions.
- The presets Echo, Colour Sweep, Number Roll, Underline and Decode need the older **layer stack** (one Text+
  per layer, merged). Expert → "How captions are built" can force it for any look.

This single-Text+ technique follows [AutoSubs](https://github.com/tmoroney/auto-subs) (MIT).

### The title every caption is copied from

`AppendToTimeline` needs a media pool item, so `place` looks for a Text+ in the pool and otherwise imports
`capforge/assets/capforge-caption.drb` (a bin with one Text+) with `MediaPool:ImportFolderFromFile`, which free
Resolve allows. Measured in 21.2: `startFrame`/`endFrame` count the **title's** frames, and the clip gets
`floor(endFrame × timeline fps / title fps)` frames. The shipped title runs at 120 fps so every length is possible.
Don't trim the `.drb`'s XML by hand: a file with fields missing crashes Resolve.

## Hard constraints we've hit (free Resolve)

Keep these in mind before changing the Lua side:

- **Never look up `fu.UIManager`**: in the free edition that opens the upgrade dialog.
- **No render from scripts**: audio for transcription is mixed from the source clip files with ffmpeg
  (`pipeline.get_audio`).
- `TimelineItem:GetSourceStartTime()` includes the media's start timecode. Subtract the clip's "Start TC"
  property.
- Resolve **won't keyframe Text+ `Blend`** from a script. Timed opacity goes in the Follower (`Opacity1..4`).
- **Never key or disconnect `CharacterSpacingClone`** (tracking). Pin the Follower's `CharacterSpacing` to 1.
- **Animating an input adds a hidden key at the comp's current time.** The keyframe writers pin frame 0 and the
  current time, and `prune()` deletes keys CapForge didn't set. Restyling a clip in place (comp time ≠ 0) is
  where this bites, so *Restyle in place* is off by default.
- **Follower inputs only take effect when they're animated.** A static value does nothing; the Text+ value is
  used instead.
- **`SetKeyFrames` takes Bezier handles as offsets from the key**, not as absolute positions.
  `test_curves_never_overshoot_their_keys` guards this.
- `comp:Paste()` through the API returns false, so a macro can't be pasted into each caption.
- The free Resolve on Linux **can't decode H.264**, and it can't see private `/tmp` folders. Put shared files
  in CapForge's cache folder.

## Measured: how Resolve 21 places a clip

Measured with a colour test card on 16:9, 1:1 and 9:16 timelines (`tools/resolve_check`):

- **Zoom** scales the clip's *base* size about the frame centre. The base size comes from the item's Scaling
  (Fit/Fill/…) or the timeline's mismatch setting (`layout.base_scale()`).
- **Pan/Tilt**: `shift_x = Pan / TW × (SW × base_x)`, `shift_y = Tilt / TH × (SH × base_y)`, where TW/TH is the
  timeline size and SW/SH the source size. Positive Tilt moves the image **up**. Zoom doesn't change the shift.
- **Crop** works in image space. Its units depend on the timeline's *shape*, so `layout_apply` measures them
  (the largest CropLeft/CropTop Resolve accepts) and caches them per timeline size. Set `CropLockAspectRatio`
  to false first.
- **Text+ `Center`** is normalised: x across the width, y with 0 at the bottom. A caption's centre is
  `(0.5 + x_offset, POS_Y[position] + y_offset)`, with `POS_Y` top 0.82, middle 0.5, bottom 0.18. The preview
  uses the same numbers.

## Testing

- `python -m pytest -q` runs everything.
- `tests/test_lua_link.py` and friends generate the real Lua scripts and run them with `luajit` against the
  fake Resolve in `tests/lua/runner.lua`. They check the calls CapForge makes, **not** what Fusion draws. Teach
  the fake about any new Resolve call you use.
- `tests/conftest.py` points every data folder at a temporary directory, so tests can never touch real data
  or the real Resolve Scripts folder.
- Checking in a real Resolve: always on a **scratch timeline** you delete afterwards. See
  `tools/resolve_check/README.md`.
