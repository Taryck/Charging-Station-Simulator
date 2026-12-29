"""Manifest, Python constant and JS panel must describe the same version."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "charging_station_simulator"


def test_version_synced():
    version = json.loads((ROOT / "manifest.json").read_text())["version"]
    assert f'VERSION = "{version}"' in (ROOT / "const.py").read_text()
    assert f'const VERSION = "{version}";' in (ROOT / "frontend/panel.js").read_text()
