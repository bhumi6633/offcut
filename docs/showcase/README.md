# Reproduce the short showcase

The short edit pairs the real two-job walkthrough with a separate synthetic mixed-profile layout. It uses browser recordings with burned-in captions and has no audio. The original three-minute cut and recordings remain independent.

## Record the mixed-profile fixture

Start an isolated Offcut instance with its own empty database and worker using the [container runbook](../container-demo.md). From the repository root, install the existing browser test dependencies with `npm ci --prefix tests/web` and use a local Google Chrome installation.

```sh
OFFCUT_URL=http://127.0.0.1:8016 \
OFFCUT_SHOWCASE_OUTPUT=/absolute/path/to/mixed-capture \
node docs/showcase/capture.cjs
```

The script imports the owned fixtures under [fixtures/dxf](../../fixtures/dxf), saves the job, submits a background solve, and verifies that the saved layout passed native validation before filming the display modes. The request uses 300 × 170 mm stock, S235 at 2 mm thickness, 3 mm spacing and edge margin, and 0°/90° rotations.

| DXF | Quantity |
| --- | ---: |
| `rectangle.dxf` | 3 |
| `interlocking_a.dxf` | 2 |
| `concave.dxf` | 4 |

In the recorded run, the recommended shelf layout placed 7 of 9 instances across all three profiles at 62.75% utilization. Candidate selection can change with solver limits. The saved run, measured metrics, and clip marks are written to `mixed-run.json`. The script also writes a WebM and two stills.

## Edit and verify

Use the original four V4 recordings. For a fresh capture, follow the [browser walkthrough](../demo-walkthrough.md) and update the in-points in `edit.py` to match the new recordings.

```sh
OFFCUT_CAPTION_FONT=/absolute/path/to/Helvetica.ttc \
python3 docs/showcase/edit.py /path/to/V4/raw /path/to/mixed-capture /path/to/output
ffmpeg -v error -xerror -i /path/to/output/Offcut-showcase.mp4 -f null -
```

FFmpeg must have `libx264`, `drawtext`, and WebP output support. The editor emits a 1920 × 1080 MP4, a 960 × 540 thumbnail, and the caption track as SRT. Review both scenario transitions, the simulated confirmation label, and the second-job submission before publishing.
