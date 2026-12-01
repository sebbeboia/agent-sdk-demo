"""Tests for ollama_agent's file tools, tool dispatch and error handling."""
import pathlib
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ollama_agent as oa  # noqa: E402


def test_write_file_is_atomic_and_keeps_mode(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("old", encoding="utf-8")
    oa.write_file(str(f), "new")
    assert f.read_text(encoding="utf-8") == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["x.txt"]


def test_failed_replace_keeps_original(tmp_path, monkeypatch):
    f = tmp_path / "keep.txt"
    f.write_text("precious", encoding="utf-8")

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(oa.os, "replace", boom)
    with pytest.raises(OSError):
        oa._atomic_write(str(f), "lost")
    assert f.read_text(encoding="utf-8") == "precious"
    assert [p.name for p in tmp_path.iterdir()] == ["keep.txt"]


def test_edit_file_replaces_once(tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("alpha beta", encoding="utf-8")
    out = oa.edit_file(str(f), "beta", "gamma")
    assert not out.startswith("FEIL")
    assert f.read_text(encoding="utf-8") == "alpha gamma"


def test_run_tool_reports_bad_arguments_instead_of_crashing():
    call = {"function": {"name": "read_file", "arguments": {"wrong_arg": 1}}}
    assert oa._run_tool(call).startswith("FEIL: ugyldige argumenter")


def test_run_tool_reports_unknown_tool():
    call = {"function": {"name": "no_such_tool", "arguments": {}}}
    assert "ukjent verktøy" in oa._run_tool(call)


def test_run_tool_handles_malformed_call():
    assert oa._run_tool({"nope": 1}).startswith("FEIL: ugyldig verktøykall")


def test_run_tool_rejects_non_object_arguments():
    call = {"function": {"name": "read_file", "arguments": "[1, 2]"}}
    assert oa._run_tool(call).startswith("FEIL: argumenter")


def test_agent_returns_friendly_error_when_ollama_down(monkeypatch):
    def down(messages):
        raise urllib.error.URLError("connection refused")
    monkeypatch.setattr(oa, "_chat", down)
    assert "får ikke kontakt med Ollama" in oa.agent("hei")


def test_agent_survives_timeout(monkeypatch):
    def slow(messages):
        raise TimeoutError("read timed out")
    monkeypatch.setattr(oa, "_chat", slow)
    assert oa.agent("hei").startswith("FEIL: Ollama-kallet feilet")
