# Roadmap: the next updates (after v5.0)

Written 2026-11-29 after the frame-by-frame review of V0006 and the v5.0 test renders. v5.0 fixed pacing
(shot lengths, cuts on phrases, montage scenes) and plain text (11 layered effects, type pairs, smart placement).
Everything below is what still looks the same from video to video, ordered by how much a viewer would notice it.

**How to work on any item:** change the code on `main`, test locally with `dev/` (see the end of this file),
then on Muse with "test the newest version", review the video frame by frame, and only then move it to `stable`.
To promote, add a commit on top of stable whose files are exactly main's (stable keeps its history, no force-push):

```
git fetch origin
NEW=$(git commit-tree "origin/main^{tree}" -p origin/stable -p origin/main -m "stable = <version>")
git push origin $NEW:refs/heads/stable
```

Muse downloads the exact commit the branch points to, so this is all an update needs. Muse has about 1.5 CPUs: measure the render time of every new effect
and drop or simplify anything that costs more than about 10% of a video's render.

---

## 1. Picture frames and boxes (the most visible repeat)

**Now:** every `frame` layout is the same: picture 1180x664, an 8 px white border, a dark drop shadow, the same
picture blurred behind it, alternating left and right (`render.py` `layout_graph`, `layout == "frame"`). The
`lighttable` treatment is always a white-bordered print on a dark desk. The `split` layout is always a hard vertical
split with an accent line.

**Build:** a `frame_styles` pool in `styles/documentary.json`; each video's recipe draws 3-4 of them and frame
shots rotate through those (like the text effects do).

| Frame style | Look |
|---|---|
| clean | the current thin white border |
| polaroid | thick bottom margin, a handwritten caption in the video's accent font, slight tilt |
| card | no border, rounded corners, a long soft shadow, the card floats slightly |
| outline | a thin accent-colour outline offset 14 px behind the picture |
| torn paper | ragged paper edge (a generated mask), paper texture behind |
| film strip | the picture inside a 35 mm strip with sprocket holes, the strip drifts sideways |
| taped | two pieces of tape on the corners, tilt -3 to 3 degrees, pinned on a paper or cork texture |
| stack | the picture on top of 2 other pictures of the scene, each rotated differently |
| circle / arch | a shaped mask for a portrait or an object, with a thin ring |

Also vary per frame shot:
- **what is behind the frame:** blurred picture (now), the video's dark colour with grain, a paper texture,
  a gradient in the palette, or a second related picture darkened
- **how it enters:** drops in and settles with a small rotation, slides in from the side, scales up, flips in
- **size and place:** 55-80% of the width; left, right or centre; tilted or straight
- **a slow parallax:** the frame and its background drift at different speeds

**Where:** `render.py` `layout_graph` (frame branch) and `bake_still` (lighttable). Draw borders, tape, sprocket
holes and masks once as PNGs with Pillow (like `gfx.py` does), then overlay them with ffmpeg. Never build
them frame by frame.

**Same idea for `split`:** vertical (now), diagonal, top/bottom, three panels (triptych), a before/after wipe that
slides across, a small picture-in-picture inset in a corner.

**Measure:** within one video, never the same frame style twice in a row. Across 10 test recipes, every frame
style shows up.

## 2. Cards: chapters, stats, lists, lower thirds, the title

**Now:** one design per card type (`gfx.py` `k_card`, `k_stat`, `k_list_item`, `k_bullets`, `k_lower_third`,
`k_quote`). Fonts and colours change with the recipe, but the layout is always the same.

**Build:** 3-4 designs per card type, drawn per video by the recipe:
- **chapter:** small kicker + title + line (now); a big outlined number with the title beside it; a full-colour
  wipe in the palette with the title on it; the title typed over the frozen last frame of the previous shot
- **stat:** the number counts up (now); a ring that fills to a percentage; a bar that grows; the number stamped
  over a darkened picture with a short label
- **list item:** big outlined number (now); a number in a circle; a "tab" sticking out from the side of the frame
- **lower third:** bar with the name sliding out (now); name and role under a thin line; a boxed tag; handwritten
- **title card:** centred title (now); title over a slow zoom on the first picture; title words placed one by one;
  a split title with the picture on one side
- **quote:** card with a quote mark (now); big serif quote on paper texture; the quote highlighted word by word as
  it is said

## 3. Transitions

**Now:** 8 kinds (cut, fade, flash, whip, zoom punch, glitch, light leak, film burn), always drawn the same way.

**Build:**
- shape wipes: circle (iris), diagonal, bars, a blind, a brush-stroke reveal (masks generated once with Pillow)
- push and slide: the next shot pushes the last one out sideways or upward
- match zoom: zoom into the last shot and out of the next
- dip to the palette's colour, blur dissolve, a quick white-frame flash cut
- 3-4 light-leak and film-burn variants, not one each
- on-beat cuts inside montage scenes (the music's beat times from a simple onset detection)

## 4. More kinds of visuals, not only stock video

**Now:** about 95% of the screen is stock video (V0006).

**Build:** a mix target per video (the timeline report shows it):

| Kind | Share |
|---|---|
| stock video | 50-60% |
| text-led scenes: a full-screen quote or key sentence on paper, texture or the palette, kinetic | 15-20% |
| collage and layout scenes: photo stacks, polaroids, triptychs, picture-in-picture, torn paper | 10-15% |
| documents and archive material, maps, charts, timelines | ~10% |

New scene layouts for plan.json: `kinetic` (a key sentence set big, word by word, no footage), `collage`
(2-4 pictures arranged on a texture), `document` (a slow move across a real archive page, one line highlighted).

## 5. Footage variety rules (from V0006)

- Muse tags each pick with a **subject kind** in picks.json (`phone`, `sunset`, `window`, `couple`, `hands`,
  `city`, `nature`, `object`, `portrait`…). fetch refuses a third shot in a row of the same kind and more than
  about 12% of the video for any one kind (V0006: about 10 phone shots, four sunsets in a row at the end).
- **Shot grammar:** a wide shot, then medium, then close-up. Not three of the same framing in a row.
- **Named people:** a person's name card only over that real person's licensed photo, or over a picture with
  no face (the rule added in v4.3.5); make the variety sheet flag it.

## 6. Overlays and texture

- grain (now) plus dust and scratches, paper, light halation glow on highlights; a second grade for flashbacks
  or the past
- short letterbox moments for dramatic lines
- a light vignette pulse on emotional peaks

## 7. Sound

- 2-3 music tracks per video, changing at chapters with a crossfade (now: one track)
- a riser before each chapter card and a soft hit on stat cards
- more SFX variety (each sound in 3 variants), never the same sound twice in 10 s
- check: the music sits 18-22 dB under the voice, measured, not set

## 8. Structure variety and a uniqueness check

- about 8 video structures (story, countdown, myth vs fact, question and answer, case study, then and now,
  letter, investigation), each with its own hook, chapter style and ending; Muse picks one in plan.json
- a ledger in the work folder: each finished video's fingerprint (structure, layouts in order, text effects,
  frame styles, transitions, recipe, stock clip ids). A new recipe or plan too close to any of the last 30 is
  drawn again, and stock clips are not reused across the channel for 60 days.

## 9. Automatic quality report (after every render)

Fails the video (one fix round, then upload) when:
- a plain shot is over the pacing cap, or any minute has fewer than 8 cuts
- text is on screen under 30% or over 60% of the time
- the same text effect, frame style or subject kind three times in a row
- repeated frames (stutter), black frames, loudness not -14 LUFS ±1
- a name card over a stranger's face (from the review)

Writes a score and the reasons to the Dashboard.

---

## Testing on another computer (`dev/`)

You need Python 3 with Pillow and ffmpeg. Any of your own finished videos (an .mp4 of at least 10 minutes)
works as stand-in footage: the tools cut it into clips, so nothing is downloaded.

```
python dev/build_testjob.py --job dev_jobs/T1 --footage path/to/any_video.mp4 --pacing medium
VA_DEV=1 python muse_video_autopilot/scripts/plan.py timeline --job dev_jobs/T1 --style documentary
python dev/build_media.py --job dev_jobs/T1 --footage path/to/any_video.mp4
python muse_video_autopilot/scripts/render.py --job dev_jobs/T1 --style documentary --title "Test" --music none --sfx on --captions keywords
python dev/fxsheet.py --background path/to/any_video.mp4 --pair hand --font grotesk --palette amber
```

- `build_testjob.py`: a short test script and a plan that uses every v5 field (pacing, montage, texts, emph,
  bullets, stat, chapter), plus the stand-in voice
- `build_media.py`: one clip per shot cut from the stand-in video (every 5th shot a still, for the photo moves)
- `fxsheet.py`: one contact sheet of every text effect with a given type pair, font and palette
- To try another look, delete `recipe.json` in the job (a new one is drawn from the folder name) or write one by
  hand, then render again.
- Run `python muse_video_autopilot/scripts/selftest.py` before every commit.
