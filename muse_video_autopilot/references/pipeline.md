# Scene plan, footage ranking, review, sound: the details

## plan.json (Muse writes it, `plan.py timeline` checks it)
The edit is planned **scene by scene like a documentary editor**: what the viewer sees, what appears on screen and exactly when. Every scene has one **layout** that fits what the narration is doing.

```json
{"pacing": "medium", "structure": "story",
 "scenes": [
  {"id": 1,
   "text": "In the winter of 2024, a magnitude 7.5 earthquake cut power to tens of thousands of homes on the Noto Peninsula.",
   "queries": ["Noto Peninsula earthquake damage", "Japan winter power outage"],
   "shot_queries": ["Noto Peninsula collapsed houses snow", "Japanese town dark at night winter"],
   "layout": "full", "pop_text": "Noto Peninsula", "text_type": "place", "at": "Noto Peninsula"},
  {"id": 2,
   "text": "More than thirty thousand homes had no electricity for days.",
   "queries": ["Japanese apartment dark window night"],
   "layout": "stat", "card": {"value": "30,000+", "label": "homes without electricity"}, "at": "thirty thousand"},
  {"id": 3,
   "text": "The first answer sits in almost every Japanese living room: the kotatsu.",
   "queries": ["Japanese kotatsu table", "kotatsu blanket living room"],
   "layout": "list", "card": {"n": 1, "title": "Kotatsu", "sub": "a low table with a heated blanket"}, "chapter": "The Kotatsu"}
]}
```
- `id`: 1, 2, 3 … in order.
- `text`: the script's own words, split into scenes **in order, nothing skipped, nothing reworded** (97% coverage in order is required). Usually 1-2 sentences, at least 1.2 s of speech.
- `queries`: 1-4 search phrases, the most specific first, each 2-5 words naming **something that can be filmed** (a place, object, person, action, era). Include the country or place whenever the line is about one ("Japanese kerosene heater", not "kerosene heater"). Bad: "the secret", "importance", "survival". Follow the style's `planner_hint`.
- `pacing` (top level, optional): `calm`, `medium` or `punchy`. It sets how long shots stay (calm about 4 s, medium about 3.5 s, punchy about 2.7 s; plain footage never longer than 6.5 / 5.5 / 4.5 s). Left out, the video's recipe picks one at random. Set it from the topic when it matters: reflective, spiritual or emotional → `calm`; history, science, explainers → `medium`; countdowns, fast facts, high-energy → `punchy`.
- `shot_queries` (strongly recommended for scenes over 5 s): one query **per shot**, each showing a **different** thing (the object, then hands using it, then the room around it). Every shot searches its own query first, so neighbouring shots never get the same clips. A scene of `d` seconds has about `d / 3.5` shots at medium pacing (a layout scene: the layout shot, then the rest). Cuts land on word starts, preferring the end of a sentence or phrase, and shot lengths vary on purpose.
- `montage` (optional, true): the scene is cut fast (about 1.1-1.7 s a shot): for a list of examples, a run of everyday moments, an emotional peak. Give it `shot_queries` with one different picture per shot (6-10). About 1 montage per 1-2 minutes; never two in a row.
- `layout`: how the scene is shown. Pick the one that fits what the line **does**:

  | layout | use it when the line… | `card` |
  |---|---|---|
  | `full` | describes, tells the story (most scenes) | – |
  | `stat` | gives a striking number (the number owns the screen, counts up) | `value` (≤14 chars), `label` (≤40) |
  | `list` | starts a numbered item ("the first invention…") | `n`, `title` (≤26), `sub` |
  | `bullets` | lists 2-4 things (a kit, steps, rules) | `title`, `points` (2-4, ≤48 chars), and `card.at`: a **list** with one phrase per point, copied word for word from the scene's text, so each point appears when it is said (e.g. `"at": ["a radio", "a flashlight", "spare batteries"]`) |
  | `frame` | introduces a specific object, person or place to look at closely (picture framed, text beside it) | `kicker`, `title`, `sub` |
  | `split` | compares two things (then/now, Japan/America, with/without) | `left`, `right` labels; in picks.json `pick` fills the **left** half and `pick2` the **right** half |
  | `quote` | quotes a real, sourced person | `text` (≤160), `who` |
  | `map` | names places, a journey or where something happened (an animated map: zooms in, lights the country, drops pins, optional route) | `title`, `country` (English name, e.g. "Japan") and/or `places`: up to 6 `{name, lat, lon}` with **real coordinates**, `route`: true to draw a line through the places in order |
  | `chart` | compares 2-6 sourced figures (animated bars) | `title`, `unit`, `items`: 2-6 `{label, value}` (numbers from sources.md), `source` (required) |
  | `timeline` | walks through dates (an animated timeline) | `title`, `events`: 2-6 `{year, label}`; `at`: one phrase per event so each appears when it is said |
  | `kinetic` | says the key sentence of a part: the line itself becomes the picture (words land one by one on a dark, paper or gradient background, no footage) | `text` (≤110 chars: the line or its core), `emph` (the word that matters) |
  | `collage` | lists or gathers several things at once (moments of a day, three examples, objects of a time) | none; in picks.json give `pick`, `pick2` and `pick3`: three different pictures, dropped onto the background as prints |

  A layout scene needs enough narration to play: at least map 5 s, timeline 5 s, chart 4.5 s, bullets 4.5 s, collage 3.5 s, quote 3.5 s, kinetic 3 s, frame 3 s, split 3 s, stat 2.8 s, list 2.8 s (`plan.py timeline` refuses shorter ones; merge the scene with the next or use `full`).

  Optional on any `frame` card: `caption` (a polaroid's handwritten line, e.g. "New York, 1931"), `frame` to force one style (clean, polaroid, card, outline, torn, film, taped, stack). On a `split` card: `split` to force one kind (vertical, diagonal, wipe, pip). Left out, the video's recipe chooses (frame_sets / split_sets) and rotates them.

  The layout holds for its first few seconds (stat 4.5 s, list 4.5, frame 5.5, split 5.5, quote: reading time, bullets: until the last point has been said + 2.5 s); a longer scene then continues with normal shots. Cards read once and leave: a card that sits for 8 s feels slow (found live).
- `pop_text` + `text_type`: a short on-screen word for a `full` scene (`year`, `date`, `place`, `name` + `pop_sub` role, `number`, `keyword`, `fact`, `quote`). At most 6 words / 42 characters.
- `emph` (recommended with pop_text): the 1-2 words of pop_text that carry the meaning (`"pop_text": "The state is simpler", "emph": "simpler"`). The text effects set them apart: another font and colour, a hand-drawn underline or circle, a marker stroke, a box. Left out, the longest non-filler word is used.
- `texts` (optional): up to 3 more key phrases in the same scene, each `{text, at, emph}` (text ≤ 6 words, `at` = the words where it appears, copied from the scene's text). Use them in longer scenes so a key idea is on screen when it is said, roughly one text every 10-20 seconds across the video. Key words and facts rotate through the video's 6 text effects by themselves (`text_set` in recipe.json); never write effect names in the plan.
- `at`: the exact words in the scene's text where the text or card should land (the moment they are spoken). If left out, the pop_text or card words are looked for in the text; else the scene start.
- `chapter`: a chapter title (≤40 chars) on the first scene of a new part; videos over 6 min, every 3-5 min. Not on scene 1.
- `treatment` (optional): the look of the scene's full-frame shots. Photos: `kenburns`, `lighttable` (a print on a desk: objects, documents, portraits), `archive_print` (sepia print: the past). Video: `plain`, `drift`, `tilt_shift` (aerials, cities from above), `newsreel` (black-and-white film: the past). Left empty, the renderer picks one that fits each shot from the video's recipe (an archive.org film gets newsreel, an aerial often tilt-shift). Use it where the story asks (the 1970s → archive_print or newsreel), not everywhere. A treatment for the other kind of media is translated, so the intent survives whichever picture is picked: archive_print on a video → newsreel, newsreel on a photo → archive_print, lighttable on a video → plain.
- `visual`: optional per-scene override (`stock`, `archive`, `ai33_image`, `muse_image`, `muse_video`).
- `letterbox` (optional, true): cinema bars for the scene's shots. For 1-3 dramatic lines per video, not more.

**Rhythm rules** (the timeline check enforces the first):
- Never more than **20 s** with no text, card or layout (`pop_text` or `texts` count). `plan.py timeline` lists any stretch that breaks this. Measured on V0006: text was on screen only about a quarter of the time, with gaps of 30-60 s.
- Use a **mix**: in a 10-20 minute video, aim for roughly 1 stat or list per minute, a frame or split every 1-2 minutes, bullets where the script lists things, and `full` scenes in between. Never the same non-full layout twice in a row.
- A listicle title ("Japan's 7 inventions…") gets one `list` card per item, numbered in order.
- Each video must look made for **its** story: the cards carry its facts and names, not generic words.
- Follow the style's `layout_hint` for which layouts suit it.
- `map`, `chart` and `timeline` are drawn in a headless browser (`motion.py`, about 1 minute each on Muse): use them where they carry the story, about 1 per 2-3 minutes, not as decoration. They need no footage (fetch skips them). If the browser can't run, the render shows the same facts as a plain card and lists the scene in `motion_fallbacks`.

If `plan.py timeline` fails, it says exactly why. Fix plan.json and run it again (max 3 times). Its report also shows the pacing: `avg_shot_s`, `longest_shot_s`, `fewest_cuts_in_a_minute`, `montage_scenes`, `text_items`, and `plain_shots_over_cap` (should be empty). Log them.

## Structures (v6)
Every plan names its `structure`, the shape of the whole video. Pick the one the script really has; across a channel
they should vary. `plan.py timeline` refuses a plan with the same structure and nearly the same order of layouts as
one of the channel's last 30 videos (`<work>/fingerprints.json`); it says which, and you change the structure or the
layouts. Each video's recipe is also redrawn when it shares more than half its picks with a recent video's.

| structure | hook | body | ending |
|---|---|---|---|
| `story` | a moment in the middle of the story | chapters in time order, people and places | what it changed |
| `countdown` | the number and the best item teased | `list` cards, one per item, rising to the top one | the top item, then a one-line takeaway |
| `myth_vs_fact` | the belief everyone holds | `split` cards (myth / fact), sources on screen | the real picture in one `kinetic` line |
| `question_answer` | the question as a `kinetic` line | the answers people give, tested one by one | the answer, with its evidence |
| `case_study` | the result first | how it happened, step by step (`bullets`, `timeline`) | what anyone can take from it |
| `then_and_now` | a `split` then/now | the change over time (`timeline`, `chart`, archive treatments) | where it is heading |
| `letter` | "if you are…" spoken to the viewer | the teaching as advice, `quote` cards | a direct instruction for tonight |
| `investigation` | the puzzle and why it matters | clues and sources (`frame`, `map`, documents) | the most likely answer, with what is still unknown |

## Text on screen (v5)
Every video draws, with its recipe: a **type pair** (the display font plus an accent font for emphasised words and a body font for small labels: editorial serif italic, handwriting, marker, mono, elegant italic, classic italic, heavy sans) and a **text set** of 6 layered effects from: word_stagger, mask_rise, tracking_in, bar_reveal, outline_stack, underline_draw, circle_draw, glow_type, big_small, box_stack, brush_marker, highlight, pop, slide_up. Key words and facts rotate through the set (the least used first, never the same twice in a row). Each text is placed in the calmest part of its shot's picture (left, right, upper or lower, not where the picture is busy) and not in the same spot as the text before. Years, dates, places and names keep their stamp / lower-third look. The render report lists `text_effects`, `text_positions` and `text_on_screen` (aim: 0.35-0.5). Full and kinetic captions page by sentence: a page never runs from one sentence into the next. Text avoids bright areas of the picture. Dark clips (brightness under 48/255, measured by fetch) are lifted in the render.

## Footage: candidates → Muse ranks → fetch
Always pass `--sources <the row's Sources>` when it is set (see sheet-schema.md).

**Own clips first.** If the row has `Footage Links`, the inputs step put them in `<job>/own/`. Run `fetch_media.py … --mode own`: it cuts them into pieces at scene changes and draws `candidates/own_NN.jpg`. Look at those sheets before ranking: in picks.json any shot may use `"pick": "own:o7"` (each piece once).

When `footage_ranking` = `on`:
1. `fetch_media.py … --mode candidates --per-shot <candidates_per_shot>` gathers up to N candidates per shot (video first when the style wants video), downloads thumbnails only, and writes `candidates.json` and `candidates/sheet_NN.jpg`. Each row of a sheet is one shot: its id and narration on the left, candidates `c1…cN` with VIDEO/PHOTO and source labels.
2. **Look at every sheet** and write `picks.json`:
   ```json
   {"s0001_0": {"pick": "c3", "score": 8, "backup": ["c1"], "why": "Carter at the coffin matches the line"},
    "s0001_1": {"pick": null, "score": 0, "why": "none show Egypt"}}
   ```
   Every shot in `candidates.json` must have an entry. Score each pick 1-10:
   - **9-10:** shows exactly what the line says (the named person, place, object, event)
   - **7-8:** clearly the right subject or era
   - **6:** related and acceptable
   - **≤5:** wrong country, era or person, a watermark or logo burned in, big foreign text, a low-quality or blurry image, gore or nudity. Don't pick it.
   Also **never pick** (score ≤4), however pretty:
   - anything that looks AI-generated, cartoon, illustrated or 3D-rendered when the line is about real life
   - holiday decoration (Christmas, Santa, gift wrap) unless the line is about that holiday
   - a Western house, street or person for a line about Japan (or any mismatch of country)
   - disaster footage from another event or country presented as the one in the line
   - "lifestyle stock" that only shares a mood (popcorn by a fire for a line about heaters)
   - the same clip already picked for another shot (each clip once per video; fetch refuses repeats)
   - a clip another video of this channel used in the last 120 days: `<work>/used_clips.json` records every video's clips, and candidates / fetch skip them (found in V0009: V0006's Broadway sign and New York street clips again)
   - **a stranger's face under a real person's name.** When the shot's text names a person (lower third, frame or profile card, "who" line), the picture must be that real person (an archive photo whose title names them) or show no identifiable face: a silhouette from behind, hands, the place, a book, a document, a flag. A stock model under "NEVILLE GODDARD" or "ABDULLAH" tells viewers that is him (found live in V0006: a model's eyes as Neville, a stranger in a turban as Abdullah).
   - legible text in the picture that says something else (a bank fraud alert on a phone, an app, a shop sign) when the line is not about it
   **Tag every pick with its subject `kind`**: one word for what the picture mainly shows (phone, sunset, window,
   candle, couple, hands, city, nature, sky, sea, object, portrait, crowd, document, book, room, street, other):
   `{"pick": "c2", "score": 8, "kind": "hands", ...}`. fetch refuses picks where one kind comes 3 times in a row or
   3 times within 30 s, and qc.py reports it. The tag must say what the picture shows: **never change a tag to get
   past the check** (re-pick instead). The video's own subject (the submarine in a submarine video, the machine in
   a video about a machine) gets a looser limit: name it in plan.json as `"main_subject": "submarine"` and tag those
   shots with that word; it may come up to 4 times in 30 s, still never 3 in a row.
   **Read the grey title line under every candidate** (its title or tags from the source). A title naming another country, city or event (e.g. "Ukraine missile strike", "Turkey earthquake", "Christmas market") is a 2, however well the picture fits. A missing title is not a reason to reject.
   A precise **photo** of the right object beats a vague video. Score honestly: a 6 is "acceptable filler", only for connective lines.
   For a `split` shot also give `pick2` (the right side): a different candidate.
   Prefer VIDEO over PHOTO when both fit equally. Avoid picking near-identical images for neighbouring shots.
3. **Round 2 for shots with no good pick** (pick `null` or score below 6). Don't leave them to the fetcher: its automatic search picks blind (live, 5 of 66 blind picks in a 20-minute video showed the wrong thing: a zombie hand, an oden pot, a soap bubble). Write `requery.json` = `{"<shot>": ["<new query>", …]}` with 2-4 **new, more visual** queries per shot: describe what can be filmed (e.g. "hands holding heat pack snow", not "kairo history"), and widen to a related subject when the exact one has no footage. Run `fetch_media.py … --mode candidates --requery requery.json --per-shot <n>`, look at every `candidates/retry_NN.jpg` (new candidates are numbered after the old ones), and update those shots in picks.json. One round 2 only.
4. `fetch_media.py … --mode fetch` downloads the picks (backups if a pick fails) and checks every file. Shots still without a pick are searched automatically and listed in `auto_filled`; the review checks each of them.
5. **Variety check:** look at every `candidates/picked_NN.jpg` (all chosen pictures in story order). If two shots more than a scene apart show **the same people, room, place or shoot** (stock sites sell many clips of one shoot under different ids; found live: the same family at the same table at 0:21 and 2:54), keep the better-fitting one, set the other to its backup (or round 2), delete that shot's `media/<shot>.*` and run fetch again. Only near-identical repeats are caught automatically (`same_shoot_skips`).
   **The opening:** the first 3 shots after the title are bright, clear and striking: no near-black night shot as the hook (found in V0008: 0:06-0:10 almost black under "two in the morning"; show the lit phone or the face, not the dark room).
   Also look for **runs of one kind of picture**: never more than 2 shots of the same kind within 30 seconds (found in V0008: three candle shots in 25 s), never more than 2 in a row of the same kind (sunsets, skies, moons, a phone in hands, a person at a window). Found live in V0006: four sunsets in the last 30 seconds, a sky clip followed by a sky photo. Swap the middle ones for their backups or a round-2 query that shows the line's action.
When `footage_ranking` = `off`, run only `--mode auto`.

**Other outcomes:**
- `fetch_needs_muse`: make each shot in `needs_muse.json` with Muse's own image/video tools (16:9, at least 1280 px wide, no text or logos, video at least `dur` long), save it at `save_as`, and run fetch again.
- `fetch` with failed shots: up to 15% of shots are filled by repeating a neighbour's picture. Beyond that, rewrite those scenes' queries, rebuild the timeline and fetch again (max 2 times).

## Render flags (from the row and Settings)
`render.py --job <dir> --style <style> --title "<Title>" --music <music.mp3|none> [--music-db <music_volume_db>] --sfx <on|off> --sfx-source <ai33|builtin> --sfx-volume-db <sfx_volume_db> --sfx-density <sfx_density> --captions <style|none|keywords|kinetic|full> --intro <intro_card> --chapters <chapter_cards>`

The renderer adds, by itself:
- **Transitions**, picked per cut from the style's mix: cut, fade, flash, whip, zoom punch, glitch, light leak, film burn.
- **Camera moves** on stills: push in, pull out, pans, with a blurred fill behind portrait images and clips.
- **Text and cards:** the animated text from plan.json, the intro title card, chapter cards, and captions timed to the voice.
- **Sound effects** timed to the cuts and text.
- **Audio:** the music, ducked under the voice, and the whole mix normalised to -14 LUFS.

## Ready video rows (the `Video` column)
The user's own video maker made the video (voice-over + music + footage). The row is a **full documentary re-edit** of it:
1. `ready_video.py prep` → `voice.mp3` = the video's whole sound, stereo, untouched; `ready.json`.
2. `ai33.py stt` → `script.txt` + word timings (`--keep-script` when the row gave the script).
3. plan.json as for any video: structure, pacing, layouts, cards, chapters, texts, montage, letterbox.
4. `fetch_media.py --mode ready`: each shot = the ready video's own picture at that moment of the narration (the
   footage the maker chose for that line), cut 0.5 s early so the render shows exactly those frames. Map / chart /
   timeline / kinetic scenes show no footage, so the picture under them is spare: split and collage scenes take
   their 2nd and 3rd pictures from there, then from stock (only if `--sources` names stock), then from the next
   moment. A black moment (a fade-out: brightness under 10/255) shows a nearby moment instead; the creator's own dark shots stay.
5. Music: none unless the row's `Music` names one (then it is levelled under the video's sound as usual).
6. Render, review, qc and upload as for every row. `CREDITS.md` says the footage is the creator's own (plus any
   stock used).

## Languages (v6.1)
Hindi, Russian and Spanish work like English. `render.py` reads the script of the narration (`script.txt`): for
Devanagari or Cyrillic it swaps the recipe's fonts for ones that have the letters (`gfx.localize`), so write
`pop_text`, `card` text, `chapter` and `texts` in the video's language, in its own script (Hindi in Devanagari,
never romanised). `at` phrases are copied from the scene's text as always (Hindi matras included; `।` may end a
sentence). The render report's `text_script` says which script it used.

## Not repetitive, not "template" (YouTube reused / repetitious content)
YouTube demonetises channels whose videos look mass-produced or reuse others' footage without adding much. What keeps these videos clear:
- original research and script, original voice-over, sources listed
- every clip used once per video, and each video's footage chosen for its own lines (no shared intro footage across videos)
- layouts and cards that carry the video's own facts, timed to the narration
- per-video variation: transitions are seeded by the video ID, so no two videos cut alike
- credits for every source in the description
Never download from YouTube or re-upload other creators' videos.

## Visual review (after render, before upload)
1. `review_sheet.py --job <dir>`: contact sheets in `review/sheet_NN.jpg` with one frame from the middle of **every** shot (each tile = time + shot id, 16 per sheet; a 20-minute video with 218 shots gives 14 sheets). Shots nobody ranked are labelled **AUTO** in red: check those first. Look at every sheet.
2. Flag only **clear** problems: the wrong subject, a burned-in watermark or logo, dominant foreign text, gore or nudity, a black or blank frame, on-screen text that is cut off or overlaps other text, **a named real person shown with a stranger's face** (always fix: swap to a no-face picture of the place, an object or a silhouette), legible unrelated text in the picture, or 3+ shots in a row of the same kind of picture.
3. For a bad shot: delete `media/<shot>.*` (not the `.prep.jpg` of other shots), and in picks.json choose another candidate (or change the scene's queries and set its pick to null). Run fetch `--mode fetch`, then render again. Only changed shots re-render. One review round, then move on. Log what changed.

## Music
- `ai33`: `ai33.py music --job <dir> --prompt "<mood>"`, where `<mood>` = `variety.music_moods[recipe.music_mood]` from styles/documentary.json and the job's `recipe.json` (made by plan.py; it exists by this step)
- `drive_folder`: list the audio files in `music_folder`, pick one at random (not the previous video's if possible), and download it as `<job>/music.mp3`. For a video of 5 minutes or more with chapters, also pick a second, different track as `<job>/music2.mp3`.
- Two tracks: pass `--music music.mp3,music2.mp3`. The second takes over at the chapter nearest the middle, with a 2.5 s crossfade. Every track is levelled 20 dB under the voice (measured with `ebur128`), unless `music_volume_db` is set; the render report lists `music_levels_db`.
- `ai33` and a long video: make a second track with another mood from `variety.music_moods` only if credits allow; one track is fine.
- `muse`: Muse's own music tool if it has one → `<job>/music.mp3`. Muse has none today (every run so far logged "no music tool"), so `muse` means: `drive_folder` when `music_folder` holds audio files, else `ai33`, else `generated`. Log which one was used.
- `generated`: `music_gen.py --job <dir>` writes `<job>/music.mp3`: a soft underscore built in Python (pad, bass, plucked arpeggio, a pulse for some moods) from the video's `music_mood`, no service, no internet, about 90 s for 30 minutes. For a second track: `music_gen.py --job <dir> --mood <another 0-4> --out music2.mp3`.
- **A row that asks for music never comes out silent.** When its source fails (the folder is empty or unreachable, AI33 errors or has no credits), fall through: `drive_folder` → `ai33` → `generated`; `ai33` → `generated`. Log the fallback and the reason.
- `none`: voice + sound effects only (only when the row or `default_music` says `none`).

## Quality report (v6)
`qc.py --job <dir>` after the review, before upload. It measures: plain shots over the pacing cap and the minute with
the fewest cuts; text on screen (30-62%) and the same text effect 3 times in a row; subject kinds repeated
(picks.json); repeated frames inside full-frame footage (stutter), black runs over 0.5 s, the share of very dark
seconds; the final loudness (-14 LUFS ±1) and length. A fail costs 20 points, a warning 5; it passes with no fail
and at least 80. Fix a failing video once, then upload it either way with its score in the row's `Quality` column.

## Sound effects
- `sfx_source` = `ai33`: the library `ai33.py sfx-library --work ~/workspace/video-autopilot` is made once (Setup). If it's missing, make it once at the start of a run. Sounds that failed fall back to the built-in ones.
- `builtin`: synthesised sounds, always available, no cost.
- v6: a riser leads into every chapter card and a soft hit lands on stat cards; every sound plays with a slightly
  different pitch and level each time, and the same sound never plays twice within 10 s (a related one is used, or
  it is dropped).

## Time on Muse's computer
`selftest.py` measures `render_speed` (seconds of work per second of video, with v2 effects). Estimate per video = minutes × 60 × render_speed + 45 min (footage + ranking). Start a video only if that fits in the time left in this run (24 h − used − 1 h margin).
