"""Cut a silent, captioned showcase from the recorded Offcut sessions."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("v4_raw", type=Path)
parser.add_argument("mixed_capture", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
ffmpeg = os.environ.get("OFFCUT_FFMPEG", "ffmpeg")
font = os.environ.get("OFFCUT_CAPTION_FONT", "/System/Library/Fonts/Helvetica.ttc")
mixed = json.loads((args.mixed_capture / "mixed-run.json").read_text())
first = args.v4_raw / "01-import-solve-confirm.webm"
second = args.v4_raw / "02-retained-40-pickups.webm"
inspection = args.v4_raw / "03-placement-inspection.webm"
reopen = args.v4_raw / "04-reopen-saved-result.webm"
shots = [
    (first, 0.25, 4.1, "OFFCUT  /  HOMEPAGE ILLUSTRATION", "Plan sheet-metal layouts. Put the leftovers back to work."),
    (first, 14, 3.8, "SYNTHETIC TWO-JOB EXAMPLE", "Import a DXF and inspect its outline and dimensions."),
    (first, 22.5, 3.2, "JOB 1", "Set quantities and allowed rotations."),
    (args.mixed_capture / "mixed-layout.webm", mixed["marks"]["angled"] - 1.4, 4.6,
     "SEPARATE SYNTHETIC FIXTURE  /  ANGLED DISPLAY",
     f"{mixed['metrics']['placed_count']} of {mixed['metrics']['requested_count']} instances placed across three profiles."),
    (first, 65.2, 2.8, "JOB 1  /  100 × 140 MM SHEET", "Shelf baseline · 1 of 2 placed · 45.71% utilization"),
    (first, 69.1, 3.4, "SAME PARTS AND SHEET  /  SOLVE WAIT SHORTENED", "Contour search · 2 of 2 placed · 71.43% utilization"),
    (inspection, 5.1, 3, "PLACEMENT INSPECTION", "Select an instance to see its placement details."),
    (first, 44.2, 2.4, "STOCK LIBRARY", "Browse available sheets by material and thickness."),
    (first, 94.2, 4.2, "STOCK COMPARISON", "Both sheets fit the parts. The smaller sheet ranks first of the two evaluated."),
    (first, 111, 3.1, "NOMINAL REMAINDER", "Job 1 leaves a nominal 4,000 mm² region."),
    (first, 116.5, 3.4, "SIMULATED PHYSICAL CONFIRMATION", "Record the retained piece as RETAINED-40."),
    (first, 123.2, 2.6, "STOCK LINEAGE", "The source sheet is consumed. RETAINED-40 is available."),
    (second, 1.3, 2.2, "JOB 2  /  RETAINED-40", "Select the same retained piece as stock."),
    (second, 4.4, 2.4, "JOB 2  /  IMPORT", "Import a new part for the retained piece."),
    (second, 10.9, 1.6, "JOB 2  /  STEPS SHORTENED", "Submit the saved job for a background solve."),
    (second, 13.5, 3.4, "JOB 2  /  SOLVE WAIT SHORTENED", "The validated layout places the new part on RETAINED-40."),
    (reopen, 5.5, 2.8, "SAVED RESULTS", "Reopen the recorded layout with its original inputs."),
    (second, 26, 2.4, "SVG EXPORT", "Inspect the exported layout. DXF, JSON and CSV are also available."),
    (second, 41, 4, "SYNTHETIC EXAMPLE  /  SIMULATED PHYSICAL CONFIRMATION", "Plan layouts. Compare stock. Track and reuse remnants."),
]


def render(*arguments):
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *map(str, arguments)], check=True)


def timestamp(seconds):
    milliseconds = round(seconds * 1000)
    return f"{milliseconds // 3600000:02}:{milliseconds // 60000 % 60:02}:{milliseconds // 1000 % 60:02},{milliseconds % 1000:03}"


with tempfile.TemporaryDirectory(prefix="offcut-cut-") as scratch:
    scratch = Path(scratch)
    cuts, captions, elapsed = [], [], 0
    for index, (source, start, duration, label, caption) in enumerate(shots, 1):
        cut = scratch / f"{index:02}.mp4"
        heading_path = scratch / "heading.txt"
        caption_path = scratch / "caption.txt"
        heading_path.write_text(label)
        caption_path.write_text(caption)
        crop = "crop=1440:810:410:260," if caption.startswith("Both sheets") else ""
        filters = ",".join((
            crop + "fps=25",
            "scale=1728:972:force_original_aspect_ratio=decrease",
            "pad=1920:1080:(ow-iw)/2:0:color=0x0b131b",
            "setsar=1",
            f"drawtext=fontfile={font}:textfile={heading_path}:expansion=none:fontcolor=0x67e8f9:fontsize=22:x=(w-tw)/2:y=982",
            f"drawtext=fontfile={font}:textfile={caption_path}:expansion=none:fontcolor=white:fontsize=34:x=(w-tw)/2:y=1018",
        ))
        render("-ss", start, "-i", source, "-t", duration, "-vf", filters,
               "-an", "-c:v", "libx264", "-preset", "fast", "-crf", 19, "-pix_fmt", "yuv420p", cut)
        cuts.append(f"file '{cut.name}'")
        captions.append(f"{index}\n{timestamp(elapsed)} --> {timestamp(elapsed + duration)}\n{label}\n{caption}\n")
        elapsed += duration
    manifest = scratch / "cuts.txt"
    manifest.write_text("\n".join(cuts))
    render("-f", "concat", "-safe", 0, "-i", manifest,
           "-c", "copy", "-movflags", "+faststart", args.output / "Offcut-showcase.mp4")
    (args.output / "Offcut-showcase.srt").write_text("\n".join(captions))
    render("-ss", 2, "-i", args.output / "Offcut-showcase.mp4", "-frames:v", 1,
           "-vf", "scale=960:540", args.output / "Offcut-showcase-thumbnail.webp")
