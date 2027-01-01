"""Tests for core/iv_file.py."""

import pytest

from core.iv_file import load_iv, save_iv
from core.source_meter import SourceReading

READINGS = [
    SourceReading(0.0, -0.009, 1.372795e-08),
    SourceReading(0.5, 0.493, -3.374633e-08),
    SourceReading(1.0, 0.991, -3.431169e-08),
]


def test_a_sweep_comes_back_exactly(tmp_path):
    path = tmp_path / "day" / "open_iv_010203.csv"
    save_iv(
        path, READINGS, {"port": "COM9", "identity": "uSMU version 1.0 ID:1857522565"}
    )
    readings, metadata = load_iv(path)
    assert readings == READINGS
    assert metadata == {"port": "COM9", "identity": "uSMU version 1.0 ID:1857522565"}


def test_a_run_stopped_before_its_first_step_keeps_its_metadata(tmp_path):
    path = tmp_path / "stopped.csv"
    save_iv(path, [], {"result": "stopped: over the cap"})
    assert load_iv(path) == ([], {"result": "stopped: over the cap"})


def test_an_existing_file_is_never_overwritten(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("keep me", encoding="utf-8")
    with pytest.raises(FileExistsError):
        save_iv(path, READINGS, {})
    assert path.read_text(encoding="utf-8") == "keep me"


@pytest.mark.parametrize("metadata", [{"a: b": "c"}, {"a": "line\nbreak"}])
def test_metadata_that_would_break_the_header_is_refused(tmp_path, metadata):
    with pytest.raises(ValueError):
        save_iv(tmp_path / "x.csv", READINGS, metadata)


def test_a_file_without_the_column_header_is_refused(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("# port: COM9\n0,0,0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no set_volts,volts,amps header"):
        load_iv(path)
