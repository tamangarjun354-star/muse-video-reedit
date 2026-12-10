# Muse Video Autopilot: Re-Edit

This is the Re-Edit edition of Muse Video Autopilot: everything the original does, plus a **Video** column that
turns a ready video from your own video maker into a full documentary re-edit, and full Hindi, Russian and
Spanish text. It installs and updates from this repo.

A skill for [Muse](https://muse.ai) that turns a Google Sheet into finished, professionally edited YouTube videos.

Add a row with a **title**, or a title plus your **script** or your **voice-over**, or a **ready video** from your own video maker (see below). Twice a day Muse picks up new rows and does the rest:
1. Researches and writes the script (title-only rows)
2. Voices it with **AI33** (your voice ID), with a transcript for timing
3. Plans the edit **scene by scene like a documentary editor**: each scene gets a layout that fits what the narration does, and its own search for each shot. It finds footage from the sources you allow (Pexels, Pixabay, Wikimedia Commons photos and videos, Openverse, Internet Archive, NASA, **your own clips**, or AI33 images for gaps; only public domain, CC0 and CC BY material, never share-alike or non-commercial), **looks at the candidates and picks the best**, and never uses a clip twice
4. Edits it in your chosen style:
   - scene layouts: full-screen **stats** that count up, **numbered list** cards, **bullet** lists that tick in as they're said, a **framed** picture with a text panel, **split screens** for comparisons, **quote** cards
   - animated text that lands on the exact word being spoken: typed date stamps, lower thirds, counters, highlights
   - an intro title card and chapter cards
   - word-by-word captions
   - transitions: whip, zoom punch, flash, glitch, light leak, film burn, fade
   - camera moves, colour grade, music and sound effects
5. Renders 1920×1080 (up to 60 min) and puts it in Google Drive with the script, voice, credits and a description
6. Writes the link and status back into the sheet

There are no questions during a run. Every step is checked, failures go into the row with the exact reason and are retried on the next run, and the other rows carry on. The skill **updates itself** from this repo: each run installs the newest version, tests it, and rolls back if the test fails.

## Ready videos: a documentary re-edit of a video you already made
Put a Drive link to a finished video (voice-over and music already in it) in the row's **Video** column. Muse
keeps its sound exactly as it is, times the words with AI33 speech-to-text, plans the edit like any other video
and re-cuts the picture: every shot comes from your video at the same moment of the narration, with layouts,
stat / list / quote cards, maps, timelines, chapter cards, layered text, captions, transitions and treatments on
top. No script, no voice, no extra music (unless the row's `Music` asks for it). The final video goes to Drive
the same way. Export your video without burned-in captions, or set `Captions` to `keywords`, so text isn't doubled.

## Languages: English, Hindi, Spanish, Russian
The language is read from the video's own words, nothing to set. Hindi (Devanagari) and Russian (Cyrillic) videos
swap every font of the recipe for a matching design that has those letters (Teko, Baloo 2, Noto Sans / Serif
Devanagari, Kalam for Hindi; Oswald, Montserrat, Playfair, Inter, Caveat for Russian), Hindi words are matched
with their matras (so text and captions land on the right word, and `।` ends a sentence), and letter-by-letter
effects never split a Hindi letter. For scripts Muse writes, `Settings.language` is the language it writes in.

## One style, a new look every video
There is one style, `documentary`. Every video gets its own **recipe**, picked at random and kept for that video (`recipe.json` in its job folder):
- a colour palette (8), a display font (9), a **type pair** for emphasised words and labels (7: editorial serif italic, handwriting, marker, mono and more), a set of 6 **layered text effects** out of 15 (5 sets), a **pacing** (calm, medium, punchy), a **card set** (5: one design per chapter, title, stat, list, name and quote card, from 18 designs), a **frame set** (5: 4 of 8 picture frames: clean, polaroid with a handwritten caption, rounded card, outline, torn paper, 35 mm film strip, taped print, a stack of prints), a **split set** (vertical, diagonal, a wipe, picture-in-picture), a **texture over the whole video** (none, film dust, paper, a highlight glow), a colour grade (7), a transition mix (8, with iris, diagonal wipe, bars, brush, dip-to-colour and blur moves besides cuts, fades, whips, light leaks and film burns), a texture (3), text animations (4), text placement (3) and a music mood (5): billions of combinations, and a new recipe is redrawn if it shares more than half its picks with one of the channel's last 30 videos
- **pacing that moves like an edit, not a slideshow**: shot lengths vary around the pacing's target, cuts land on word and phrase boundaries, plain footage never stays longer than 4.5-6.5 s, and `montage` scenes cut fast through runs of examples
- **text that is designed, not stamped**: key words come in with layered effects (words rising in turn, a hand-drawn underline or circle, a marker stroke, stacked boxes, outline echoes, a small label over a big word…), the important word set in the accent font and colour, each text placed in the calmest part of its picture
- a **treatment for every shot**, chosen by what the shot is: plain or drifting video, Ken Burns on photos, a photo print on a **light table**, an **archive print**, **newsreel** film for archive footage, **tilt-shift** for aerials

Muse also picks a **structure** for the whole video (story, countdown, myth vs fact, question and answer, case study, then and now, letter, investigation) and a **layout per scene** from what the narration says (stat, numbered list, bullets, framed picture, split screen, quote, a **kinetic** sentence that becomes the picture, a **collage** of three prints, and three **motion graphics drawn in a headless browser**: an animated **map** that flies in, lights the country, drops pins and draws a route; an animated **chart**; an animated **timeline**), so even two videos with the same recipe cut differently. A plan with the same structure and nearly the same order of layouts as a recent video is refused, and no stock clip is reused across the channel for 120 days.

**Sound:** music levelled 20 dB under the voice by measurement, a second track taking over at a chapter in longer videos, a riser into every chapter, and sound effects that never repeat exactly or within 10 s.

**Quality report:** after every render `qc.py` scores the video (pacing, text coverage, effect and subject repeats, stutter, black or very dark picture, loudness, length). A failing video gets one fix round; the score goes to the row's **Quality** column. Muse can set any scene's treatment in its plan, and any recipe entry can be changed in `recipe.json` before the render. The old style names (`history_documentary`, `true_crime_mystery`…) still work: they mean `documentary`, leaning to the matching look.

Shot treatments are our own ffmpeg work. Some of the ideas (light table, newsreel, tilt-shift, archive print) were inspired by the film styles in [Lemo-Opuscar](https://github.com/lemomo-ai/lemo-opuscar) by Lemomo (LemoLab); none of its code or docs is copied.

## Setup (about 10 minutes, once per Muse account)
No sheet template to copy: Muse builds the sheet itself from [sheet_schema.json](muse_video_autopilot/references/sheet_schema.json), in the Google account connected to that Muse.

1. **Muse → Settings → Connectors:** connect **Google Drive** and **Google Sheets** (and **Google Docs** if you will paste scripts as Docs: optional, Muse can also read them through Drive).
2. Send Muse:
   > Install the skill from https://github.com/tamangarjun354-star/muse-video-reedit (folder `muse_video_autopilot`), then set up video autopilot. Don't create the schedule until I approve a test video.
3. Muse asks for your keys through **secure links** (they go into Muse's Secure Vault, never into the sheet or chat):
   - **AI33** API key (required: voice, speech-to-text, music)
   - **Pexels** and **Pixabay** API keys (**required**, free: pexels.com/api and pixabay.com/api/docs). They are where the modern stock video comes from: without them videos get only photos and archive film, often unrelated. Setup won't finish without at least one, and the Dashboard warns if they go missing
4. Give Muse your **AI33 voice ID** (or let it list voices for you to pick). Not needed if you always supply your own audio.
5. Muse installs the newest version, runs a self-test, makes the sound-effect library, and creates the **Video Autopilot** sheet and Drive folder. It gives you both links.
6. **Test:** add one row to `Videos` (Title + your Audio link, or Title only + Minutes, or Title + your ready video's Drive link in **Video**) and say **"run video autopilot"** (a fresh Muse side chat per test keeps it focused). Watch the video.
7. **Schedule:** when a test video looks right, say **"create the 06:00 and 18:00 schedule"**.

**Website approvals:** Muse asks you once per website a program contacts ("Allow Muse to share information with …?"). Muse's Browser settings don't cover this. During setup Muse runs `netcheck.py`, which touches every site the skill uses; choose **"Always allow this site"** on each card and scheduled runs never stop to ask. The sites: ai33.pro, pexels.com, pixabay.com, wikimedia.org, openverse.org, staticflickr.com, archive.org, nasa.gov, github.com, npmjs.org, googleapis.com, pypi.org, pythonhosted.org, nodesource.com, ubuntu.com. Already set up? Tell Muse **"run netcheck"**.

Then just add rows. To see progress, say **"video autopilot status"**; to update now, **"update video autopilot"**. Audio and script files must be readable by the Google account connected to that Muse (in its Drive, or shared with it). Use one sheet per Muse account.

## The sheet (short version)
`Videos`: **Title** (required) · Script · Audio · Style · Minutes · Visuals · Music · SFX · Captions · Voice ID · Notes · **Sources** (exactly where footage may come from, e.g. `pexels,pixabay,wikimedia,archive,nasa,own` for real footage only, or `own` for only your clips) · **Footage Links** (your own or licensed clips: Drive links or direct file links), then the columns Muse fills: Status, Step, Error, Video Link…
`Dashboard`: what's being made now, its step and time left, the queue, counts, what needs you, recent problems.
`Settings`: voice, defaults for every column, music folder, sound source, intro and chapter cards, footage ranking, limits, auto-update.
The exact definition is [sheet_schema.json](muse_video_autopilot/references/sheet_schema.json), explained in [sheet-schema.md](muse_video_autopilot/references/sheet-schema.md). Older sheets are upgraded automatically: missing columns and settings are added, and nothing of yours is changed.

To redo a video, set its Status to `REDO`. To skip one, set it to `SKIP`.

## Good to know
- **Render time:** Muse's computer has no GPU. The self-test measures the real speed, and each run only starts videos that fit in its time.
- **Licences:** footage comes only from free-licence sources and the clips you give it. It never downloads from YouTube (YouTube's terms forbid it, and reposting other channels' clips is what YouTube's reused-content rules demonetise): to use a clip you own, upload it to Drive and put the link in Footage Links. `CREDITS.md` and `description.txt` list the credits for your YouTube description.
- **Costs:** AI33 credits for voice (and for AI images, music or AI33 sound effects if you choose them). Pexels, Pixabay, Wikimedia, Openverse, Internet Archive and NASA are free.

## Versions: stable and main
- **`stable`** is what every Muse install runs on its schedule (`Settings.update_channel` = `stable`, the default). A version reaches `stable` only after it has made a real test video that passed review.
- **`main`** is the newest work. To try it, tell Muse **"test the newest version"** (it installs `main` for that one test), add a row and run it. Scheduled runs keep using `stable`.
- **Promoting** a tested version (maintainers): `git push origin <tested commit>:stable`. Every install picks it up on its next run, tests it and rolls back if its selftest fails.

## Repo layout
```
muse_video_autopilot/
  SKILL.md            what Muse follows (Setup / Run / Status / Update)
  skill.yaml
  scripts/            ai33.py  plan.py  fetch_media.py  links.py  render.py  gfx.py  fx.py  motion.py  review_sheet.py  update.py  selftest.py  common.py  creds.py
  motion/             render.mjs (Node + Puppeteer) and our HTML designs for map / chart / timeline; packages install into the work folder
  styles/             one JSON per style
  references/         sheet schema (json + md), script guide, pipeline rules, AI33 API, troubleshooting
  assets/fonts/       open-licence fonts (OFL / Apache 2.0, licences included)
```

## Licence
MIT. Fonts keep their own licences (in `assets/fonts/`). Installed at setup, not included: Puppeteer (Apache-2.0), d3-geo, d3-array, topojson-client and world-atlas (ISC); map data from Natural Earth (public domain).
