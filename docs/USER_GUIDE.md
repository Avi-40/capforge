# CapForge user guide

This guide walks through CapForge screen by screen. If you haven't installed it yet, see the
[README](../README.md#install).

- [The window](#the-window)
- [1 Transcribe](#1-transcribe)
- [2 Edit](#2-edit)
- [3 Style](#3-style)
- [Placing and updating captions](#placing-and-updating-captions)
- [Changing captions inside Resolve](#changing-captions-inside-resolve)
- [Exporting subtitles](#exporting-subtitles)
- [Settings](#settings)
- [Where your files are](#where-your-files-are)

## The window

CapForge is a narrow window that sits next to Resolve. It stays on top of Resolve unless you click 📌.

- **Connection badge** (top right): **● Connected** means CapForge controls Resolve by itself.
  **● Not connected** means you need to run **Workspace → Scripts → CapForge 0 - Connect** in Resolve. Click
  the badge for help.
- **⚙** opens Settings.
- **1 Transcribe · 2 Edit · 3 Style** are the three steps. A finished step shows a ✓.

## 1 Transcribe

<img src="images/start.png" width="300" align="right" alt="Transcribe screen">

**Get set up** appears until everything is ready. Each line turns green when it's done:

- **Connect to Resolve**: run *CapForge 0 - Connect* from Resolve's Workspace → Scripts menu, once each time
  you start Resolve.
- **Speech engine**: tells you if the chosen engine needs a Groq key or isn't installed.

**What are you making?**

- **Short / Reel** (9:16): a few words at a time, big and animated.
- **Long video** (16:9): full lines that read like subtitles.

Switching picks a matching look and words-per-caption. Picking a look made for the other kind of video
switches it too.

**Look**: the caption style. All looks are shown with previews on the Style tab.

**Speech**

- **Language**: *Hinglish (Roman)* writes Hindi in Latin letters, the way most creators type it. *Hindi*
  writes Devanagari. *Auto detect* lets the AI decide.
- **Engine**: see the [engine table](../README.md#speech-engines). The line under it says where it runs.

**Caption options** (click to open). The closed line shows what's set.

| Option | What it does |
|---|---|
| Words | The most words in one caption. Captions also break at pauses and at the end of a sentence. |
| Position | Top, Middle or Bottom of the frame. Fine-tune it with *Nudge up/down* on Style → Text. |
| Punctuation | Off removes commas, full stops and so on (numbers like 2.5 and ₹150 stay). |
| Case | As spoken, CAPS, Title Case or lowercase. Some looks always use CAPS. |

**Transcribe from Resolve** transcribes your timeline between the In and Out marks. If CapForge isn't
connected, it shows which script to click in Resolve, then carries on by itself.

**or transcribe a video file** makes captions for any video or audio file, without Resolve. You can only
export these as `.srt`.

**Continue with "…"** reopens the captions you made last time for that timeline.

## 2 Edit

<img src="images/edit.png" width="300" align="right" alt="Edit screen">

Each line is one caption. The time on the left is when it starts.

| To… | Do this |
|---|---|
| Fix a word | Click and type. Fix the same word once and CapForge fixes it automatically next time (*Learn my fixes* in Settings). |
| Split a caption | Put the cursor where it should break and press **Enter** (or **Split**). |
| Join two captions | **Backspace** at the start of a line joins it to the line above. **Join ↓** or **Ctrl+M** joins the next one. |
| Delete a caption | **✕** or **Ctrl+D**. |
| Make words stand out | Select them, then **★ Emphasize** or **Ctrl+B**: CAPS plus the look's accent colour. |
| Colour a word | Select it, then **Colour ▾**, or right-click the word. *Automatic* lets the look decide; *Plain* never colours it. |
| Undo / redo | **↶ ↷**, or **Ctrl+Z** / **Ctrl+Shift+Z**. |
| Jump Resolve there | Click the time. Without Connect, it copies the timecode for you to paste into Resolve. |

The little coloured words at the right of a line show which words the look will colour.

## 3 Style

<img src="images/style-shorts.png" width="300" align="right" alt="Style screen">

At the top is a **live preview**. It plays the caption animation in a 9:16 phone frame or a 16:9 frame,
depending on what you're making, at the position you chose. It's a close approximation: always check the
result in Resolve.

**Looks** shows every look with a preview:

- **For Shorts**: Shorts Pop, Big Stakes, Clean Subtitle, Hype Glow, and the comic looks: Comic Hit,
  Spray Tag, Caption Box, Dimension Jolt, Neon Brush, Punk Cutout.
- **For long videos**: Big Stakes · Long, Long · Clean, Long · Boxed, Long · Spoken Word,
  Comic Hit · Long, Caption Box · Long.
- **Mine**: looks you saved.

The fonts these looks use come with CapForge. There is nothing to install.

**Look ▾** (top right) saves the current settings as your own look, deletes one of yours, or imports and
exports looks as files you can share.

To change a look, use the other tabs. Changes show in the preview straight away. They're used the next time
you place or update, and kept if you save the look.

| Tab | What's in it |
|---|---|
| **Text** | Font, weight, size, letter and line spacing, CAPS, colour, outline, **Colour offset** (two hard copies behind the letters, like a comic misprint). **Word highlight**: light up the word being spoken, dim words not said yet, or colour key words (picked automatically or the ones you emphasized), which can **flash** as they land. **Nudge up/down** and **Tilt**. |
| **Motion** | Animation presets (Reveal, Motion, Light, Captions). How it animates: by letter, word or line; in, out or both; direction; timing; easing; line fade-out; slowly growing while on screen. |
| **Effects** | Shadow, glow, shake, blur, stop-motion (low frame rate look). |
| **Expert** | How captions are built in Fusion, left/right nudge, line wrap width, word timing, your own word entrance, a background box (with an optional hard shadow), fine-tuning, **Fusion overrides** (set any Fusion input by name), and the whole look as editable JSON. |

**Copy the look of a caption in Resolve**: if you restyled one caption by hand in Fusion or the Inspector, put
the playhead on it and press this. Its font, size, colours, outline, shadow and glow come back into CapForge.

**Use this look on the timeline** re-places your captions with this look.

## Placing and updating captions

On the Edit tab, press **Place N captions on the timeline**.

- The captions go on a new video track called **CapForge Captions**, above your other tracks. Nothing else
  moves.
- Each caption is one **Text+** title. In Fusion it's `Template → Grow → Glow → Fade`. You can edit the text,
  font and colours on the *Template* node. Key-word colours are in *Modifiers → Character Level Styling*.
- After changing words, words-per-caption or the look, press **Update the N captions on the timeline**. Nothing
  is transcribed again.
- **Remove from timeline** clears the CapForge Captions track. Your list in CapForge stays.

## Changing captions inside Resolve

You can edit captions in Resolve too: retype words in the Inspector, or move, trim or delete caption clips. Then
press **Read changes from Resolve** on the Edit tab. CapForge copies those changes into its list, so the next
Update keeps them and re-times the words.

If you changed a caption in CapForge since placing it, CapForge keeps its own version of that caption.

## Exporting subtitles

**Export ▾** on the Edit tab:

- **Closed captions for YouTube**: normal subtitles that viewers can switch on and off.
  - Full sentences, at most 2 lines of 42 characters, and no forced CAPS.
  - Made from your edited words, so it doesn't matter which look you use.
  - If your In mark isn't at the start of the timeline, CapForge asks where your uploaded video starts, and
    times the file to match.
  - On YouTube: *Subtitles → Add language → Upload file → With timing*.
- **Captions as on screen**: exactly the captions you placed, one per line. Times start at your In mark.

From a terminal: `capforge-transcribe video.mov --cc`.

## Settings

| Setting | What it does |
|---|---|
| Groq key | Only for the Groq engines. **Test** checks that it works. It's stored only on your computer, readable only by you. |
| Glossary | Names and words the AI should spell your way, one per line. |
| Learn my fixes | When you fix a word, the same fix is applied to the next transcription. |
| Check before placing | On: you see the list before anything goes to Resolve. Off: CapForge places right after transcribing. |
| Always on top | Keeps CapForge above Resolve. |
| Connect script → Reinstall | Rewrites the *CapForge 0 - Connect* script in Resolve's Scripts folder. |
| Step scripts | Also installs numbered scripts 1–5, for when Connect can't run. Restart Resolve after changing this. |
| Restyle in place | Faster Update that reuses caption clips that didn't move. Experimental. |
| Backup | Export or import all your looks, captions and settings as one zip file. |

## Where your files are

| | Linux | macOS | Windows |
|---|---|---|---|
| Looks, captions, cache | `~/.local/share/capforge` | `~/Library/Application Support/CapForge` | `%APPDATA%\CapForge` |
| Settings and Groq key | `~/.config/capforge` | `~/Library/Application Support/CapForge/config` | `%APPDATA%\CapForge\config` |
| Resolve script | `~/.local/share/DaVinciResolve/Fusion/Scripts/Utility` | `~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility` | `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility` |

If your Resolve keeps its files somewhere else, set the environment variable `CAPFORGE_RESOLVE_HOME` to the
folder that contains `Fusion` and `logs`.
