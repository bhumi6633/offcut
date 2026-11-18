"""Local entry point for the static frontend and its same-origin API."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from .main import app

web_root = Path(__file__).resolve().parents[2] / "web"
app.mount("/", StaticFiles(directory=web_root, html=True), name="offcut-web")
