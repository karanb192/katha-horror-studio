# katha-horror-studio

A zero-cost studio for original 2D animated horror shorts, and a Claude Skill that
runs it. One story idea goes in; a 1080x1920 vertical MP4 with burned-in captions,
sound design, a thumbnail, an upload kit and a ZIP come out.

"Katha" is Hindi for a told story. The studio ships two styles: Indian village
horror (Hinglish and Hindi folklore-flavoured shorts such as a covered mirror, an
extra pair of slippers at the door, rotis that must not be counted at night) and
Western documentary horror (a lookout tower radio, a ghost carriage, a night-shift
intercom).

Everything is generated locally with Python, Pillow, numpy, scipy, cairosvg and
ffmpeg. No paid API, no stock footage, no image model. Every story, character and
picture in this repo is original fiction and original art.

## What you get

| Stage | Command | Output |
|---|---|---|
| 1. Topics | `topics` | Catalog of 12 original double-twist concepts in two styles |
| 2. Script | `init-story` | `story.json`, editable `script.md`, `voiceover.txt` |
| 3. Audio | `analyze-audio` | `audio/voice.wav`, `timeline.json` with real line and scene timestamps |
| 4. Sound design | (inside `render-video`) | `audio/mix.wav`, `mix_report.json` |
| 5. Visuals | `render-stills` | Layered scene art, keyframes, `sheet.jpg` contact sheet |
| 6. Video | `render-video` | `sample.mp4` (14 to 20 s) or the full `<slug>.mp4`, plus `render_manifest.json` |
| 7. Package | `package` | `thumbnail.jpg`, `cover.jpg`, `upload_kit.txt`, `<slug>_package.zip` |
| 8. Skill | `SKILL.md` | Step-by-step workflow for Claude with three approval gates |

## Quickstart

Requirements: Python 3.10 or newer with `Pillow`, `numpy`, `scipy` and `cairosvg`,
plus `ffmpeg` and `ffprobe` on `PATH`.

```bash
# See the story concepts
python3 -m katha_studio topics

# Flagship story, start to finish, with the built-in placeholder narration
python3 -m katha_studio init-story --topic dadi-aaina --lang hinglish --out work/dadi-aaina
python3 -m katha_studio analyze-audio work/dadi-aaina --fallback
python3 -m katha_studio render-stills work/dadi-aaina          # look at work/dadi-aaina/sheet.jpg
python3 -m katha_studio render-video work/dadi-aaina --sample  # approve work/dadi-aaina/sample.mp4
python3 -m katha_studio render-video work/dadi-aaina
python3 -m katha_studio package work/dadi-aaina
```

Or in one go: `python3 -m katha_studio run-all --topic dadi-aaina --lang hinglish --out work/dadi-aaina`

`run-all` never overwrites a project that already has a script. On an existing
folder it stops and asks you to choose: `--resume` carries on with the `story.json`
that is there (and keeps a voiceover that still fits it), `--from-script FILE`
adopts an edited script, and `--force` replaces the project with a fresh scaffold
and new audio.

With a real voiceover, replace the `analyze-audio` line. Keep recordings in `input/`,
which git ignores, so a private take is never committed by accident:

```bash
# one exported file (ElevenLabs, Google AI Studio, your own recording)
python3 -m katha_studio analyze-audio work/dadi-aaina --audio input/voiceover.mp3
# or one clip per script line: 01.wav, 02.wav, ...
python3 -m katha_studio analyze-audio work/dadi-aaina --audio input/clips
```

`./build.sh demo` runs the whole thing into `demo_out/` and checks every artifact
with ffprobe, ffmpeg and PIL. A full 1080x1920, 60 second render takes about two
minutes on an 8-core machine. For a quick draft, add `--scale 0.5` to `render-stills`
and `--scale 0.5 --fps 15` to `render-video`. The upload kit marks anything that is
not 1080x1920 at 24 fps or more as a draft.

## The flagship story

`dadi-aaina` ("Dadi Aur Laal Kapde Wala Aaina", in English "The Mirror Under the Red
Cloth") is a finished 60 second script in Hinglish, Hindi and English: 14 scenes,
4 voices, a hook, an escalation and two twists. The only mirror in the house stays
under a red cloth until something knocks from inside it. It uses every part of the
engine: the cloth sliding up under two small hands, a crying reflection, breath
fogging the glass with a word written in it, a behind-glass voice filter, and a
grin under a hard flash.

Every other topic ships as a draft beat sheet (7 or 8 lines with visuals, camera,
mood and sound already chosen) that renders as is and is meant to be rewritten.

## CLI reference

```
python3 -m katha_studio <command> [options]
```

| Command | Purpose | Key options |
|---|---|---|
| `topics` | List story concepts | `--style indian_village\|western_documentary`, `--json`, `--presets` |
| `init-story` | Create a project folder | `--topic ID`, `--lang hinglish\|hindi\|english`, `--out DIR`, `--from-script FILE`, `--force` |
| `analyze-audio PROJECT` | Ingest audio, measure pauses, align lines | `--audio FILE_OR_DIR`, `--fallback`, `--tts auto\|formant\|system` |
| `render-stills PROJECT` | Scene art and contact sheet | `--scale`, `--assets-dir DIR`, `--force` |
| `render-video PROJECT` | Sample or full MP4 | `--sample`, `--fps`, `--scale`, `--workers`, `--assets-dir DIR` |
| `package PROJECT` | Thumbnail, upload kit, ZIP | |
| `run-all` | Every stage, no approval stops | `--topic`, `--lang`, `--out`, `--audio`, `--from-script`, `--resume`, `--force`, `--skip-sample`, render options |

Errors exit with code 2 and a message that names the fix: a missing or unreadable
file, malformed JSON, a script problem (one line per problem, with its scene and
line), a `--scale` outside 0.2 to 1.5 or an `--fps` outside 2 to 60.

### Stale work is refused, not shipped

Every stage checks that what it reads still belongs to the script as it is now.

- `timeline.json` stores a fingerprint of everything in the script that shapes the
  sound: text, speakers, voice effects, pauses, the end-card hold, sound cues and
  scene order. Change any of them and the next stage stops with the scenes that
  changed and tells you to run `analyze-audio` again. Captions, camera, mood and
  pictures need no new audio pass.
- `render_manifest.json` records which script, timeline, voice track and scene art
  produced each MP4. `package` refuses a full video that no longer matches them, for
  example a placeholder render left over after you imported a real voiceover. Upload
  titles, hashtags and the thumbnail hook can change without a new render.

### Project folder

```
work/dadi-aaina/
  story.json  script.md  voiceover.txt
  audio/voice.wav  audio/mix.wav  timeline.json  mix_report.json
  stills/<scene>/{bg,fg,fx,glow}.png  stills/keyframes/*.jpg  sheet.jpg
  sample.mp4  dadi-aaina-hinglish.mp4  render_manifest.json
  thumbnail.jpg  cover.jpg  upload_kit.txt  dadi-aaina-hinglish_package.zip
```

### Script format

`script.md` is the file to edit. `init-story --from-script script.md` validates it
and refreshes `story.json`. The upload copy, thumbnail spec and output name that
`script.md` does not show are kept from the project's own `story.json`. If you change
the `language` or `id` line, the output name is derived again and upload copy written
for the other language is dropped, so the kit never mixes two languages.

```
# Dadi Aur Laal Kapde Wala Aaina

- id: dadi-aaina
- language: hinglish
- style: indian_village
- duration: 60
- thumbnail: AAINE MEIN DADI | *RO RAHI THI!*
- cast: MAA=maa/female_low, MIRROR_DADI=dadi/elder_female, CHINTU=chintu/child

## s03 | escalation | mirror_covered | shake | dark_dread | sfx: drone, heartbeat, knock@after_line | overlays: -
@visual {"knock": 3, "viewer": "chintu"}
[NARRATOR pause=1.5] Par us raat... aaine ke andar se kisi ne teen baar khatkhataya.
=> PAR US RAAT... | AAINE KE *ANDAR* SE | TEEN BAAR *KHATKHATAYA*

## s04 | escalation | closeup | zoom_in | mirror_cold | sfx: drone, heartbeat | overlays: -
@visual {"who": "chintu", "expression": "scared"}
[MIRROR_DADI fx=behind_glass] Chintu... beta... kapda hata de.
=> CHINTU... BETA... | *KAPDA HATA DE*
```

- Scene header: `id | beat | visual preset | camera | mood | sfx | overlays`.
- `[SPEAKER]` lines are spoken; `=>` lines are the on-screen caption, split into
  chunks with `|`, with `*starred*` keywords drawn in yellow.
- Camera: `static`, `zoom_in`, `zoom_out`, `slow_push`, `pan_up`, `pan_down`,
  `pan_left`, `pan_right`, `shake`.
- Mood: `diya_warm`, `mirror_cold`, `reveal_flash`, `dark_dread`, `moon_blue`.
- SFX: `drone`, `heartbeat`, `wind`, `radio_static` (beds) and `creak`, `breath_fog`,
  `heavy_hit`, `knock` (one-shots, optionally `name@seconds` or `name@after_line`).
  A cue can also carry a level and, for knocks, a count: `knock@after_line x2 -6dB`.
  Knocks after a line always get room to finish before the next line when the studio
  lays out the audio (clips or the placeholder voice). In a single recording the
  pause is yours, and `analyze-audio` warns when it is too short.
- A `> TODO:` line marks a draft that still needs translating. Delete it when the
  translation is done.
- The validator enforces the structure (hook first, both twists), short captions,
  known vocabulary, sane numbers and parameter types, an output name that stays
  inside the project folder, and that fiction is never labelled as a true story. The
  fiction check reads every text in the story (titles, captions, hashtags, end card,
  on-screen words) and sees through `*stars*`, `#HashTags`, underscores and hyphens.
  The `fiction` label itself is fixed and cannot be edited.

### Your own painted backgrounds

`--assets-dir DIR` swaps the generated background of a scene for your own art while
keeping lighting, flame flicker and captions. Name files after the scene (`s05.png`)
or the preset (`mirror_covered.jpg`). Paint at 1296x2304 with about 10% of spare
margin on every side, because the camera pans and zooms into it. Pass the same
`--assets-dir` to `render-stills` and `render-video`.

What your painting replaces depends on the preset. `topics --presets` lists the mode
of each one, and `render-stills` prints a `Painted:` line for every file it used:

| Mode | Presets | What happens |
|---|---|---|
| `all` | most, for example `room_characters`, `closeup`, `doorway`, `mirror_covered`, the village and documentary sets | Your file replaces the whole generated set, props included. Characters that have their own layer stay. Paint anything the story needs, such as the covered mirror. |
| `room` | `mirror_reflection`, `hands_lift_cloth`, `sleeping_cot`, `braid_back` | Your file replaces the room. The generated subject (the mirror and its reflection, the cot and the sleeper, the seated woman) is drawn on top, so the story beat survives. |
| `none` | `fog_glass` | The picture is one big pane of glass with a face behind it, so there is no room to repaint. The file is ignored and the tool says so. |

Lights and flames stay where the generated scene has them, so paint your lamp in
the same spot. The contact sheet shows the result before you render.

## The Claude Skill

`SKILL.md` at the repo root turns the studio into an interactive workflow: topic
table, language pick, script approval, audio import, contact-sheet review, a sample
for approval, then the full render with thumbnail, upload kit and ZIP.

Install it as a personal skill in Claude Code:

```bash
git clone <this repo> ~/.claude/skills/katha-horror-studio
```

or symlink an existing checkout:

```bash
ln -s "$(pwd)" ~/.claude/skills/katha-horror-studio
```

The Skill needs the checkout: `SKILL.md` and `build.sh` live at the repo root.
`pip install .` installs only the `katha-studio` command line tool.

In the Claude apps, zip the repo folder and upload it under Settings, Capabilities,
Skills (code execution has to be on). Then ask for a horror short, or say "use the
katha-horror-studio skill". Claude shows the topic table and takes it from there,
stopping for your approval three times before the full render.

## Architecture

```
topics.py ──> script.py + stories.py ──> audio.py ──> mix.py + sfx.py
 catalog       schema, Markdown,          ingest,       loudness, ducking,
               validation, scaffolds      silences,     limiter, procedural
                                          alignment     sound
                     │                        │
                     v                        v
              visuals/ (SVG -> cairosvg -> numpy lighting -> Pillow)
              scenes, characters, props, lighting, captions, compose, stills
                     │
                     v
              render.py ──> package.py
              frames piped   thumbnail, cover,
              to ffmpeg      upload kit, ZIP
```

- **Script engine** (`script.py`): one JSON schema for scenes and lines, a Markdown
  view that round-trips, a validator, and a scaffold generator for every topic.
- **Audio** (`audio.py`): decodes anything ffmpeg reads; finds silences on an RMS
  envelope with an adaptive threshold; aligns script lines to a single take.
  Dynamic programming places the breaks: each line should take a share of the
  voiced time set by its syllable count, and the search picks the real pauses that
  keep every line near that length, so a pause inside a line is not mistaken for a
  line break. A second reading takes the N-1 longest pauses when exactly that many
  stand out. If the two agree the timing is certain; if the first had to invent a
  break while clear pauses exist, the pauses win; any line the two place
  differently is marked for a check.
  Per-line clips give exact timings. Lines tagged
  `behind_glass` get a 350 to 2400 Hz bandpass plus a short slapback; only the
  tagged line is filtered, and its echo rings over the dry audio that follows.
  Silent files, files with no room for a line, and recordings longer than ten
  minutes are refused with the file and line named. The offline fallback is a
  formant synthesiser that produces speech-paced babble, or a local TTS binary if
  one exists; one engine voices the whole story.
- **Sound design** (`sfx.py`, `mix.py`): drone, heartbeat, creak, breath, stinger
  and knocks are synthesised with numpy and scipy. Each line is first pulled to
  within 6 dB of the median line, so a whisper or a quiet export cannot sink under
  the effects. Dialogue is then normalised to -16 LUFS (BS.1770 K-weighting), beds
  duck 9 dB under speech, and a lookahead limiter holds the mix under -1 dBFS.
  `mix_report.json` lists the balance of every line and names the weakest one.
- **Visuals** (`visuals/`): each preset draws flat, bold-outlined SVG layers in a
  1080x1920 design space with 10% bleed. cairosvg rasterises them; numpy applies
  mood lighting (ambient plus diya, mirror, moon and key lights), brush texture and
  soft shadows; emissive passes add glow. Scenes are stored as lit layers plus a
  small flicker map.
- **Compositor and renderer** (`visuals/compose.py`, `render.py`): every frame is
  built from the layers with Ken Burns crops and parallax, flame flicker, animated
  flame sprites, drifting fog, flash, shake, vignette, grain and the caption. Raw
  RGB frames are piped into ffmpeg; the timeline is split into segments rendered in
  parallel and joined without re-encoding. Nothing large is written to disk.
- **Package** (`package.py`): thumbnail and cover from two scene visuals with hook
  text and a red `FULL STORY` badge, the upload kit, and the ZIP.

## Tests

```bash
./build.sh test    # python3 -m unittest discover -s tests -v
./build.sh demo    # sample + full render + package into demo_out/, verified
```

The suite covers the topic catalog, script schema and validation, malformed input,
silence detection and alignment, the behind-glass filter, mix headroom and per-line
balance, every visual preset, painted backgrounds, caption safe zones at every
render scale, the contact sheet, thumbnail, upload kit, ZIP, stale-timeline and
stale-render checks, and end-to-end MP4 renders checked with ffprobe and by decoding
the delivered audio. One test parses every command shown in this README and in
`SKILL.md`, so the documented examples cannot drift from the CLI.

## Limits worth knowing

- The fallback narration is a placeholder, not a voice. Use a real voiceover before
  publishing, and check your voice tool's commercial licence before monetising.
- Alignment of a single take depends on audible pauses between lines. Where there is
  none, the timing is estimated and the CLI flags the line. Where the pauses can be
  read two ways (a long dramatic pause inside a line, speakers at very different
  paces), the CLI marks the lines to check. There is no manual timing editor: for
  exact timings, send one clip per line.
- The silence check refuses empty files and quiet noise floors. It cannot tell a
  recording of loud noise from a voice.
- The art is procedural and stylised. For a different look, paint your own
  backgrounds and pass `--assets-dir`.
- Fonts come from the system. Captions prefer Anton and Khand (for Devanagari) and
  fall back to DejaVu, then to Pillow's built-in font. Hindi needs a font that really
  has Devanagari glyphs and a Pillow build with raqm shaping; without them the render
  stops with the fix (install a font, or set `KATHA_FONT_DEVANAGARI`) and never draws
  empty boxes.
- The studio can measure levels and frames but cannot hear. Watch once with sound.
