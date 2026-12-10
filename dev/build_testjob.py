"""(Set VA_DEV=1 when running plan.py on these jobs: they share one plan, which the "too similar to a recent
video" check would otherwise refuse.)

A local test job for the editing pipeline: a short script, a plan that uses every v5 field, and a
stand-in voice taken from any video you have. No network, no AI33, no Muse.

  python dev/build_testjob.py --job dev_jobs/T1 --footage my_video.mp4 [--pacing medium]

Then: plan.py timeline, dev/build_media.py, render.py (see ROADMAP.md, "Testing on another computer").
The stand-in voice is the footage's own audio, so the words don't match the picture; judge the pacing,
text, frames and transitions, not the narration.
"""
import argparse
import json
import subprocess
from pathlib import Path

SCENES = [
    ("Most people who try this idea do it the hard way. They repeat the same sentence for hours, they check their phone every few minutes, and they wonder why nothing seems to move.",
     dict(pop_text="Doing it the hard way", emph="hard way", queries=["woman checking phone at night"],
          shot_queries=["woman checking phone at night", "hands typing message", "person waiting by window"])),
    ("There is a quieter way to work with it, and it asks for much less effort than you think.",
     dict(chapter="A Quieter Way", queries=["calm morning light room"])),
    ("The teaching is simple. You decide what you want, you imagine it as already done, and you let that feeling settle.",
     dict(layout="bullets", card={"points": ["Decide what you want", "Imagine it done", "Let the feeling settle"],
                                  "at": ["decide what you want", "imagine it as already done", "let that feeling settle"]},
          queries=["journal writing desk"])),
    ("Think about how you behave when something is truly settled. You do not ask about it again. You do not check on it. You simply carry on with your day.",
     dict(texts=[{"text": "You do not ask again", "at": "you do not ask about it again", "emph": "ask"},
                 {"text": "You simply carry on", "at": "you simply carry on", "emph": "carry on"}],
          queries=["person walking in city morning"],
          shot_queries=["person walking city", "coffee cup morning", "street crossing", "sunlight window"])),
    ("That is the state worth practising. Morning coffee, the walk to work, the evening meal, the last minute before sleep. Every ordinary moment becomes a chance to return to it.",
     dict(montage=True, pop_text="Every ordinary moment", emph="ordinary", queries=["morning coffee"],
          shot_queries=["morning coffee", "walk to work", "evening meal", "bedside lamp", "city street", "kitchen window"])),
    ("When doubt comes back, and it will, you do not fight it. You notice it, and you return to the feeling of the end.",
     dict(pop_text="Return to the feeling", emph="feeling", queries=["person breathing calm eyes closed"])),
    ("He learned this from a teacher in New York, who told him to stop asking and start living from the end.",
     dict(layout="frame", card={"kicker": "The teacher", "title": "Living from the end", "sub": "New York, the 1930s",
                                "caption": "New York, 1931"}, queries=["old new york street photo"])),
    ("Before, he was waiting for proof. After, he behaved as if it had already happened.",
     dict(layout="split", card={"left": "Waiting", "right": "Assumed"}, queries=["man waiting window", "man smiling walking"])),
    ("You do not need to see how. You only need to know that it is done.",
     dict(layout="kinetic", card={"text": "You only need to know that it is done.", "emph": "done"}, queries=["calm"])),
    ("Morning, evening, and every quiet moment between them can hold that feeling.",
     dict(layout="collage", queries=["morning coffee window", "evening city lights", "quiet reading chair"])),
    ("A single quiet session, done with real feeling, can do more than an hour of anxious repetition.",
     dict(layout="stat", card={"value": "1", "label": "quiet session, done with feeling"}, queries=["meditation room"])),
    ("So the practice is not about controlling another person or forcing an outcome. It is about changing your own state, and holding it with patience.",
     dict(texts=[{"text": "Not about control", "at": "not about controlling another person", "emph": "control"}],
          pop_text="Change your own state", emph="own state", at="changing your own state",
          queries=["man looking at sea calm"], shot_queries=["man looking at sea", "waves on beach", "sunrise over water"])),
    ("Try it tonight. Choose one simple scene, feel it as true, and then let it go. Then watch how your days begin to feel different.",
     dict(pop_text="Try it tonight", emph="tonight", queries=["person sleeping peacefully"],
          shot_queries=["person sleeping", "bedroom night lamp", "morning light curtains", "smiling woman morning"])),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--footage", required=True, help="any .mp4 with sound (its audio becomes the stand-in voice)")
    ap.add_argument("--pacing", default="medium", choices=["calm", "medium", "punchy"])
    ap.add_argument("--voice-from", type=float, default=30.0, help="where in the footage the stand-in voice starts (s)")
    a = ap.parse_args()
    job = Path(a.job)
    (job / "media").mkdir(parents=True, exist_ok=True)
    plan, script = {"pacing": a.pacing, "structure": "story", "scenes": []}, []
    for i, (text, extra) in enumerate(SCENES, 1):
        extra = dict(extra)
        sc = {"id": i, "text": text, "queries": extra.pop("queries"), **extra}
        if sc.get("pop_text"):
            sc.setdefault("text_type", "keyword")
        plan["scenes"].append(sc)
        script.append(text)
    (job / "script.txt").write_text("\n\n".join(script), encoding="utf-8")
    (job / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    words = sum(len(t.split()) for t in script)
    dur = round(words / 150 * 60 + 2, 2)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(a.voice_from), "-t", str(dur), "-i", a.footage, "-vn",
                    "-c:a", "libmp3lame", "-b:a", "192k", str(job / "voice.mp3")], check=True)
    for f in ("timeline.json", "recipe.json", "media.json"):
        (job / f).unlink(missing_ok=True)
    print(json.dumps({"job": str(job), "words": words, "voice_s": dur, "pacing": a.pacing}))


if __name__ == "__main__":
    main()
