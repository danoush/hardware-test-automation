"""Tests for core/scan_file.py."""

import numpy as np
import pytest

from core.scan_file import load_scan, save_scan
from core.spectrum_analyzer import SpectrumScan


def example_scan():
    return SpectrumScan(
        frequency_hz=np.array([199e6, 200e6, 201e6]),
        level_dbm=np.array([-96.875, -11.90625, -97.03125]),
    )


def test_round_trip_keeps_values_and_metadata(tmp_path):
    path = (
        tmp_path / "2026-12-13" / "h1_att10db.csv"
    )  # the date folder doesn't exist yet
    metadata = {"harmonic": "1", "time": "2026-12-13T10:15:03-08:00"}
    save_scan(path, example_scan(), metadata)

    scan, loaded_metadata = load_scan(path)
    assert np.array_equal(scan.frequency_hz, example_scan().frequency_hz)
    assert np.array_equal(scan.level_dbm, example_scan().level_dbm)
    assert loaded_metadata == metadata


def test_save_never_overwrites(tmp_path):
    path = tmp_path / "h1_att10db.csv"
    save_scan(path, example_scan(), {"run": "first"})
    with pytest.raises(FileExistsError):
        save_scan(path, example_scan(), {"run": "second"})
    _, metadata = load_scan(path)
    assert metadata == {"run": "first"}


def test_load_refuses_the_wrong_number_of_columns(tmp_path):
    path = tmp_path / "three_columns.csv"
    path.write_text("# frequency_hz,level_dbm,extra\n1,2,3\n4,5,6\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected 2 columns, found 3"):
        load_scan(path)
