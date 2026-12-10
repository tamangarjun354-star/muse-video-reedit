# The control sheet

One Google Sheet controls everything. **`sheet_schema.json` is the exact definition**: Setup creates the sheet from it, and every run *migrates* an older sheet to it. Migrating adds missing tabs, columns and settings, and never deletes, renames, reorders or overwrites anything. Muse finds columns **by header name**, so a person can reorder columns safely. Renaming a header breaks it.

## Tab `Videos`: one row per video

| Column | Who | Meaning |
|---|---|---|
| `ID` | Muse | `V0001`, `V0002`, … Assigned once. It names the job folder and the Drive folder. |
| `Title` | **you, required** | The video title. A row with no title is ignored. It is also used for the intro title card. |
| `Script` | you | The narration: pasted text, or a link to a Google Doc / Drive text file. |
| `Audio` | you | A Drive link to a finished voice-over (mp3, wav or m4a). If set, AI33 voice is not used. |
| `Video` | you | A Drive link (or a direct file link) to a **ready video** from your own video maker, with its voice-over and its music in it. Muse keeps that sound exactly as it is and fully re-edits the picture as a documentary: every shot is cut from your video at the same moment of the narration, then layouts, cards, chapters, text effects, captions, transitions and treatments are added. No script or voice is made. `Music` blank = no extra music (yours is already in it). Export the video **without burned-in captions**, or set `Captions` to `keywords`/`none`, so text doesn't appear twice. |
| `Style` | you | One of the names in the `Styles` tab. Blank means `default_style`. |
| `Minutes` | you | Target length (1-60) for a script Muse writes. Ignored when Script, Audio or Video is given. |
| `Visuals` | you | `mixed` · `stock` · `archive` · `ai33_image` · `muse_image` · `muse_video`. Blank means `default_visuals`. |
| `Music` | you | `none` · `ai33` · `drive_folder` · `muse` · `generated` (made in Python, free). Muse has no music tool yet: `muse` uses `drive_folder`, else `ai33`, else `generated`; a source that fails falls through the same way. Blank means `default_music`. |
| `SFX` | you | `on` · `off`: sound effects on transitions and text. Blank means `default_sfx`. |
| `Captions` | you | `style` (the style decides) · `none` (no text at all) · `keywords` (animated key words only) · `kinetic` (key words + word-by-word captions) · `full` (key words + plain captions). Blank means `default_captions`. |
| `Voice ID` | you | AI33 voice for this row only. Blank means `voice_id`. |
| `Status` | Muse (you may set `REDO`/`SKIP`) | blank/`NEW` → `RUNNING` → `DONE`, or `ERROR` → `FAILED`. |
| `Step`, `Attempts`, `Error` | Muse | Where it is or where it failed, how many tries, and the exact reason. |
| `Script File`, `Video Link`, `Folder Link`, `Duration`, `Updated At` | Muse | Results. |
| `Quality` | Muse | The quality report's score (0-100) and, below 80, what failed (qc.py). |
| `Notes` | you | Extra instructions for this video (angle, facts to include, things to avoid). |
| `Sources` | you | Exactly where footage may come from, a comma list: `pexels`, `pixabay`, `wikimedia` (photos and videos), `openverse` (openly licensed photos from Flickr, museums and more), `archive`, `nasa`, `own`, `ai33_image`. Only public domain, CC0 and CC BY material is ever used (never CC BY-SA or NC). Examples: real footage only = `pexels,pixabay,wikimedia,openverse,archive,nasa,own`; only your clips = `own`; real + AI for gaps = `pexels,pixabay,wikimedia,ai33_image`. Blank means `default_sources`, then `Visuals`. With `ai33_image` in the list, a shot with no good real footage gets an AI33 picture instead of a weak clip. |
| `Footage Links` | you | Your own or licensed clips for this video, one link per line: Google Drive files or folders, or direct links to files you have the rights to. Muse cuts them into pieces and uses the ones that fit first. YouTube links are skipped (YouTube's terms forbid downloading): upload the file to Drive instead. |

### The input cases
| Script | Audio | What happens |
|---|---|---|
| any | any | **Video set:** your ready video is re-edited. Its sound is kept; AI33 speech-to-text times the words. A given Script is used as the text when it matches what the voice says (75% or more of its words); otherwise the voice's own words are used and Notes says so. Audio is ignored. |
| – | – | Muse researches the title and writes the script, then AI33 voices it. |
| ✓ | – | Muse cleans the script (no rewording), then AI33 voices it. |
| – | ✓ | AI33 speech-to-text makes script.txt, and your audio is used as is. |
| ✓ | ✓ | Both are used as given. |

### Status rules
- **Picked up by a run:** blank, `NEW`, `REDO`, `ERROR` with Attempts < 3, and `RUNNING` with `Updated At` older than 26 hours (a run that died).
- **Never touched:** `DONE`, `FAILED`, `SKIP`, and `RUNNING` updated within 26 hours.
- **Waiting for the PC relay:** `RUNNING` with `Step` = `upload: waiting for PC relay`. Never made again; every run only checks whether the PC has put the full video in its folder (SKILL.md "Relay check"), and after 24 hours (or when the PC has been off for 6 hours) it uploads a smaller copy instead.
- `REDO`: make the video again from scratch (job folder cleared, Attempts reset).
- `ERROR` → `FAILED` after the 3rd failed attempt, or straight away for an input problem. Fix the cause, then set `REDO`.

## Tab `Settings`: `Key | Value | Help`
Every key, its default and its meaning are in `sheet_schema.json`. The main ones:
- **Voice:** `voice_id` (required), `voice_speed`
- **Defaults per row:** `default_style`, `default_minutes`, `default_visuals`, `default_sources`, `default_music`, `default_sfx`, `default_captions`
- **Sound:** `music_folder`, `music_volume_db`, `sfx_source` (`ai33` or `builtin`), `sfx_volume_db` (default -6), `sfx_density` (`low` default, `medium`, `high`)
- **Editing:** `intro_card`, `chapter_cards`, `footage_ranking`, `candidates_per_shot`
- **Limits:** `max_videos_per_run`, `ai_images_max_per_video`
- **Big videos:** `pc_relay` (`off` default; `on` = videos over 1 GB are uploaded in pieces and joined back to full size by your always-on PC, see `pc_relay/README.md` on GitHub)
- **Script:** `language`, `channel_notes`
- **Upkeep:** `auto_update`, `update_channel` (`stable`: only versions proven by a real test video; `main`: the newest, untested work)
- **Managed by Muse, don't edit:** `run_lock`, `last_run`, `render_speed`, `skill_version`, `schema_version`

## Tab `Dashboard`: the status at a glance
The first tab. Muse rewrites it at the start of a run, at every step and at the end: run status, the video being made now with its step and time left, the queue in order, rows waiting for the next run, counts per status, what needs you (FAILED rows and what to fix), the last 5 problems and what was done about each, last run, next scheduled runs, AI33 credits and skill version.

## Tab `Styles`: `Name | Label | Description`
Refreshed from `styles/*.json` at Setup and after every update (one style now: `documentary`). It is the dropdown source for `Videos.Style`. Each video's look is its own recipe (`recipe.json`); rows that still name an old style (`history_documentary`, …) keep working.

## Tab `Log`: `Time | ID | Title | Step | Result | Message`
One line per finished step, error, update and run summary.
