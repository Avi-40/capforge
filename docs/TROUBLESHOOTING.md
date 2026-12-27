# Troubleshooting

If your problem isn't here, [open an issue](../../../issues/new/choose) with your operating system, Resolve version
and the error message.

## Installing

**"CapForge needs Python 3.10 or newer" / "ffmpeg is missing"**
The installer prints the command for your system (for example `sudo apt install ffmpeg`). Run it, then run the
installer again.

**`capforge: command not found`**
`~/.local/bin` isn't on your PATH. Start it with `~/.local/bin/capforge`, or add that folder to your PATH and
open a new terminal. It's also in your app menu.

**The installer stops while downloading**
Run it again: it carries on where it stopped. To get going faster, try `./install.sh --light` and use a
Groq engine.

## Connecting to Resolve

**I can't find "CapForge 0 - Connect" in Workspace → Scripts**
Resolve only looks for scripts when it starts. Quit Resolve completely and start it again. If it's still
missing, go to CapForge → Settings → Connect script → **Reinstall**, then restart Resolve.

**The badge says "Reconnect"**
CapForge was updated after you started Connect, and this Connect is too old to update itself. Run **Workspace → Scripts → CapForge 0 - Connect** again.

**The badge stays "Not connected" after I ran Connect**
Wait a few seconds: CapForge checks every 6 seconds. If it doesn't change, run Connect again. Running it again
always restarts it.

**Clicking a menu item in Resolve opens an "upgrade to Studio" window**
That's not CapForge: it never uses Studio-only features. Close it and run Connect from Workspace → Scripts.

## Transcribing

**"No speech found between In and Out"**
Check the In and Out marks (I and O keys) are around the part with talking, and that the audio track isn't
muted.

**"CapForge couldn't add its caption title to this project"**
CapForge normally adds a small **CapForge** bin with one Text+ in it by itself. If your Resolve refuses it, open
**Effects → Titles**, drag **Text+** into the Media Pool, and place the captions again. Once per project is enough.

**The local engine is slow, or says it ran out of memory**
Resolve and the AI share your graphics card. CapForge tries smaller settings and then the CPU by itself. For
speed, close other GPU-heavy apps, or use *Hinglish AI · GPU* instead of *GPU max*, or a Groq engine.

**"This engine isn't installed yet"**
You did a light install. Run the installer again without `--light`, or pick a Groq engine.

**Groq says the key is wrong, or it's over the limit**
Go to Settings → **Test**. Make a new key at [console.groq.com/keys](https://console.groq.com/keys) if needed.
The free tier has a daily limit; it resets the next day.

**Names or slang come out wrong**
Add them to the **Glossary** in Settings. Fix them once in the list and *Learn my fixes* fixes them next
time.

**Linux: Resolve can't import my H.264 (MP4) video**
The free Resolve on Linux can't decode H.264 or H.265. Convert the clip, for example to ProRes:
`ffmpeg -i in.mp4 -c:v prores_ks -profile:v 1 -c:a pcm_s16le out.mov`.

## Placing captions

**The captions look different from the preview**
The preview is a close approximation drawn by CapForge, not by Resolve. Text size and glow differ the most. Set
the look while watching Resolve's viewer, then save it.

**Some words appear in the wrong order or flash after I pressed Update**
Turn off **Settings → Restyle in place** (it's off by default) and press Update again: you get fresh caption
clips.

**Resolve freezes when I select many caption clips at once**
The Inspector loads every selected title. Close the Inspector before selecting many clips, or change the look
in CapForge and press Update: that restyles them all at once.

**Captions are on the timeline but nothing shows**

Resolve can't see the caption's font. CapForge sets up the fonts of its looks by itself, so this should only happen
with a font you picked that isn't installed on this computer, or in a project opened on another computer. Pick an
installed font (or install it), then press **Update** in CapForge.

**There's a "Custom Title" with the default font on my timeline**
That's a plain Text+ clip, probably from dragging the template onto the timeline instead of the Media Pool.
Delete that clip. The template only needs to be in the Media Pool.

## Logs

CapForge reports results through Resolve's log. If something fails, the last `CAPFORGE` lines help a lot in a
bug report:

| System | Resolve log |
|---|---|
| Linux | `~/.local/share/DaVinciResolve/logs/ResolveDebug.txt` |
| macOS | `~/Library/Application Support/Blackmagic Design/DaVinci Resolve/logs/ResolveDebug.txt` |
| Windows | `%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\logs\ResolveDebug.txt` |

The last reply for each action is also saved in CapForge's data folder under `bridge/last_<action>.json`.
