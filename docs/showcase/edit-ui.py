"""Assemble the browser tour and its timestamped feature list with FFmpeg."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("capture", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
ffmpeg = os.environ.get("OFFCUT_FFMPEG", "ffmpeg")
font = os.environ.get("OFFCUT_CAPTION_FONT", "/System/Library/Fonts/Helvetica.ttc")
shots = json.loads((args.capture / "timeline.json").read_text())


def render(*command):
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *map(str, command)], check=True)


def timestamp(seconds):
    milliseconds = round(seconds * 1000)
    return f"{milliseconds // 60000:02}:{milliseconds // 1000 % 60:02},{milliseconds % 1000:03}"


with tempfile.TemporaryDirectory(prefix="offcut-ui-edit-") as directory:
    scratch = Path(directory)
    heading = scratch / "heading.txt"
    caption = scratch / "caption.txt"
    cuts, features, subtitles = [], ["# Offcut UI showcase", ""], []
    crops = {
        "04-comparison": "1152:690:448:90",
        "07-reports": "1548:412:48:250",
    }
    offset = 0
    for index, shot in enumerate(shots, 1):
        heading.write_text(shot["label"] + "  ·  SYNTHETIC DEMO DATA")
        caption.write_text(shot["caption"])
        cut = scratch / f"{index:02}.mp4"
        crop = "crop=" + crops[shot["name"]] + "," if shot["name"] in crops else ""
        filters = ",".join((
            crop + "fps=25",
            "tpad=stop_mode=clone:stop_duration=0.5",
            "scale=1760:960:force_original_aspect_ratio=decrease",
            "pad=1920:1080:(ow-iw)/2:(960-ih)/2:color=0x0b131b",
            "setsar=1",
            f"drawtext=fontfile={font}:textfile={heading}:expansion=none:fontcolor=0x67e8f9:fontsize=25:x=(w-tw)/2:y=974",
            f"drawtext=fontfile={font}:textfile={caption}:expansion=none:fontcolor=white:fontsize=37:x=(w-tw)/2:y=1014",
        ))
        trim = 0.8 if shot["name"] == "04-comparison" else 0
        duration = shot["seconds"] - trim
        render("-ss", shot["start"] + trim, "-i", args.capture / (shot["name"] + ".webm"),
               "-t", duration, "-vf", filters, "-an", "-c:v", "libx264",
               "-preset", "fast", "-crf", 18, "-pix_fmt", "yuv420p", cut)
        cuts.append(f"file '{cut.name}'")
        begin, end = timestamp(offset), timestamp(offset + duration)
        features.append(f"- {begin[:5]}–{end[:5]} · {shot['label']} · {shot['caption']}")
        subtitles.append(f"{index}\n00:{begin} --> 00:{end}\n{shot['label']}\n{shot['caption']}\n")
        offset += duration
    manifest = scratch / "cuts.txt"
    manifest.write_text("\n".join(cuts))
    movie = args.output / "Offcut-ui-showcase.mp4"
    render("-f", "concat", "-safe", 0, "-i", manifest, "-c", "copy", "-movflags", "+faststart", movie)
    render("-ss", 10, "-i", movie, "-frames:v", 1, "-vf", "scale=960:540",
           args.output / "Offcut-ui-showcase-thumbnail.webp")
    (args.output / "Features.md").write_text("\n".join(features) + "\n")
    (args.output / "Offcut-ui-showcase.srt").write_text("\n".join(subtitles))
