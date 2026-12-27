<div align="center">

<img src="capforge/assets/capforge.svg" width="88" alt="CapForge logo">

# CapForge

**Free AI captions for DaVinci Resolve, including the free edition.**

Transcribe your timeline, fix the words in a simple list, pick a look, and place animated captions on their
own track. Or export a subtitle file that viewers can turn on and off.

[Install](#install) · [First time in Resolve](#first-time-in-resolve) · [User guide](docs/USER_GUIDE.md) ·
[Troubleshooting](docs/TROUBLESHOOTING.md) · [Contributing](CONTRIBUTING.md) ·
[YouTube: Avi](https://www.youtube.com/@Avi-Nori)

<img src="docs/images/start.png" width="250" alt="Start screen"> <img src="docs/images/edit.png" width="250" alt="Edit screen"> <img src="docs/images/style-long.png" width="250" alt="Style screen">

</div>

## What it does

- **Transcribes** the part of your timeline between In and Out: Hinglish, Hindi, English and 90+ more languages.
  It can run on your own computer (nothing uploaded) or in the cloud with a free key.
- **Lets you fix the captions in a list**: type to fix a word, press Enter to split a line, emphasize or colour
  words. Fix a word once and CapForge remembers it for next time.
- **Places animated captions** in Resolve, one editable Text+ title per caption, on a track called
  "CapForge Captions". Nothing else on your timeline moves.
- **Looks for Shorts and for long videos**: word-by-word pop-ins with coloured key words for 9:16, and calm
  subtitle styles for 16:9, and comic-book lettering for both. Every look can be changed, saved and shared. The fonts
  come with it.
- **Exports subtitles**: a closed-caption `.srt` for YouTube's CC button, or the captions exactly as on screen.
- **Works with free Resolve**, which doesn't allow normal scripting. It uses a small helper script that runs
  inside Resolve (see [how it works](docs/ARCHITECTURE.md)).

## Does it work on my computer?

| | |
|---|---|
| **DaVinci Resolve** | 21 (free or Studio). Older versions may work but aren't tested. |
| **Linux** | Tested (CachyOS/Arch). Other distros use the same installer. |
| **macOS, Windows** | Should work, but **not tested yet**. Please [tell us](../../issues) how it goes. |
| **Graphics card** | Optional. An NVIDIA GPU makes the on-computer engine faster. Without one it uses the CPU, or use the cloud engine. |
| **Disk space** | About 0.8 GB for the light install, up to about 3 GB for the full install with NVIDIA GPU libraries. The on-computer models download 1–3 GB more the first time you use them. |

## Install

You need **Python 3.10 or newer**, **ffmpeg** and **git**. If one is missing, the installer tells you the
command to install it.

### Linux and macOS

```sh
git clone https://github.com/Avi-40/capforge.git
cd capforge
./install.sh
```

Then start **CapForge** from your app menu, or type `capforge` in a terminal.

The installer adds every speech engine. For a much smaller download that only uses the free cloud engine, run
`./install.sh --light`. You can run the full install later.

### Windows (experimental)

1. Install the requirements in PowerShell: `winget install Python.Python.3.12 Gyan.FFmpeg Git.Git`. Then open a
   **new** PowerShell window.
2. Run:
   ```powershell
   git clone https://github.com/Avi-40/capforge.git
   cd capforge
   powershell -ExecutionPolicy Bypass -File install.ps1
   ```
3. Start **CapForge** from the Start Menu.

### Updating and removing

- **Update:** in the CapForge folder, run `git pull`, then run the installer again.
- **Remove:** run `./uninstall.sh`. Your looks and captions are kept; `./uninstall.sh --all` deletes them too.

## First time in Resolve

CapForge shows a **Get set up** card that ticks these off as you go:

1. **Restart Resolve** once after installing, so it finds CapForge's script.
2. **Connect:** in Resolve, click **Workspace → Scripts → CapForge 0 - Connect**. Do this once each time you
   start Resolve. The badge at the top of CapForge turns green: **● Connected**.
3. **Speech engine:** the on-computer engines work straight away. The **Groq** engines need a free key: get one
   at [console.groq.com/keys](https://console.groq.com/keys) (no card needed) and paste it in **Settings**.

## Make captions

1. In Resolve, put **In** and **Out** marks (I and O keys) around the part you want captioned.
2. In CapForge → **1 Transcribe**, choose **Short / Reel** or **Long video**, check the language, and press
   **Transcribe from Resolve**.
3. In **2 Edit**, read through the list and fix anything. Click a time to jump Resolve's playhead there.
4. In **3 Style**, pick a look. The preview shows it in a 9:16 or 16:9 frame.
5. Press **Place captions on the timeline**. Changed something? Press **Update**: nothing is transcribed again.

The [user guide](docs/USER_GUIDE.md) explains every button.

<img src="docs/images/comic-looks.png" width="760" alt="The comic looks: Comic Hit, Spray Tag, Caption Box, Dimension Jolt, Neon Brush, Punk Cutout">

## Speech engines

| Engine | Best for | Runs | Notes |
|---|---|---|---|
| **Hinglish AI · GPU** | Hinglish (Roman script), Hindi | Your computer | Whisper large-v3-turbo fine-tuned for Hinglish. About 1 GB download. Uses the GPU if it can, else the CPU. |
| **Hinglish AI · GPU max** | Same, more accurate | Your computer | About 3 GB. Falls back to the smaller model if the GPU runs out of memory. |
| **Groq · fast / max accuracy** | Any language | Groq cloud | Whisper large-v3(-turbo). Free key, with daily limits. Your audio is uploaded to Groq. |
| **Parakeet · offline** | English and 24 European languages | Your computer (CPU) | NVIDIA Parakeet TDT 0.6B. About 700 MB. No Hindi. |

**Glossary** (in Settings): names and slang the AI should spell your way.

## Long videos and closed captions

- Pick **Long video** on the Transcribe screen. CapForge switches to a 16:9 look and longer lines.
- Long-video looks: **Big Stakes · Long**, **Long · Clean**, **Long · Boxed** (TV-style box) and
  **Long · Spoken Word** (the word being said lights up).
- **Export ▾ → Closed captions for YouTube** makes a normal subtitle file: full sentences, at most 2 lines of
  42 characters, no forced CAPS. Upload it on YouTube under *Subtitles → Add language → Upload file → With
  timing*, and viewers can switch the captions on or off.

## Command line

Make an `.srt` from any video, without Resolve:

```sh
capforge-transcribe clip.mov                                   # Hinglish → clip.srt
capforge-transcribe clip.mov --lang english --engine parakeet  # offline English
capforge-transcribe long_video.mov --cc                        # closed captions → long_video.cc.srt
capforge-transcribe --help
```

Burn captions in a CapForge look straight into a video, without Resolve (handy for quick Shorts and scripts).
`capforge-ass` turns an `.srt` into an `.ass` subtitle file in any look, and ffmpeg burns it in:

```sh
capforge-transcribe short.mp4 --words 1 -o short_words.srt     # word timings
capforge-ass short_words.srt --kit "Big Stakes" --size 1080x1920 -o short.ass
ffmpeg -i short.mp4 -vf "ass=short.ass:fontsdir=$HOME/.local/share/capforge/fonts" -c:a copy short_captioned.mp4

capforge-transcribe short.mp4 --ass --kit "Big Stakes"         # or both steps in one go
```

- A one-word-per-cue `.srt` keeps exact word times (grouped with `--words`). A normal `.srt` keeps each cue as
  one caption and spreads the words across it, so you can fix the text in any editor first.
- `*word*` in the `.srt` marks a word as ★ Emphasized.
- `--position top|middle|bottom` and `--nudge 0.05` (a fraction of the frame height, + is up) place it like the
  app's position and *Nudge up/down*.
- Same rules as placing in Resolve: key words and their colours, ?/! lines, CAPS, glow and shadow, words easing
  in as they're said, the line fade. Fusion's glow and shadow are approximated, and entrances that move single
  letters (rise, bounce…) become a fade-in.

For a look with hard entrances or colour offsets (the comic ones), use `capforge-render`. It draws every frame, so it's
slower, but nothing is approximated:

```sh
capforge-render short_words.srt --kit "Comic Hit" --over short.mp4 -o short_captioned.mp4   # burned in
capforge-render short_words.srt --kit "Comic Hit" --size 1080x1920 --fps 30 -o captions.mov  # see-through, for any editor
```

## Help and feedback

- Something not working? Start with [Troubleshooting](docs/TROUBLESHOOTING.md).
- Found a bug or have an idea? [Open an issue](../../issues/new/choose).

## Made by Avi

<a href="https://www.youtube.com/@Avi-Nori"><img src="docs/images/avi-banner.jpg" alt="Avi on YouTube"></a>

CapForge is made by **Avi**, a YouTube channel about tech, AI tools and useful software.
If CapForge saves you time, come say hi: **[youtube.com/@Avi-Nori](https://www.youtube.com/@Avi-Nori)**

## Contributing

Contributions are welcome: code, new looks, translations of the interface, docs, or just testing on macOS or
Windows. See [CONTRIBUTING.md](CONTRIBUTING.md) to get started, and [ARCHITECTURE.md](docs/ARCHITECTURE.md)
for how CapForge talks to Resolve.

## Credits and licence

CapForge is free and open source under the [MIT licence](LICENSE).

- The way words are timed inside a single Text+ is inspired by [AutoSubs](https://github.com/tmoroney/auto-subs)
  by Tom Moroney, which is MIT-licensed too.
- Speech models: [OpenAI Whisper](https://github.com/openai/whisper),
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper), the Hindi2Hinglish fine-tunes
  ([Apex](https://huggingface.co/abhayhadez/anchor-hinglish-apex-ct2),
  [Prime](https://huggingface.co/itsskofficial/livewhisper-hinglish-prime)),
  [NVIDIA Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) via
  [onnx-asr](https://github.com/istupakov/onnx-asr), and [Groq](https://groq.com).
- DaVinci Resolve is a trademark of Blackmagic Design. CapForge is not made by or affiliated with Blackmagic
  Design.
