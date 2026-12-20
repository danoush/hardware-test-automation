"""Tests for scripts/plot_nov19.py, on the real Nov 19 sweeps in data/2026-11-19."""

import shutil

import numpy as np
import pytest

from scripts.plot_nov19 import DATA_DIR, SETUPS, attenuation_errors, main

BARE_PATTERN = SETUPS["bare"][0]
PADDED_PATTERN = SETUPS["padded"][0]


@pytest.mark.parametrize("pad_db", [1, 2, 3, 6, 10, 20])
def test_each_bare_pad_reads_light_where_the_notes_say(pad_db):
    # data/2026-11-19/NOTES.md and the README: every pad fails +/-0.1 dB from
    # 50 kHz to 676 MHz, worst 0.21 to 0.41 dB light, between 520 and 590 MHz.
    frequency_hz, error_db = attenuation_errors(DATA_DIR, BARE_PATTERN)[pad_db]
    graded = (frequency_hz >= 50e3) & (frequency_hz <= 676e6)
    worst = np.argmax(np.abs(error_db[graded]))
    assert -0.41 <= error_db[graded][worst] <= -0.20
    assert 520e6 <= frequency_hz[graded][worst] <= 590e6


def test_the_padded_runs_have_every_pad_but_the_10_db():
    # The 10 dB pad was the one on port 2, so it has no padded run.
    assert sorted(attenuation_errors(DATA_DIR, PADDED_PATTERN)) == [1, 2, 3, 6, 20]


def test_two_files_for_one_pad_are_refused(tmp_path):
    (original,) = DATA_DIR.glob("pad_3db_run1_*.csv")
    shutil.copy(original, tmp_path / "pad_3db_run1_000001.csv")
    shutil.copy(original, tmp_path / "pad_3db_run1_000002.csv")
    with pytest.raises(ValueError, match="2 files match pad_3db_run1"):
        attenuation_errors(tmp_path, BARE_PATTERN)


def test_the_script_saves_a_png(tmp_path, capsys):
    pytest.importorskip("matplotlib")
    out_path = tmp_path / "plots" / "nov19.png"  # the folder doesn't exist yet
    main(["--out", str(out_path)])
    assert out_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert f"Saved the plot to {out_path}" in capsys.readouterr().out
