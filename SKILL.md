---
name: katha-horror-studio
description: Make an original 2D animated horror short (9:16, 1080x1920, about 60 seconds) from topic to upload package with zero paid tools. Use when the user asks for a horror reel or short, an animated "katha" or folklore story video, a Hindi, Hinglish or English horror story video, or says "use this skill". Walks through topic pick, language, script approval, voiceover import, contact-sheet review, a 15 second sample, then the full render with thumbnail, upload kit and ZIP.
---

# Katha Horror Studio

Turns one story idea into a finished vertical horror short: script, timed captions,
procedural sound design, illustrated scenes, MP4, thumbnail, upload kit and a ZIP.
Everything runs locally on Python, Pillow, numpy, scipy, cairosvg and ffmpeg.

Run every command from this skill's folder (the one that holds `katha_studio/`).

## Rules that always apply

1. **Original fiction only.** Never call a story true, real or "based on real events"
   in the title, script, captions, thumbnail or upload kit. The validator rejects it.
2. **Stop at every gate.** There are three approvals: script, contact sheet, sample.
   Never start the full render before the sample is approved.
3. **One question at a time.** Ask, wait, then run the next command.
4. **Be honest about what you checked.** You can read frames and levels. You cannot
   listen. Say so, and ask the creator to watch once with sound.
5. **Hand over files, not descriptions.** After each step, give the file itself.
6. Keep each story in its own folder: `work/<topic-id>/`.

## Step 0: check the tools (once)

```bash
python3 -c "import PIL, numpy, scipy, cairosvg; print('python ok')" && ffmpeg -version | head -1 && ffprobe -version | head -1
```

If this fails, tell the creator what is missing and stop.

## Step 1: topic table

```bash
python3 -m katha_studio topics
```

Show the result as a table with number, title, style, thumbnail hook and length, and
ask which one they want. Two styles exist: Indian village horror and Western
documentary horror. `dadi-aaina` is the finished flagship; every other topic is a
draft beat sheet. If the creator brings their own idea, pick the closest topic as the
base and write a new script on top of it in Step 3.

## Step 2: language

Ask: **Hinglish** (Roman Hindi), **Hindi** (Devanagari) or **English**.

## Step 3: script, then approval (gate 1)

```bash
python3 -m katha_studio init-story --topic <id> --lang <hinglish|hindi|english> --out work/<id>
```

This writes `story.json`, `script.md` (the editable script) and `voiceover.txt`.

- **Flagship (`dadi-aaina`)**: the script is finished in all three languages.
- **Any other topic**: the output says `DRAFT`. Rewrite `work/<id>/script.md` into a
  full script before showing it. If it says the lines need translation, write every
  line and caption in the chosen language.

Writing rules for a script:

- Shape: `hook` first, then `setup` and `escalation`, then `twist_1`, then `twist_2`,
  optional `outro`, and a silent `sting` end card. Both twists are required.
- Hook: one short, strange fact in the first line. No greeting, no "aaj ki kahani".
- Length: about 120 to 150 spoken words for 60 seconds. One or two lines per scene.
- Every line has a speaker tag (`[NARRATOR]`, `[MAA]`, `[DADI]`, `[MIRROR_DADI]`,
  `[CHINTU]` or your own UPPER_CASE tag listed under `cast`).
- Every line has a caption on the next line starting with `=>`. Split it into short
  chunks with `|` (at most 5 words and 30 characters each) and wrap 1 to 3 keywords in
  `*stars*` so they turn yellow.
- A voice from behind glass, a door or underwater gets `fx=behind_glass` in its tag.
  A radio or intercom voice gets `fx=radio`.
- Pick the picture for each scene from `python3 -m katha_studio topics --presets`.

Adopt the edited script (this validates it and refreshes `story.json`):

```bash
python3 -m katha_studio init-story --topic <id> --lang <lang> --out work/<id> --from-script work/<id>/script.md
```

Fix every error it prints. Then show the creator the script as a simple table (scene,
speaker, line, caption) and ask: **"Approve this script, or tell me what to change?"**
Do not continue until they approve.

The `language` line in `script.md` decides the language. If you pass `--lang` it has
to agree with that line. When a draft said the lines need translation, delete the
`> TODO:` line once every line and caption is translated.

## Step 4: voiceover

Give the creator `work/<id>/voiceover.txt`. It lists every line, numbered, ready to
paste into ElevenLabs, Google AI Studio or any other voice tool, or to read aloud.
Ask which of these they will send back:

| They send | Command |
|---|---|
| One file (WAV or MP3) with all lines in order | `python3 -m katha_studio analyze-audio work/<id> --audio <file>` |
| A folder of clips named `01.wav`, `02.mp3`, ... (one per line) | `python3 -m katha_studio analyze-audio work/<id> --audio <folder>` |
| Nothing yet | `python3 -m katha_studio analyze-audio work/<id> --fallback` |

Save what they send under `input/` (git ignores it). The command measures the real
duration and every pause, aligns each line to the audio, applies the behind-glass
filter to tagged lines and writes `timeline.json`.

- Read every `Warning:` line to the creator. They cover a clipped recording, extra
  clips that were ignored, and knocks that have no room before the next line.
- Lines marked `(estimated: no clear pause)` had no pause to snap to. Tell the
  creator which ones; a per-line clip folder fixes it.
- Lines marked `(check: the pauses can be read two ways)` may be cut in the wrong
  place, for example when a long dramatic pause sits inside a line. Ask the creator
  to watch those captions in the sample, or to send one clip per line.
- A silent file, two clips with the same number, or a recording too short for the
  script stops the command with the file and line named. Fix that file and run again.
- `--fallback` is a placeholder voice (speech-paced formant babble, or a local TTS
  if one is installed). It is for building and previewing only. Say this clearly.
- Tell the creator to leave a real pause between lines when recording a single take.

## Step 5: contact sheet, then approval (gate 2)

```bash
python3 -m katha_studio render-stills work/<id>
```

Show `work/<id>/sheet.jpg`. It has every scene keyframe with its number, timestamps,
preset, camera and mood. Look at it yourself first and fix anything broken. Ask:
**"Any scene you want changed? Give me the scene number."**

To change a scene, edit its line in `script.md` (preset, camera, mood, `@visual`
params), adopt the script again and re-run `render-stills`. Captions, camera, mood
and pictures need nothing else. Anything that shapes the sound does: spoken text,
speaker, `fx=`, `pause=`, `@hold`, sound cues, scene order. The next command then
stops with `timeline.json does not match story.json` and names the scenes; re-run
`analyze-audio` with the same audio.

Painted backgrounds: if the creator has their own art, put files named
`<scene id>.png` or `<preset>.png` in a folder and add `--assets-dir <folder>` to
`render-stills` and `render-video`. Read out the `Painted:` lines: for most presets
the file replaces the whole generated set, for `mirror_reflection`,
`hands_lift_cloth`, `sleeping_cot` and `braid_back` it replaces the room and the
generated subject stays, and `fog_glass` ignores it.
`python3 -m katha_studio topics --presets` lists the mode of every preset.

## Step 6: sample, then approval (gate 3)

```bash
python3 -m katha_studio render-video work/<id> --sample
```

This renders `sample.mp4`, a 14 to 20 second vertical preview. It ends on a scene
cut when one falls in that window, otherwise at 16 seconds. Send it and ask:
**"Should I make the full video in this style, or change something first?"** Tell
them what is still to come in the rest of the story.

## Step 7: full render, thumbnail, upload kit, ZIP

Only after the sample is approved:

```bash
python3 -m katha_studio render-video work/<id>
python3 -m katha_studio package work/<id>
```

Deliver all of these from `work/<id>/`:

- `<slug>.mp4` (1080x1920, H.264 + AAC, burned-in captions)
- `thumbnail.jpg` (1280x720) and `cover.jpg` (1080x1920)
- `upload_kit.txt` (3 titles, description, hashtags, pinned comment, checklist)
- `<slug>_package.zip` (all of the above)

Then say, in this order:

1. What you verified: frame size, duration, caption positions, mix levels from the
   printed `Mix:` line (voice above effects, zero clipped samples) and the quietest
   line it names. Pass on every `Warning:` line.
2. What you could not verify: you cannot hear it. Ask them to watch once with sound
   for caption sync and mix balance.
3. The licence note: check the voice tool's commercial terms before monetising.
4. If the placeholder voice was used, the video is not ready to upload.

If they want a change, ask for the timestamp and what is wrong, fix that scene and
render again. `package` only accepts a full video rendered from the script, audio
and scene art as they are now; after any change, run `render-video` again first.

## Speed options

- `--scale 0.5` on `render-stills` and `--scale 0.5 --fps 15` on `render-video` give
  a fast draft. Use the same `--scale` for both. Final renders use the defaults; the
  upload kit marks a draft as a draft.
- `python3 -m katha_studio run-all --topic <id> --lang <lang> --out work/<id>` runs
  every step with no approvals. Use it only for demos and tests. It refuses a folder
  that already has a script: add `--resume` to carry on with that script, or
  `--force` to throw it away.

## Script vocabulary

| Field | Allowed values |
|---|---|
| beat | `hook`, `setup`, `escalation`, `twist_1`, `twist_2`, `outro`, `sting` |
| camera | `static`, `zoom_in`, `zoom_out`, `slow_push`, `pan_up`, `pan_down`, `pan_left`, `pan_right`, `shake` |
| mood | `diya_warm`, `mirror_cold`, `reveal_flash`, `dark_dread`, `moon_blue` |
| sfx | beds: `drone`, `heartbeat`, `wind`, `radio_static`; one-shots: `creak`, `breath_fog`, `heavy_hit`, `knock` |
| sfx timing | `knock@1.2` (seconds into the scene) or `knock@after_line`; optional count and level: `knock@after_line x2 -6dB` |
| overlays | `fog`, `shake`, `flash` |
| voice fx | `behind_glass`, `radio` |
| voices | `narrator`, `female`, `female_low`, `elder_female`, `male`, `elder_male`, `child` |
| looks | `maa`, `dadi`, `amma`, `chintu`, `papa`, `ranger`, `nurse`, `keeper`, `traveller` |
| expressions | `neutral`, `stern`, `worried`, `scared`, `shocked`, `crying`, `sad`, `smile`, `creepy_smile`, `grin`, `asleep`, `asleep_smile`, `blank` |

Scene header format in `script.md`:

```
## s06 | twist_1 | mirror_reflection | slow_push | mirror_cold | sfx: drone, heavy_hit | overlays: -
@visual {"reflection": {"kind": "character", "who": "dadi", "expression": "crying"}}
[NARRATOR] Aaine mein Dadi thi. Ro rahi thi.
=> AAINE MEIN *DADI* THI | *RO RAHI THI*
```

A silent final scene uses `@hold 2.4` and has no lines.

## When something fails

- `script is not valid`: the message lists each problem with its scene and line. Fix
  them in `script.md` and adopt it again.
- `timeline.json does not match story.json`: something that shapes the sound changed
  after the audio was analysed. Re-run `analyze-audio` with the same audio.
- `is out of date` from `package`: the full video was made before the last change to
  the script, audio or scene art. Run `render-video` again, then `package`.
- `already exists` from `run-all`: the folder has a script. Use `--resume` or `--force`.
- `is missing clips for line(s)` or `more than one clip for the same line`: the clip
  folder needs exactly one numbered file per line.
- `is silent` or `the audio does not fit the script`: the file has no voice, or is
  too short for the lines. Ask for a new export.
- `no font with Devanagari letters was found`: install a Devanagari font or set
  `KATHA_FONT_DEVANAGARI`, or use Hinglish captions. The studio stops here on purpose
  so Hindi text is never drawn as empty boxes.
