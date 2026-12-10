# AI33 (OpenSpeaker) API: the parts this skill uses

Source: the AI33 API documentation the user pasted on 2026-11-28. TTS result fields were confirmed on the first live run. Speech-to-text and image result fields are still unconfirmed: `ai33.py` saves the raw task JSON in `state/` for checking.

- Base URL: `https://api.ai33.pro`
- Auth header: `xi-api-key: <KEY>`. v3 also accepts `Authorization: <KEY>` (raw key, no `Bearer`).
- The key lives only in Muse's Secure Vault (connector `custom.ai33`), never in the sheet, a file or chat.

## Health and credits (preflight)
- `GET /v1/health-check`: the API is up and the key works
- `GET /v1/credits`: remaining credits. Stop before starting a video if the balance is too low

## Voices
- `GET /v3/voices?provider=<elevenlabs|minimax|clone|edge|kokoro|vbee|fishaudio>&search=...&page_size=100`
  → `{ success, data[], pagination }`. The returned `voice_id` is already prefixed.
- The sheet's voice ID must start with one of `elevenlabs_`, `minimax_`, `clone_`, `edge_`, `kokoro_`, `vbee_`, `fishaudio_`.
  Preflight checks the prefix and that the voice exists in `/v3/voices` for that provider (confirmed live: search by the bare ID finds it).

## Text to speech (v3, async)
`POST /v3/text-to-speech` as multipart FormData:
| field | value |
|---|---|
| `text` | required, up to 1,000,000 chars |
| `voice_id` | required, prefixed |
| `speed` | 0.5-1.5, default 1 |
| `with_transcript` | `true`, so we get timings for scenes and captions |
| `file_name` | optional, e.g. `<row-id>_voice` |

→ `{ success, task_id }`

## Task polling
- `GET /v1/task/{task_id}` → `status`: `doing` | `done` | `error`, plus `progress`, `error_message`, `credit_cost`, `metadata`
- TTS result (confirmed live 2026-11-28): audio = `metadata.audio_url`, transcript = `metadata.srt_url` (also `metadata.json_url`). TTS tasks have no top-level `output_uri`
- The audio CDN can drop a transfer early without an error: `download()` checks `Content-Length` and resumes with a Range request
- `GET /v1/task/{id}/full`: the full text when `text_truncated` is true
- Image tasks (v3): `GET /v3/task/{id}` → `data.metadata.result_images[].imageUrl`

## Rate limits and retries
- HTTP 429: wait `Retry-After` seconds, then retry with exponential backoff and jitter
- HTTP 503 `server_busy`: temporary, so retry the same way
- Polling a task detail costs 1 token. Poll every 5-10 s, not faster

## Optional extras (credits)
- AI images: `POST /v3/image` `{prompt, resolution:"1K", aspect_ratio:"16:9", generations_count:1}`. 1K = 550 credits each. Quote first with `POST /v3/image/price`
- Music (Suno): `POST /v1s/task/music-generation` `{create_mode:"simple", gpt_description_prompt, make_instrumental:true}` → poll → `metadata.audio_url`
- Sound effect: `POST /v1/task/sound-effect`. Auto duration = 300 credits
