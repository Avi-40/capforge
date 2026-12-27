# Changelog

## Unreleased

### New

- **`capforge-ass`**: captions in any look as an `.ass` file that ffmpeg burns in, with no Resolve:
  key-word colours, ?/! lines, CAPS, glow, shadow, word-by-word fade-in, the line fade, position and nudge.
  Reads a word-level or normal `.srt` (`*word*` = ★ Emphasize). `capforge-transcribe --ass` writes one next to
  the `.srt`.
- **No more dragging Text+ into the Media Pool**: CapForge adds its own caption title to the project the first time
  you place captions.
- **Comic looks**: Comic Hit, Spray Tag, Caption Box, Dimension Jolt, Neon Brush, Punk Cutout, plus Comic Hit · Long
  and Caption Box · Long. Hard colour offsets instead of blur, words that slam in over three frames.
- **New look settings**: *Colour offset*, *Tilt* and *Flash as they land* on the Text tab, *Hard shadow* for the box on
  the Expert tab, and two animations, *Comic Slam* and *Dimension Jolt*.
- **`capforge-render`**: captions in any look as a see-through video, or burned into a video, with no Resolve. Unlike
  `capforge-ass` it keeps every entrance, flash and colour offset.
- **Fonts just work**: CapForge brings every font its looks use, and sets them up in the app and in Resolve. Fonts you
  installed only for yourself work too. Before, captions in a font Resolve couldn't see came out invisible.
- **Connect updates itself**: after a CapForge update there's no need to run *CapForge 0 - Connect* again.
- **A new app icon**: a caption being forged on an anvil.

### Fixed

- **Caption lengths** are right when the Text+ in the Media Pool has another frame rate than the timeline.
- **Spoken-word colours in Resolve** jump from word to word, as in the preview, instead of slowly blending.
- **The preview shows the real size**: text, outline, letter spacing and box now match what Resolve draws (measured
  there). Text used to look up to twice as big in the preview. Captions already in Resolve don't change.
- **Box padding works in Resolve**: the sliders did almost nothing there. *Long · Boxed* looks the same as before.
- **`capforge-ass` with spoken-word looks**: the word being said lights up in the look's colour again, and the
  shadow stays black instead of turning white.
- **Hinglish Local Max / Local on long files**: some stretches of a 5+ minute file came back with a run of words
  stamped at the same time (or with no length), so captions flashed by or piled up. CapForge now spots those
  stretches, realigns them on their own the way a short clip is aligned, and keeps the words it first heard with
  only the new timings. A phrase the model looped on (often over music, e.g. "nan nan nan") is kept once.

## 1.2.0 (2026-12-06): first open-source release

### New

- **A redesigned window**: three clear steps (1 Transcribe · 2 Edit · 3 Style), a "Get set up" checklist for first
  use, a connection badge you can click for help, and Settings behind ⚙.
- **Short or Long video**: choose what you're making, and CapForge picks a fitting look and line length.
- **Long-video looks**: Big Stakes · Long, Long · Clean, Long · Boxed, Long · Spoken Word.
- **Looks gallery** with a preview of every look, filtered by Shorts, long videos, or your own.
- **The preview shows a real 9:16 or 16:9 frame** and puts the caption where Resolve will (Top/Middle/Bottom and
  nudge).
- **Closed captions**: Export ▾ → *Closed captions for YouTube* makes a normal 2-line `.srt` viewers can switch on
  and off (`capforge-transcribe --cc` from the terminal).
- Words per caption now goes up to 8.
- **Installs anywhere**: `pyproject.toml`; an installer for any Linux distro and macOS (`install.sh`, with
  `--light` and `--cpu`); an experimental Windows installer (`install.ps1`); and `uninstall.sh`.
- macOS and Windows paths for Resolve's scripts and logs (`CAPFORGE_RESOLVE_HOME` overrides them).
- Docs: user guide, troubleshooting, architecture, contributing. CI on GitHub.

### Changed

- "Kits" are called **looks** in the interface. "Pull edits from Resolve" is now **Read changes from Resolve**,
  and "PUNCH" is now **★ Emphasize**.
- The setup checklist warns when the chosen engine isn't installed or needs a key.

### Fixed

- An empty `XDG_DATA_HOME` / `XDG_CONFIG_HOME` no longer puts data in the current folder.

## 1.1.0

- One Text+ per caption with word timing in a Follower modifier; the old layer stack is kept as an option.
- CapForge 0 - Connect: a resident bridge, so CapForge drives Resolve without clicking scripts.
- Read edits made in Resolve back into the list; per-word colours; Expert tab with Fusion overrides.
