# PC relay: full-size videos in Google Drive

Muse's Google Drive tool sends a file in one request, and Google often breaks that on big files (1.2–2.8 GB failed
again and again; 770–800 MB always went through). Without help, a video over about 1 GB is shrunk to 750 MB before it
is uploaded.

With the relay, nothing is shrunk:

1. Muse cuts the finished `video.mp4` into exact 500 MB pieces (no re-encode) and uploads them, then `relay.json`
   (the size and SHA-256 of every piece and of the whole video), into a `_relay` folder inside the video's Drive folder.
2. This PC runs `muse_relay.py` every 15 minutes. Through Google Drive for desktop it sees `relay.json`, joins the
   pieces back into the identical video, checks every byte (SHA-256), and saves `video.mp4` in the video's folder.
   Drive for desktop uploads it in resumable chunks, which works at any size.
3. Muse's next check sees the full-size `video.mp4` and marks the row DONE.

If the PC is off for 6 hours, or a video waits 24 hours, Muse stops waiting and uploads a smaller copy as before.

## Set it up (once)

1. **Google Drive for desktop**, signed in to the Google account that owns the Muse sheet. If it is signed in to a
   different account, use its menu → Settings → *Add another account*. In File Explorer you should see
   `My Drive\Muse Video Autopilot\Output` on one of its drive letters (usually G:).
2. **Python 3.8 or newer** on this PC (`python --version`).
3. Install the task (run in PowerShell, in this folder):

   ```powershell
   powershell -ExecutionPolicy Bypass -File install_task.ps1
   ```

4. In the sheet's `Settings` tab, set `pc_relay` to `on`.

The task runs only while you are signed in to Windows. Keep the PC on and Drive for desktop running (the script starts
Drive for desktop itself if it was closed).

## Check it

```powershell
python muse_relay.py --status
```

lists every relay it can see: `done`, `waiting for N piece(s)`, `ready`, `cancelled` or `failed: ...`. Every pass is
logged in `relay.log` next to the script. Each hour it also writes `_pc_relay_alive.json` in the Output folder, which
is how Muse knows the PC is on.

## Options: `config.json` next to the script (all optional)

```json
{
  "roots": ["G:\\My Drive\\Muse Video Autopilot\\Output"],
  "work_dir": "E:\\muse_relay",
  "delete_parts_after_join": false
}
```

- `roots`: the Output folder(s), if they aren't found by themselves.
- `work_dir`: where the video is joined before it goes into Drive (needs free space for one video; default: the
  temp folder).
- `delete_parts_after_join`: `true` moves the pieces to Drive's trash once the full video is saved and checked.
  Default `false`: the pieces stay in each video's `_relay` folder until you delete them (Muse never deletes in
  Drive).

## Remove it

```powershell
powershell -ExecutionPolicy Bypass -File install_task.ps1 -Remove
```
