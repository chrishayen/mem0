"""Tests for one-session capture suppression during destructive resets."""

from __future__ import annotations


def test_suppression_matches_only_the_marked_session(tmp_path, monkeypatch):
    import capture_guard

    monkeypatch.setattr(capture_guard, "MARKER_PATH", tmp_path / "capture-suppression.json")

    capture_guard.suppress_session("session-a")

    assert capture_guard.is_capture_suppressed("session-a")
    assert not capture_guard.is_capture_suppressed("session-b")


def test_new_session_clears_old_suppression(tmp_path, monkeypatch):
    import capture_guard

    marker = tmp_path / "capture-suppression.json"
    monkeypatch.setattr(capture_guard, "MARKER_PATH", marker)
    capture_guard.suppress_session("session-a")

    assert capture_guard.begin_session("session-b") is False
    assert not marker.exists()


def test_resume_keeps_same_session_suppressed(tmp_path, monkeypatch):
    import capture_guard

    marker = tmp_path / "capture-suppression.json"
    monkeypatch.setattr(capture_guard, "MARKER_PATH", marker)
    capture_guard.suppress_session("session-a")

    assert capture_guard.begin_session("session-a") is True
    assert marker.exists()

