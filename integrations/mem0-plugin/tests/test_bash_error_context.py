"""Regression tests for the PostToolUse Bash error-context hook."""

from __future__ import annotations


def _payload(command: str, response):
    return {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": response,
    }


def test_successful_source_display_is_not_an_error():
    from bash_error_context import analyze_hook_input

    source = """\
except OSError:
    pass
except OSError:
    digest = hashlib.sha256(data).hexdigest()
HASH_STORE = os.path.expanduser("~/.mem0/file_hashes.json")
"""
    failure = analyze_hook_input(
        _payload("sed -n '1,380p' scripts/auto_import.py", {"exit_code": 0, "output": source})
    )

    assert failure is None


def test_statusless_source_display_with_error_literals_is_not_an_error():
    from bash_error_context import analyze_hook_input

    source = "Traceback (most recent call last):\nError: example\nError: another example"

    assert analyze_hook_input(_payload("rg -n 'Error:' scripts", source)) is None


def test_explicit_success_wins_over_traceback_text():
    from bash_error_context import analyze_hook_input

    response = {
        "exit_code": 0,
        "output": "Traceback (most recent call last):\n  File \"demo.py\", line 1\nValueError: shown as text",
    }

    assert analyze_hook_input(_payload("python3 print_fixture.py", response)) is None


def test_python_traceback_is_detected_without_status():
    from bash_error_context import analyze_hook_input

    output = """\
Traceback (most recent call last):
  File "/tmp/demo.py", line 8, in <module>
    raise ValueError("boom")
ValueError: boom
"""
    failure = analyze_hook_input(_payload("python3 /tmp/demo.py", output))

    assert failure is not None
    assert failure.error_line == "ValueError: boom"
    assert failure.files == ("/tmp/demo.py",)


def test_nonzero_status_without_traceback_is_detected():
    from bash_error_context import analyze_hook_input

    failure = analyze_hook_input(
        _payload("make test", {"exit_code": 2, "output": "compilation stopped"})
    )

    assert failure is not None
    assert failure.exit_code == 2
    assert failure.error_line == "compilation stopped"


def test_rust_error_and_compiler_frame_are_detected():
    from bash_error_context import analyze_hook_input

    output = """\
error[E0425]: cannot find value `missing` in this scope
 --> src/main.rs:4:5
  |
4 |     missing();
  |     ^^^^^^^ not found in this scope
error: could not compile `demo` due to 1 previous error
"""
    failure = analyze_hook_input(_payload("cargo check", output))

    assert failure is not None
    assert failure.error_line.startswith("error[E0425]")
    assert failure.files == ("src/main.rs",)


def test_phantom_extensions_are_not_extracted():
    from bash_error_context import extract_trace_files

    output = "hashlib.sha256(data)\n~/.mem0/file_hashes.json\nscript.py helper.ts"

    assert extract_trace_files(output) == ()


def test_memory_lookup_only_runs_for_confirmed_failure():
    from bash_error_context import run_hook

    calls = []

    def fake_search(*args, **kwargs):
        calls.append((args, kwargs))
        return []

    ok = run_hook(
        _payload("cat scripts/auto_import.py", {"exit_code": 0, "output": "except OSError:\n" * 3}),
        search_fn=fake_search,
        user_id="chris",
        project_id="mem0",
    )
    assert ok is None
    assert calls == []

    failed = run_hook(
        _payload("make test", {"exit_code": 1, "output": "tests failed"}),
        search_fn=fake_search,
        user_id="chris",
        project_id="mem0",
    )
    assert failed is not None
    assert len(calls) == 2
    context = failed["hookSpecificOutput"]["additionalContext"]
    assert "No memory was stored by this hook" in context

