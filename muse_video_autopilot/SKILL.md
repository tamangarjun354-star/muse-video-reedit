---
name: muse_video_autopilot
description: Turns rows of a Google Sheet (a title, or a title plus a script or a voice-over, or a ready video from the user's own video maker to re-edit) into finished, professionally edited 16:9 faceless YouTube videos in Google Drive. It writes the script, voices it with AI33, finds free-licence footage and ranks it, then edits with animated text, captions, transitions, music and sound effects in a chosen style, rendered with ffmpeg. Runs on a schedule with no questions and keeps itself updated from GitHub. Use for "set up video autopilot", "run video autopilot", "process my video sheet", "video autopilot status", "update video autopilot", or a scheduled run.
---

# Muse Video Autopilot

Sheet row in, finished video in Drive out. **Ask the user nothing during a run.** Every step is checked by a script that ends with one JSON line (`{"ok": true, ...}` or `{"ok": false, "step", "error", "retry"}`). Act on that line only, never on a guess. A failed row is marked with its exact reason and the run moves on to the next row.

`SKILL_DIR` = the folder holding this file (`~/workspace/custom-skills/muse_video_autopilot`). Run scripts with `python3 $SKILL_DIR/scripts/<name>.py`.
`WORK` = `~/workspace/video-autopilot`. Job folder for a row = `$WORK/jobs/<ID>/`.

Reference files: read them when you reach their step.
- `references/sheet_schema.json`: the exact sheet (tabs, columns, dropdowns, settings with defaults) and the migrate rule
- `references/sheet-schema.md`: what every column and setting means, and the status rules
- `references/script-guide.md`: research and writing rules
- `references/pipeline.md`: plan.json format, footage ranking, render flags, visual review, music, SFX, timing
- `references/ai33-api.md`: AI33 endpoints
- `references/troubleshooting.md`: known errors and their fixes

## Modes
| The user says / the trigger is | Mode |
|---|---|
| "set up video autopilot", first use, or no `sheet_id` in `$WORK/config.json` | **Setup** |
| a scheduled task, "run video autopilot", "process my video sheet" | **Run** |
| "video autopilot status" | **Status**: read the Dashboard tab and the Videos rows, and report what's being made now, the queue, counts per Status, rows in `ERROR`/`FAILED` with their Error, `last_run` and `skill_version`. Change nothing. |
| "redo V0007" | set that row's Status to `REDO`, then do a **Run** |
| "update video autopilot" | **Update**: wait until `run_lock` is empty, run `update.py apply --channel <Settings.update_channel>`, then do R1's migrate step, then the Netcheck below with the user (new sites may have been added). Report the result. |
| "run netcheck", "check website approvals", "approve the sites" | **Netcheck**: tell the user the cards are coming and to choose "Always allow this site" on each, then `python3 $SKILL_DIR/scripts/netcheck.py --wait 300`; repeat until `ok`. Report the sites. Also run it after every update the user asked for (Update, Test update), while they are there. |
| "test the newest version", "update from main" | **Test update**: wait until `run_lock` is empty, run `update.py apply --channel main` (the newest, not yet proven version), then R1's migrate step and the Netcheck with the user. Use it only for a test video the user asked for. The next scheduled run goes back to `update_channel` (stable). |

---

## Setup (once per person; the only mode that may ask questions)

1. **Connectors.** Confirm Google Sheets and Google Drive are connected (Google Docs is optional: script Docs can also be read through Drive). If one isn't, stop and tell the user: *Settings → Connectors → Google Sheets / Google Drive → Connect*.
2. **Keys, in the Secure Vault only, never in the sheet or chat.** Custom connectors:
   - `custom.ai33`: host `api.ai33.pro`, header `xi-api-key` (**required**)
   - `custom.pexels`: host `api.pexels.com`, header `Authorization` (**required**, free: pexels.com/api)
   - `custom.pixabay`: host `pixabay.com`, query parameter `key` (**required**, free: pixabay.com/api/docs)
   Send all three secure setup links together, in one message, with how to get each free key. Pexels and Pixabay
   are where nearly all modern stock video comes from: without them a video gets only photos and archive film from
   Wikimedia, Openverse, Internet Archive and NASA, often not matching the lines (found on a new account: a test
   video of unrelated photos). **Don't continue until `custom.ai33` and at least one of `custom.pexels` /
   `custom.pixabay` exist**; ask for the missing one again if needed. Only a user who explicitly says "no stock video"
   may skip them: then set `Settings.default_sources` = `wikimedia,openverse,archive,nasa` and tell them the videos will
   be mostly photos. Scripts use them through `dynamic_credentials` (`add_surrogate_to_request` for headers, `url_with_surrogate_query_param` for Pixabay). Check that `scripts/creds.py` matches the helper's signatures.
2b. **Network approvals, now, while the user is here.** First tell the user: "About 15 approval cards are coming now. On each one choose **Always allow this site**; you have 5 minutes." Then `python3 $SKILL_DIR/scripts/netcheck.py --wait 300` touches every website the skill uses at the same time, so all the cards show together, and keeps retrying each site while its card waits. Don't start anything else until it finishes. If it isn't `ok`, list its `blocked_sites` and run it again with the user. Without this, a scheduled run meets each new site at night, its card times out, and that source is lost for the run (the Browser settings don't cover programs).
3. **Version.** `python3 $SKILL_DIR/scripts/update.py apply --channel stable`, so the newest tested version is installed and `VERSION` is written.
4. **Selftest.** `python3 $SKILL_DIR/scripts/selftest.py --live`. All required checks must pass (that includes
   `stock_video`: a working Pexels or Pixabay key). Keep `render_speed`.
5. **Motion graphics.** `python3 $SKILL_DIR/scripts/motion.py setup` installs Node packages and a headless Chrome into `$WORK/tools/motion` (kept across restarts) and renders a 1-second test. If it fails, report the error; videos still render (map/chart/timeline scenes become plain cards).
6. **Sound library.** `python3 $SKILL_DIR/scripts/ai33.py sfx-library --work ~/workspace/video-autopilot` (made once; sounds that fail fall back to the built-in ones).
7. **Drive.** Folder `Muse Video Autopilot` with subfolders `Output` and `Music` (search first; reuse if present).
8. **Sheet.** Create the spreadsheet named in `sheet_schema.json` inside that folder, exactly as the JSON defines it:
   - all tabs, header rows bold and frozen, dropdowns
   - every Settings row with its default and help, plus `output_folder`, `music_folder`, `render_speed`, `skill_version`
   - Styles rows from `styles/*.json` (`name`, `label`, `description`)
   - one example row in `Videos`: Title `The Discovery of Tutankhamun's Tomb`, Minutes `2`, Status `SKIP`
   Read it back to verify.
9. **Voice.** Ask for the AI33 voice ID, or list voices (`GET /v3/voices?provider=elevenlabs&language=English`) for the user to pick. Check it with `ai33.py preflight --voice <id>`, then write it to `Settings.voice_id`.
10. **Save** `$WORK/config.json`: `{"sheet_id", "sheet_url", "output_folder_id", "music_folder_id"}`.
11. **Schedule** two daily tasks in the user's timezone, at 06:00 and 18:00, body: `Follow ~/workspace/custom-skills/muse_video_autopilot/SKILL.md in Run mode. Do not ask questions.` (no duplicates). If the user asked to test first, skip this step until they approve.
12. **Tell the user** the sheet link, the folder link and the schedule, and that adding titles is all they need to do.

---

## Run (scheduled or on request: no questions)

### R1. Start
1. Read `$WORK/config.json`. If it's missing, find the spreadsheet in Drive. 0 or 2+ found → stop with "run Setup".
2. **Lock:** if `Settings.run_lock` is set and less than 20 hours old, log `run skipped: previous run still working` and stop. Otherwise write `run_lock` = `<run id> <ISO time>`.
3. **Auto-update** (when `auto_update` = `on`): `update.py check --channel <Settings.update_channel>` (blank → `stable`). If `update` is true, run `update.py apply --channel <same>`. On `ok` → log `updated <from>→<to>` and re-read this SKILL.md before continuing (it may have changed). On failure, it has already rolled back: log the error and continue on the current version. Write `Settings.skill_version` = the installed sha.
4. **Migrate the sheet** to `references/sheet_schema.json` by its `migrate` rule. If anything was added, log it.
5. Read all four tabs and map columns by header name. **Every write goes by that map too**: Status, Step, Error, results and any row you add are placed in the column whose header matches, never by position or by the order in sheet_schema.json (V0010: a row written in schema order shifted five values three columns left and Step wrote into Error). After adding or rewriting a row, read it back and check each value sits under its header. Validate Settings: `voice_id` prefix (a bare 20-character ElevenLabs ID is fine: `ai33.py` adds `elevenlabs_` and preflight returns the full ID; write it back only to the cell it came from: a row's `Voice ID` stays in that row and never replaces `Settings.voice_id`), `default_style` exists, numbers are numbers. Bad values fall back to the defaults in sheet_schema.json, and each one is logged.
6. `netcheck.py --quick` (20 s, nobody needs to click): its `blocked_sites` go to the Dashboard's `Needs you` as "approve <sites>: say 'run netcheck' while you're here", and fetch_media.py leaves those search sources out of this run from the start (so no card sits unanswered at night). It never stops the run; only a blocked essential site (ai33.pro, googleapis) is a problem, and then the step that needs it fails as usual.
7. `selftest.py`: if it fails, log the reason, write it to the Dashboard ("stopped: …"), clear the lock, and stop.
8. **Relay check** (any row `RUNNING` with `Step` = `upload: waiting for PC relay`): see "Relay check" below.
9. If `sfx_source` = `ai33` and `$WORK/sfx_ai33/` has fewer than 12 sounds, run `ai33.py sfx-library` once.
10. **Dashboard:** fill the `Dashboard` tab (format in sheet_schema.json): run status, queue, counts, what needs the user, recent problems, version, credits. If the selftest reports `stock_keys` empty, `Needs you` says: "add your free Pexels and Pixabay keys (say 'set up the Pexels and Pixabay keys'): without them videos use photos only", and every row's `visuals` log line repeats it.

### R2. Pick rows
Apply the status rules (sheet-schema.md). Give every picked row an `ID` if it has none. Go in sheet order. Start a row only if its estimated time (pipeline.md "Time"; a ready video's minutes = its length) fits in what is left of this run and fewer than `max_videos_per_run` have been done. Other rows wait for the next run.

### R3. Per row: in this order, updating the row at every step
Before each step: `Status`=`RUNNING`, `Step`=<step>, `Updated At`=now, and the Dashboard's `Now making` / `Current step` / `Progress` (render progress from `state/render_progress.json`; update it about every 10 minutes during long renders). After each step: one `Log` line. A step whose outputs already exist and are valid is skipped (a stopped row resumes). On `REDO`: delete `$WORK/jobs/<ID>/` and set `Attempts`=0 first.

**Ready video rows** (the row's `Video` cell has a link): the user's own video maker already made the video, with its voice-over and its music. Muse makes **no script and no voice** for it: it keeps the video's whole sound exactly as it is and fully re-edits the picture as a documentary (layouts, cards, chapters, text effects, captions, transitions, treatments), cutting every shot from that video at the same moment of the narration. Steps 1-6 below say what changes for them; steps 7-10 are the same as for every row. If the row also has an `Audio` link, `Video` wins (log it).

Resolve per row (row value → Settings default): style (one style, `documentary`; old names map to it), minutes, visuals, sources, music, sfx, captions, voice; from Settings only: `sfx_volume_db` (default -6), `sfx_density` (default low). `captions`=`style` uses the style's `captions_default`. `sources` blank → `default_sources` → none (then `Visuals` decides).

1. **inputs**: job folder. Script cell: text → `script.txt`, or a Docs/Drive link → read it → `script.txt` (a Google Doc: with the Docs connector, or if that isn't connected, through the Drive connector by exporting the file as `text/plain`). Only if both fail → `ERROR` "can't open the Script link". Footage Links cell: each link → `$WORK/jobs/<ID>/own/` (Drive files and folders: download them with the Drive connector; every other link: `python3 $SKILL_DIR/scripts/links.py --job <dir> --links "<the cell>"`, which uses yt-dlp for pages and curl for files, skips YouTube links, and rejects clips under 960 px wide). Log each skipped link with its reason; the row carries on with the other sources. links.py finds yt-dlp by itself and, if a restart wiped it, installs it into `$WORK/tools/pylib` (kept across restarts). Audio cell: download → `ffmpeg -i <file> -ac 1 -ar 44100 -b:a 160k voice.mp3` → must have audio and last over 10 s.
   **Video cell** (ready video): a Drive link → download the file with the Drive connector into `$WORK/jobs/<ID>/ready/` (keep its name and extension) and check the local size equals the size Drive reports; any other link → `python3 $SKILL_DIR/scripts/links.py --job <dir> --links "<the cell>" --into ready`. Then `python3 $SKILL_DIR/scripts/ready_video.py prep --job <dir>`: it checks the video (picture, sound, at least 10 s) and writes `voice.mp3` (the video's whole sound, voice + music, untouched) and `ready.json`. A download that fails → `ERROR` "can't download the Video link" (retry next run).
2. **script** (no Script, no Audio and no Video): script-guide.md, research included → `sources.md`, then `script.txt` → `plan.py check-script --job <dir> --minutes <m> --voice <voice> --speed <voice_speed>` (sized to the voice's measured pace), fixing until ok (max 3). Script given: clean it, then `plan.py check-script --job <dir>`.
3. **voice**: ready video → `ai33.py stt --job <dir>` (add `--keep-script` when the row also gave a script); never `tts`. With a given script, stt checks it against what the voice really says: if under 75% matches (`script_mismatch`: true), it uses the voice's own words instead (the given one stays in `script_given.txt`); write "Script didn't match the video's voice (<script_match>): used the voice's words" in the row's `Notes`. Audio given → `ai33.py stt --job <dir>` (add `--keep-script` when the row also gave a script: your words stay, only the word timings are taken). Its `timing` must name a transcript file; if it says "none", log it (text will be timed by word count). No audio → `ai33.py preflight --voice <id>` then `ai33.py tts --job <dir> --voice <id> --speed <s>` (it writes `transcript.srt` too).
4. **plan**: write `plan.json` per pipeline.md like a documentary editor: a `structure` (pipeline.md "Structures": story, countdown, myth_vs_fact, question_answer, case_study, then_and_now, letter, investigation) that fits this script and differs from the channel's last videos; `pacing` from the topic; scenes = the script's exact words; a `layout` per scene (stat / list / bullets / frame / split / quote / map / chart / timeline / kinetic / collage / full) with its `card`; `letterbox` on 1-3 dramatic lines; `at` = the words the text lands on; `shot_queries` so every shot shows something different; `pop_text` + `emph` on full scenes and `texts` in longer scenes (something on screen at least every 20 s); `montage` scenes for runs of examples; `chapter` titles for videos over 6 min → `plan.py timeline --job <dir> --style <style>`, fixing until ok (max 3). A ready video gets the same full plan (its scenes = the transcript's words): write `queries` / `shot_queries` as usual, they are used only when a shot is swapped to stock in step 5. Use `split` and `collage` sparingly (about one each per 5 minutes): their 2nd and 3rd pictures come from the moments under map / chart / timeline / kinetic scenes, else from stock (only if Sources allows it), else they repeat another moment of the video.
5. **visuals**: **ready video** → `fetch_media.py --job <dir> --style <style> --mode ready` (plus `--sources` when set): every shot is cut from the ready video at its moment of the narration, and the 2nd/3rd pictures of split and collage scenes come from the moments that map/chart/timeline/kinetic scenes cover, else from stock when `--sources` allows it. No ranking. Look at every `candidates/picked_NN.jpg`; a shot that is clearly bad (black, a burned-in logo or watermark, the maker's own caption text in it) → delete its `media/<shot>.*` and run `--mode auto` with stock `--sources` for it (or skip the fix when no stock source is allowed). Then go on to step 6. Every other row: if `own/` has files: `fetch_media.py --mode own` and look at `candidates/own_NN.jpg` first. With `footage_ranking` = `on`: `fetch_media.py --mode candidates` → look at every `candidates/sheet_NN.jpg` and write `picks.json` (scoring rules in pipeline.md) → for shots with no good pick, round 2 with new queries (`--requery`, pipeline.md) and update picks.json (each pick with its subject `kind`; collage shots also `pick2` and `pick3`) → `fetch_media.py --mode fetch` (it refuses picks where one kind of picture comes 3 times in a row or 3 times in 30 s: choose others) → the variety check on `candidates/picked_NN.jpg` (pipeline.md): no two shots from the same shoot. With it `off`: `--mode auto`. Always pass `--job --style --visuals --ai-images-max`, and `--sources` when set. The fetch result's `repeated_clips` must be empty. Handle `fetch_needs_muse` and `fetch` failures as in pipeline.md.
6. **music**: ready video → the row's `Music` blank means **`none`** (its music is already in its sound); a `Music` value on the row (for a video exported without music) is made as in pipeline.md and laid under the video's sound. Every other row: as in pipeline.md → `music.mp3` (videos of 5 min or more with chapters: also `music2.mp3`, a different track, and pass both). Only `none` means no music: any other choice that fails falls through to the next (`drive_folder` → `ai33` → `generated` with `music_gen.py`), so a video never comes out silent by accident.
7. **render**: `render.py` with the flags in pipeline.md ("Render flags"). It checks its own output (streams, 1920x1080, length = voice ±1 s, no black >2 s) and resumes if stopped.
8. **review**: the visual review in pipeline.md (a frame of every shot, `AUTO` shots first), one round. Then **quality**: `qc.py --job <dir>`. If `pass` is false, fix what its `fails` name (one round: re-pick shots, adjust the plan or the text, render again; only changed shots re-render) and run it again. Write `score` to the row's `Quality` column either way (e.g. `92`, or `74: stutter at 3:10`), and log its fails and warnings.
9. **upload**: in `output_folder`, folder `<ID> - <Title>` (strip `/\:*?"<>|`). Upload `out/video.mp4`, `script.txt`, `voice.mp3`, `CREDITS.md`, and `description.txt` (2-3 sentence summary + a blank line + CREDITS.md). Read each file's size back: it must equal the local size. Retry up to 3 times. **The video, in this order** (Muse's Drive tool sends a file in one unchunked request that Google's server often breaks on big files: about 1.8 GB mostly failed, 1.2 GB about half the time, a 1.9 GB file did get through once, 770-800 MB always went through):
   1. the full-quality `out/video.mp4`, 2 tries (a 3rd if it is under 1 GB). Upload nothing else at the same time.
   2. still failing and over 750 MB: `fit_size.py --job <dir>` (750 MB, HEVC for long videos; the original stays in `render/video_full.mp4`), 3 tries.
   3. still failing: `fit_size.py --job <dir> --max-mb 550` (made again from the original), 2 tries.
   4. still failing: `ERROR` with the exact error, job folder kept (the next run starts at 1 again).
   Log every try (size, how long, result) and write the uploaded size in `Notes` when it wasn't the full one (e.g. "uploaded 750 MB HEVC fit of 1.8 GB"). Upload the 4 small files first: they always go through.

   **PC relay route** (instead of 1-3 above) when `Settings.pc_relay` = `on`, `out/video.mp4` is over 1000 MB, and `<output_folder>/_pc_relay_alive.json` exists with `t` less than 6 hours old (the user's PC is on; without it, use 1-3 and log "PC relay off: shrinking"):
   1. `relay_parts.py --job <dir>` → exact 500 MB pieces in `out/relay/` plus `relay.json` (sizes and SHA-256). No re-encode.
   2. In the video's Drive folder, make a subfolder `_relay`. Upload the pieces one at a time in `upload_order`, each read back to its exact size, 3 tries each (a 500 MB piece goes through like the 770 MB files did). Upload `relay.json` **last**, only after every piece is there: the PC starts when it sees it.
   3. `Status` stays `RUNNING`, `Step` = `upload: waiting for PC relay`, `Notes` += "full <size> MB video: pieces uploaded, the PC joins them", Log it. Delete the local `out/relay/video.mp4.part*` (keep `relay.json` and `out/video.mp4`). Go on with the next row; the relay check finishes this one.
   A piece that fails 3 times → use 1-3 above instead (log why).

10. **done**: `Status`=`DONE`, clear `Step`/`Error`, fill `Video Link`, `Folder Link`, `Script File`, `Duration` (mm:ss), `Updated At`. Delete `media/`, `render/` and `candidates/` in the job folder (keep the rest 7 days).

### Relay check
For each row `RUNNING` with `Step` = `upload: waiting for PC relay` (at the start of every run, and at the end, see R5):
- List the video's Drive folder. A `video.mp4` whose size equals `relay.json`'s `size` → the PC has joined it: do step 10 (**done**) with that file's link as `Video Link`, Log "PC relay: full <size> MB video in Drive".
- `_relay/relay_done.json` but no matching `video.mp4` yet → Drive for desktop is still uploading it: leave it.
- Still nothing after 24 hours (`Updated At`), or `_pc_relay_alive.json` is more than 6 hours old → give up waiting: upload `_relay/relay_cancelled.json` (`{"reason": ...}`; the PC then leaves those pieces alone), then do upload steps 1-3 above with the local `out/video.mp4`, and write "PC relay timed out: uploaded <size> MB" in `Notes`. If the job folder is gone (the computer was reset), `ERROR` "PC relay timed out and the local video is gone: set REDO".
- `_relay/relay_error.json` (the PC found a damaged piece or ran out of space; its `error` says which) → give up waiting at once, as in the line above, and put the error in `Notes`.
- While waiting, don't change `Updated At` (the 24 hours count from it) and don't log anything unless something changed.
The pieces stay in `_relay` (Muse never deletes in Drive): the user can delete that folder, or set `delete_parts_after_join` on the PC.

### R4. On a failed step
- `Status`=`ERROR`, `Step`, `Error`=<the script's `error`, or your exact reason>, `Attempts`+=1, `Updated At`, plus a Log line.
- `Attempts` ≥ 3, or an input problem with `retry: false` (bad link, unknown style, script too short for its content) → `FAILED`. A person fixes the input and sets `REDO`.
- Account-wide problems (AI33 auth or credits, Drive quota, connector gone) → mark this row and start no new rows. Say so in `last_run`.
- Continue with the next row.

### R5. End
- `Settings.last_run` = `<ISO time>: <n> done, <n> errors, <n> left`.
- Dashboard: `Run status` = idle, final counts, queue for the next run, `Needs you`, `Recent problems` (each with what was done about it).
- If a row went to `upload: waiting for PC relay` in this run: run the Relay check every 5 minutes for up to 45 minutes (the PC joins every 15 minutes, then Drive for desktop uploads), so the row is usually DONE before the run ends. Then stop waiting: the next run checks again.
- **Always** clear `run_lock`, even after an error.
- If anything is `ERROR`/`FAILED`, an update was rolled back, or AI33 credits are low, send the user one short message. Otherwise send no message.

## Hard rules
- No questions during Run. When unsure, choose the safer option and log why.
- Keys live only in the Secure Vault: never in the sheet, a file, a log or a message.
- **Settings writes go by key, never by position:** find the row whose `Key` cell equals the setting (run_lock, last_run, render_speed, skill_version...), write column B of that row, then read it back. Only `run_lock`, `last_run`, `render_speed`, `skill_version` and `schema_version` are the skill's to write; every other setting is the user's.
- Facts in written scripts come only from sources in `sources.md`.
- A ready video's sound is never replaced, re-voiced or re-written: its voice and music go out exactly as the user made them (only the final loudness is levelled to -14 LUFS).
- Footage only from the sources in `fetch_media.py` or AI-generated as the row asks. Never download from YouTube or sites whose terms forbid it. Every video ships with `CREDITS.md`.
- Never delete anything in Drive. Never touch rows that are `DONE`, `FAILED` or `SKIP`.
- Keep every file a run needs (helper scripts, partial picks, downloads) in the job folder or `$WORK`, never in `/tmp`: the computer can restart mid-run and `/tmp` is wiped (seen live). Scripts resume from what is in the job folder.
- A website approval needed during a scheduled run means one was missed at setup: **never wait for it** (a night run once sat for hours on archive.org / nasa.gov / wikimedia.org cards). A search source that doesn't answer is switched off for the rest of the run by `fetch_media.py` (its result lists `blocked_sources`): carry on with the other sources, write "skipped <sources>: website approval needed" (the fetch result's `approval_needed`) or "skipped <sources>: did not answer" (`blocked_sources`) in the row's `Notes` and the Log, put it in the Dashboard's `Needs you`, and tell the user to run `netcheck.py` with you once. Only when the video can't be made without the site (the voice, AI33, Drive, the sheet) mark the row `ERROR` with "needs website approval: <site>" (retry next run).
- A row with a `Script` or `Audio` but an empty `Title`: take the title from the script's first heading if it has one; otherwise write a title for it in the style of the channel's other titles (what the video is about and why it matters, under 90 characters, never the script's opening words or half a sentence: V0012 got "On Highway 162 in Oroville, California,"). Write it into `Title`, log it, and make the video. A row with neither title nor script is skipped and listed in `Needs you`.
- Don't edit the skill's files by hand. Fixes come from GitHub through `update.py`. If a script is broken, report it with the exact error.
