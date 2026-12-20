"""Tests for scripts/bench_nanovna.py.

The NanoVNA's replies come from our unit (tests/fixtures/nanovna_calibration_
slot2.txt and _slot0.txt, captured Dec 15). The sweep rows are SIMULATED,
built here: a thru at a chosen S21, because these tests check the script's
steps (refusals, grading, saving), not the analyzer's numbers.
"""

from pathlib import Path

import numpy as np
import pytest
from serial_fakes import FakeSerial, factory_for, replies_from_capture

from analytics.limits import attenuator_limits, load_limits
from core.nanovna import NanoVNA
from core.provenance import config_fingerprint
from core.sweep_file import load_sweep
from scripts.bench_nanovna import main

FIXTURES = Path(__file__).parent / "fixtures"
SLOT2 = replies_from_capture(FIXTURES / "nanovna_calibration_slot2.txt")
SLOT0 = replies_from_capture(FIXTURES / "nanovna_calibration_slot0.txt")
SLOT2_FINGERPRINT = "0ae4dddd085c"
SLOT0_FINGERPRINT = "7b0741b17163"
SCAN = b"scan 50000 900000000 101 0b111\r"
RESUME = b"resume\r"


def simulated_scan(s21_db_at=None):
    """The reply to SCAN for a SIMULATED thru: S11 at -40 dB, S21 at 0 dB,
    except {frequency_hz: S21 in dB} for the points in `s21_db_at`."""
    rows = []
    for hz in np.linspace(50e3, 900e6, 101):
        s21 = 10 ** ((s21_db_at or {}).get(hz, 0.0) / 20)
        rows.append(f"{hz:.0f} 0.010000000 0.000000000 {s21:.9f} 0.000000000 \r\n")
    return SCAN + b"\n" + "".join(rows).encode("ascii") + b"ch> "


def nanovna_replies(calibration, slot, scan_reply=None, **changes):
    """Replies like our NanoVNA's with `slot` recalled. `changes` replaces a
    command's whole reply: edelay_s21=b"..." for "edelay s21", and so on."""
    replies = {
        b"\r": b"\r\nch> ",
        f"recall {slot}\r".encode(): f"recall {slot}\r\nch> ".encode(),
        b"version\r": b"version\r\n1.2.50\r\nch> ",
        **calibration,
        SCAN: scan_reply or simulated_scan(),
        RESUME: b"resume\r\nch> ",
    }
    for name, reply in changes.items():
        replies[name.replace("_", " ").encode() + b"\r"] = reply
    return replies


def run(argv, replies, repo_root):
    """Run main() against a fake port; return the fake to inspect what was sent."""
    fake = FakeSerial(replies)
    main(
        argv,
        open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
        repo_root=repo_root,
    )
    return fake


def test_a_thru_on_slot_2_passes_and_is_saved_with_its_calibration(tmp_path, capsys):
    fake = run(["thru_check", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)

    out = capsys.readouterr().out
    assert f"Calibration fingerprint: {SLOT2_FINGERPRINT}" in out
    assert "PASS: worst error -0.000 dB" in out  # a perfect simulated thru
    assert fake.written[1] == b"recall 2\r"  # the slot comes first
    assert fake.written[-1] == RESUME
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    sweep, metadata = load_sweep(sweep_file)
    assert len(sweep.frequency_hz) == 101
    assert metadata["slot"] == "2"
    assert metadata["result"] == "PASS"
    assert metadata["cal_fingerprint"] == SLOT2_FINGERPRINT
    assert metadata["edelay_s11_ps"] == metadata["edelay_s21_ps"] == "0"
    assert metadata["s21offset_db"] == "0"
    cal_file = tmp_path / "data" / "calibrations" / f"nanovna_{SLOT2_FINGERPRINT}.csv"
    assert "# slot: 2" in cal_file.read_text(encoding="utf-8")


def test_a_calibration_is_saved_once(tmp_path, capsys):
    run(["first", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)
    assert "New calibration" in capsys.readouterr().out
    cal_file = tmp_path / "data" / "calibrations" / f"nanovna_{SLOT2_FINGERPRINT}.csv"
    first_text = cal_file.read_text(encoding="utf-8")

    run(["second", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)
    assert "New calibration" not in capsys.readouterr().out
    assert cal_file.read_text(encoding="utf-8") == first_text  # first_seen kept
    assert len(list(cal_file.parent.iterdir())) == 1


def test_the_factory_calibration_is_recorded_as_a_different_one(tmp_path, capsys):
    # Nov 19: the factory calibration read the thru +0.29 dB at 405 MHz, which
    # grades as 0.29 dB less loss than nominal: an error of -0.29 dB
    scan = simulated_scan({np.linspace(50e3, 900e6, 101)[45]: 0.29})
    run(["factory", "0", "thru"], nanovna_replies(SLOT0, 0, scan), tmp_path)

    out = capsys.readouterr().out
    assert f"Calibration fingerprint: {SLOT0_FINGERPRINT}" in out
    assert "FAIL: worst error -0.290 dB at 405.027 MHz" in out
    (sweep_file,) = tmp_path.glob("data/20*/factory_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert (metadata["slot"], metadata["result"]) == ("0", "FAIL")
    assert metadata["cal_status"] == "load isoln Es Er Et cal'ed"  # flags look fine
    assert metadata["cal_fingerprint"] == SLOT0_FINGERPRINT


def test_without_a_part_it_saves_the_sweep_ungraded(tmp_path):
    run(["open_ports", "2"], nanovna_replies(SLOT2, 2), tmp_path)
    (sweep_file,) = tmp_path.glob("data/20*/open_ports_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert "result" not in metadata and "part" not in metadata
    assert "limits_fingerprint" not in metadata
    assert "code_version" in metadata


def test_a_graded_sweep_records_the_code_and_the_limits(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.bench_nanovna.code_version", lambda root: "13c8930")
    run(["thru_check", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert metadata["code_version"] == "13c8930"
    config = load_limits()
    assert metadata["limits_fingerprint"] == config_fingerprint(config)
    # The numbers read back as the limits the sweep was graded against.
    limits = attenuator_limits(config, "thru")
    assert float(metadata["nominal_db"]) == limits.nominal_db
    assert float(metadata["tolerance_db"]) == limits.tolerance_db
    band_hz = tuple(float(edge) for edge in metadata["band_hz"].split(" to "))
    assert band_hz == limits.band_hz


def test_a_grading_error_still_saves_the_sweep(tmp_path, monkeypatch):
    def broken_grading(*args):
        raise ValueError("grading failed (simulated)")

    monkeypatch.setattr("scripts.bench_nanovna.grade_attenuation", broken_grading)
    fake = FakeSerial(nanovna_replies(SLOT2, 2))
    with pytest.raises(ValueError, match="simulated"):
        main(
            ["thru_check", "2", "thru"],
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
        )
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    sweep, metadata = load_sweep(sweep_file)
    assert len(sweep.frequency_hz) == 101
    assert metadata["part"] == "thru" and "result" not in metadata
    assert fake.written[-1] == RESUME  # and the analyzer was still resumed


ZERO = b"0.000000000"


@pytest.mark.parametrize(
    "changes, message",
    [
        (
            {"cal": b"cal\r\nload isoln Es Er cal'ed \r\nch> "},  # no Et
            "Missing calibration flags: Et",
        ),
        (
            {"edelay_s11": b"edelay s11\r\n12.500000000\r\nch> "},
            "Refusing to measure: the S11 electrical delay is 12.5 ps, not 0.",
        ),
        (
            {"edelay_s21": b"edelay s21\r\n-40.000000000\r\nch> "},
            "Refusing to measure: the S21 electrical delay is -40 ps, not 0.",
        ),
        (
            {"s21offset": b"s21offset\r\n0.300000000\r\nch> "},
            "Refusing to measure: the S21 offset is 0.3 dB, not 0.",
        ),
        (
            # A slot calibrated over 1 to 500 MHz (made-up grid)
            {
                "frequencies": b"frequencies\r\n"
                + b"".join(b"%d\r\n" % hz for hz in np.linspace(1e6, 500e6, 101))
                + b"ch> "
            },
            "Slot 2 was calibrated at other frequencies (1000000 to 500000000 Hz",
        ),
        (
            # A made-up complaint: what 1.2.50 prints for a bad recall is unverified
            {"recall_2": b"recall 2\r\nslot is empty\r\nch> "},
            "Could not recall calibration slot 2: slot is empty",
        ),
    ],
)
def test_refusals_stop_before_the_sweep_and_save_nothing(tmp_path, changes, message):
    fake = FakeSerial(nanovna_replies(SLOT2, 2, **changes))
    with pytest.raises(SystemExit) as stop:
        main(
            ["refused", "2", "thru"],
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
        )
    assert str(stop.value).startswith(message)
    assert SCAN not in fake.written  # never measured
    assert fake.written[-1] == RESUME  # but the analyzer is left running
    assert not (tmp_path / "data").exists()


def test_an_unknown_part_stops_before_the_port_opens(tmp_path):
    def must_not_open(port):
        raise AssertionError("the port was opened")

    with pytest.raises(ValueError, match="pad_7db"):
        main(["x", "2", "pad_7db"], open_vna=must_not_open, repo_root=tmp_path)


@pytest.mark.parametrize("bad_slot", ["5", "-1", "two"])
def test_a_bad_slot_stops_before_the_port_opens(tmp_path, bad_slot):
    def must_not_open(port):
        raise AssertionError("the port was opened")

    with pytest.raises(SystemExit) as stop:
        main(["x", bad_slot], open_vna=must_not_open, repo_root=tmp_path)
    assert stop.value.code == 2  # argparse's usage error
