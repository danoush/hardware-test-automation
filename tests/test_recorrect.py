"""Tests for analytics/recorrect.py: the algebra on SIMULATED error terms, then
the real Dec 28 sweeps and calibration records."""

from pathlib import Path

import numpy as np
import pytest

from analytics.recorrect import corrected_s21, recorrected_s21, uncorrected_s21
from core.calibration import NanoVNACalibrationRecord, load_nanovna_calibration
from core.sweep_file import load_sweep

DATA = Path(__file__).resolve().parents[1] / "data"
FREQUENCY_HZ = np.array([50e3, 300e6, 600e6, 900e6])


def simulated_record(tracking, isolation, frequency_hz=FREQUENCY_HZ):
    """A SIMULATED calibration record: only the two terms S21 uses matter."""
    ones = np.ones(len(frequency_hz), dtype=complex)
    return NanoVNACalibrationRecord(
        frequency_hz=np.asarray(frequency_hz, dtype=float),
        terms={
            "directivity": 0 * ones,
            "source_match": 0 * ones,
            "reflection_tracking": ones,
            "transmission_tracking": np.asarray(tracking, dtype=complex),
            "isolation": np.asarray(isolation, dtype=complex),
        },
        metadata={"cal_fingerprint": "simulated"},
    )


A = simulated_record(
    tracking=[1.25 + 0.1j, 1.4 - 0.2j, 1.6 + 0.3j, 1.65 - 0.05j],
    isolation=[1e-5, -2e-4 + 1e-4j, 3e-4j, -1e-3],
)
READING = np.array([0.999 + 0.001j, 0.98 - 0.05j, 0.9 + 0.2j, 0.7 - 0.4j])


def test_undoing_and_redoing_a_correction_gives_the_reading_back():
    raw = uncorrected_s21(READING, A)
    assert corrected_s21(raw, A) == pytest.approx(READING, rel=1e-13)
    assert recorrected_s21(READING, A, A) == pytest.approx(READING, rel=1e-13)


def test_the_raw_reading_is_the_firmware_formula_run_backwards():
    raw = uncorrected_s21(READING, A)
    tracking = A.terms["transmission_tracking"]
    isolation = A.terms["isolation"]
    assert (raw - isolation) * tracking == pytest.approx(READING, rel=1e-13)


@pytest.mark.parametrize("scale", [2.0, 0.5 + 0.5j])
def test_another_tracking_term_scales_the_reading(scale):
    other = simulated_record(
        A.terms["transmission_tracking"] * scale, A.terms["isolation"]
    )
    assert recorrected_s21(READING, A, other) == pytest.approx(
        READING * scale, rel=1e-13
    )


@pytest.mark.parametrize("shift", [1e-3, -2e-3 + 5e-4j])
def test_another_isolation_term_shifts_the_reading_by_it_times_tracking(shift):
    other = simulated_record(
        A.terms["transmission_tracking"], A.terms["isolation"] + shift
    )
    expected = READING - shift * A.terms["transmission_tracking"]
    assert recorrected_s21(READING, A, other) == pytest.approx(expected, rel=1e-13)


def test_calibrations_made_at_other_points_are_refused():
    other = simulated_record(
        A.terms["transmission_tracking"],
        A.terms["isolation"],
        frequency_hz=[50e3, 300e6, 600e6, 899e6],
    )
    with pytest.raises(ValueError, match="made at different frequencies"):
        recorrected_s21(READING, A, other)


def test_a_reading_of_another_length_is_refused():
    with pytest.raises(ValueError, match="has 4 points, the reading 3"):
        uncorrected_s21(READING[:3], A)
    with pytest.raises(ValueError, match="has 4 points, the reading 5"):
        corrected_s21(np.ones(5), A)


SLOT1 = DATA / "calibrations" / "nanovna_3e90090552e7.csv"
SLOT4 = DATA / "calibrations" / "nanovna_bb6f9564d9b1.csv"


def band_mean_db(sweep_s21, frequency_hz, low_hz, high_hz):
    in_band = (frequency_hz >= low_hz) & (frequency_hz <= high_hz)
    return float(np.mean(20 * np.log10(np.abs(sweep_s21[in_band]))))


def test_a_real_sweep_comes_back_through_its_own_record():
    sweep, metadata = load_sweep(DATA / "2026-12-28" / "restart_05_115250.csv")
    assert metadata["cal_fingerprint"] == "bb6f9564d9b1"
    slot4 = load_nanovna_calibration(SLOT4)
    assert recorrected_s21(sweep.s21, slot4, slot4) == pytest.approx(
        sweep.s21, rel=1e-12
    )


def test_slot_4s_warm_offset_is_in_its_terms():
    # Warm on Dec 28, slot 4 reads +0.07 dB from 700 to 900 MHz; the same sweep
    # corrected with slot 1's terms (calibrated warm that afternoon) reads 0.
    sweep, _ = load_sweep(DATA / "2026-12-28" / "restart_05_115250.csv")
    f = sweep.frequency_hz
    as_saved = band_mean_db(sweep.s21, f, 700e6, 900e6)
    with_slot1 = recorrected_s21(
        sweep.s21, load_nanovna_calibration(SLOT4), load_nanovna_calibration(SLOT1)
    )
    assert as_saved == pytest.approx(0.0693, abs=5e-4)
    for low_hz, high_hz in [(100e3, 299e6), (300e6, 676e6), (700e6, 900e6)]:
        assert abs(band_mean_db(with_slot1, f, low_hz, high_hz)) < 0.002
