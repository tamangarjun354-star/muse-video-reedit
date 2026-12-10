# Troubleshooting

| Error (from a script's JSON or the sheet) | Cause | Fix |
|---|---|---|
| `no key for custom.ai33` / `Muse credential helper failed` | Key not in the Secure Vault, or the connector has a different name | Setup step 2. The connector must be named exactly `custom.ai33` |
| `HTTP 401/403 from api.ai33.pro` | Wrong or revoked AI33 key | Replace the key in the Secure Vault |
| `voice id ... must start with` | Voice ID without its provider prefix | Use the ID exactly as `/v3/voices` returns it, e.g. `elevenlabs_xxx` |
| `AI33 task ... failed: ...insufficient...` | Out of AI33 credits | Top up AI33. The row retries next run |
| `HTTP 429` (retried automatically) | Rate limit | Nothing to do. If it repeats, lower `max_videos_per_run` |
| `script_check: N words, needs A-B` | Script length is off target | The skill rewrites it. For a user's own script, the length isn't checked |
| `plan_check: scene texts cover only X%` | plan.json skipped or reworded script lines | Rebuild the scenes from script.txt word for word |
| `fetch: N shots found nothing` | Queries too abstract, or no stock keys | Rewrite those queries to name visible things, or add Pexels/Pixabay keys |
| `fetch_needs_muse` | Row asks for Muse-made visuals | Make the files listed in needs_muse.json, then run fetch again |
| `render_shot: ffmpeg failed` | A broken media file | Delete that shot's media file and run fetch again |
| `render: shot frames != voice frames` | Timeline out of date after the audio changed | Run `plan.py timeline` again |
| `render_qc: black picture` | A dark or blank source | Replace that shot (pipeline.md review) |
| `render_qc: length ... vs voice` | voice.mp3 was cut short in download (seen live), or an interrupted mux | Check `probe(voice.mp3)` against the AI33 task. Download it again (`download()` now verifies and resumes), then delete `out/` and `render/video_noaudio.mp4` and render again (segments are kept) |
| `could not download https://cdn.ai33.pro/... completely` | AI33's CDN cuts large files (voice, music) part-way: seen on every long run | `download()` now uses curl with resume (`-C -`) when curl is installed. Run the step again: the stored AI33 task id is reused, so nothing is paid twice |
| Video much shorter than `Minutes` | The voice reads faster than 150 words a minute | `check-script --voice` sizes the script to the pace learned in `$WORK/voice_pace.json`; it improves after each video with that voice |
| Computer restarted mid-render | Muse's VM was replaced | Run render again with the same flags: finished segments are kept and checked. Anything kept in `/tmp` is gone, so keep helpers in the job folder |
| Many `null` picks (wrong clips after fetch) | Queries too abstract for stock footage | Round 2 with `--requery` (pipeline.md). The review shows every shot; `AUTO` shots were not ranked |
| `plan_check: N stretches over 20 s with no text, card or layout` | Too long with nothing on screen | Give a scene in each listed stretch a `pop_text`, `texts` (extra key phrases with `at`) or a layout (stat, list, frame…) |
| `plan_check: layout X needs card.Y` | A layout without its card fields | Fill the card as in pipeline.md's layout table |
| `plan_check: a card.at phrase is not in the scene's text` | A bullet's `at` phrase isn't word-for-word in the scene | Copy the exact words from the scene's text |
| fetch `repeated_clips` not empty | A clip ended up on two shots (only possible through a neighbour fill) | Give those shots new picks or `shot_queries`, delete their media files, fetch again |
| `fetch_own: no clips in .../own` | Footage Links weren't downloaded, or were all YouTube links | Put the files in Drive and the Drive links in Footage Links |
| `CERTIFICATE_VERIFY_FAILED` | Outdated CA certificates on the machine | `pip install -U certifi` |
| `ffmpeg lacks filters` | Minimal ffmpeg build | Install a full ffmpeg build |
| Run skipped: previous run still working | A run is still going, or one crashed less than 20 h ago | Wait. A stale lock expires after 20 h. To force it, clear `Settings.run_lock` |
| Upload size mismatch | Interrupted upload | Retried automatically, up to 3 times |
| `picks.json names candidates that don't exist` | A pick refers to a `cid` not in candidates.json | Fix picks.json from candidates.json (or re-run `--mode candidates` and rank again) |
| `update: new version ... rejected and rolled back` | The newest GitHub version failed its selftest here | Nothing breaks: the run keeps the previous version. Report the error so it gets fixed in the repo |
| `HTTP 4xx downloading ...` | A dead or forbidden link (not retried) | The fetcher moves on to the next candidate by itself |
| `sfx-library` failed sounds | AI33 sound effect not made | The built-in sound of the same name is used; try again on the next run |
| Text overlapping other text in review | A pop_text too long for its slot | Shorten pop_text in plan.json (or change text_type), then render again (only the affected shots re-render) |

## Fields to verify on the first live run
`ai33.py` saves AI33's raw task results in `<job>/state/ai33_*_task.json`. TTS fields are confirmed (`metadata.audio_url`, `metadata.srt_url`). Speech-to-text and AI image results are not confirmed yet: on their first real use, check the saved JSON, and if a field name differs, fix `ai33.py` once and note it in references/ai33-api.md.
