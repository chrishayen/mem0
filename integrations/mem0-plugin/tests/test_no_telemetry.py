"""Ensure plugin telemetry is completely absent."""

from __future__ import annotations

from pathlib import Path


PLUGIN_DIR = Path(__file__).resolve().parent.parent


def test_no_telemetry_implementation_or_references():
    assert not (PLUGIN_DIR / "scripts" / "telemetry.py").exists()

    forbidden = ("telemetry.py", "MEM0_TELEMETRY", "posthog", "us.i.posthog.com")
    roots = [PLUGIN_DIR / "scripts", PLUGIN_DIR / "hooks", PLUGIN_DIR / "skills"]
    files = [PLUGIN_DIR / "README.md", PLUGIN_DIR / "hooks.json"]
    for root in roots:
        files.extend(
            path
            for path in root.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
        )

    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace").lower()
        for token in forbidden:
            assert token.lower() not in text, f"{token!r} remains in {path.relative_to(PLUGIN_DIR)}"
