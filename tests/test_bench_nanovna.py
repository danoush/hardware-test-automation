"""Tests for scripts/bench_nanovna.py.

The NanoVNA's replies come from our unit (tests/fixtures/nanovna_calibration_
slot2.txt and _slot0.txt, captured Dec 15; nanovna_shell.txt for "info",
captured Dec 14; "vbat"'s "4159 mV", read Dec 29). The sweep rows are
SIMULATED, built here: a thru at a chosen S21, because these tests check the
script's steps (refusals, grading, saving), not the analyzer's numbers.

Most tests run main() without --port on one fake NanoVNA, so the port search
is stubbed out to answer COM3 (the fixture below). The tests under "the port"
put the real search back.
"""

import functools
from pathlib import Path

import numpy as np
import pytest
from serial_fakes import (
    FakeSerial,
    TimeoutRecordingSerial,
    factory_for,
    replies_from_capture,
)
from test_owon_xdm1041 import IDN, FakeResource

from analytics.limits import attenuator_limits, load_limits
from core import serial_shell
from core.multimeter import steady_resistance_ohm
from core.nanovna import NanoVNA
from core.owon_xdm1041 import OwonXDM1041
from core.provenance import config_fingerprint
from core.sweep_file import load_sweep
from scripts.bench_nanovna import REPO_ROOT, main

FIXTURES = Path(__file__).parent / "fixtures"
SLOT2 = replies_from_capture(FIXTURES / "nanovna_calibration_slot2.txt")
SLOT0 = replies_from_capture(FIXTURES / "nanovna_calibration_slot0.txt")
INFO = b"info\r"
INFO_REPLY = replies_from_capture(FIXTURES / "nanovna_shell.txt")[INFO]
SLOT2_FINGERPRINT = "0ae4dddd085c"
SLOT0_FINGERPRINT = "7b0741b17163"
SCAN = b"scan 50000 900000000 101 0b111\r"
RESUME = b"resume\r"
# Our tinySA's real replies to an empty command and "info" (Dec 11 capture,
# tests/test_serial_shell.py and tests/test_tinysa.py).
TINYSA_WAKE_REPLY = b"\r\n(null)?\r\nch> "
TINYSA_INFO_REPLY = (
    b"info\r\ntinySA ULTRA+ ZS406\r\n2019-2024 Copyright @Erik Kaashoek\r\nch> "
)
TINYSA = {b"\r": TINYSA_WAKE_REPLY, INFO: TINYSA_INFO_REPLY}  # nothing else known


@pytest.fixture(autouse=True)
def skip_the_port_search(monkeypatch):
    """Answer COM3 for the port search without opening anything, so a test's
    one fake NanoVNA sees only the run itself."""
    monkeypatch.setattr(
        "scripts.bench_nanovna.find_port", lambda open_vna, ports, name: "COM3"
    )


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
        INFO: INFO_REPLY,
        f"recall {slot}\r".encode(): f"recall {slot}\r\nch> ".encode(),
        b"version\r": b"version\r\n1.2.50\r\nch> ",
        b"vbat\r": b"vbat\r\n4159 mV\r\nch> ",
        **calibration,
        SCAN: scan_reply or simulated_scan(),
        RESUME: b"resume\r\nch> ",
    }
    for name, reply in changes.items():
        replies[name.replace("_", " ").encode() + b"\r"] = reply
    return replies


def run(argv, replies, repo_root, **options):
    """Run main() against a fake port; return the fake to inspect what was sent.
    `options` go to main() too, e.g. open_meter."""
    fake = FakeSerial(replies)
    main(
        argv,
        open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
        repo_root=repo_root,
        **options,
    )
    return fake


def test_a_thru_on_slot_2_passes_and_is_saved_with_its_calibration(tmp_path, capsys):
    fake = run(["thru_check", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)

    out = capsys.readouterr().out
    assert f"Calibration fingerprint: {SLOT2_FINGERPRINT}" in out
    assert "PASS: worst error -0.000 dB" in out  # a perfect simulated thru
    assert fake.written[:3] == [b"\r", INFO, b"recall 2\r"]  # identity, then slot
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
    asked_about = []

    def fake_code_version(root):
        asked_about.append(root)
        return "13c8930"

    monkeypatch.setattr("scripts.bench_nanovna.code_version", fake_code_version)
    run(["thru_check", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)
    # The version describes the code that ran, so git is asked about the
    # script's own repository, not the folder the data went to.
    assert asked_about == [REPO_ROOT]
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

    monkeypatch.setattr("scripts.bench_nanovna.grade_part", broken_grading)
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


def test_a_calibration_saved_without_done_is_refused_with_the_fix(tmp_path):
    # Dec 25, slot 4: the standards were measured but DONE was never pressed.
    fake = FakeSerial(
        nanovna_replies(SLOT2, 2, cal=b"cal\r\nload open short thru isoln \r\nch> ")
    )
    with pytest.raises(SystemExit) as stop:
        main(
            ["thru_check", "2", "thru"],
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
        )
    assert str(stop.value) == (
        "Missing calibration flags: Er, Es, Et, cal'ed; raw calibration status: "
        "'load open short thru isoln'. The error terms were never worked out, so the "
        "calibration wasn't finished: after the last standard, press DONE "
        "(CAL > CALIBRATE), then save the slot. APPLY alone would switch correction "
        "on with the raw readings in their place."
    )
    assert SCAN not in fake.written  # never measured
    assert not list(tmp_path.glob("data/20*/*.csv"))  # nothing saved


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


def simulated_lowpass(stopband_db):
    """The reply to SCAN for a SIMULATED low-pass filter: 0.5 dB of loss
    below 300 MHz and `stopband_db` of loss from 300 MHz up."""
    return simulated_scan(
        {
            hz: -stopband_db if hz >= 300e6 else -0.5
            for hz in np.linspace(50e3, 900e6, 101)
        }
    )


@pytest.mark.parametrize(
    "stopband_db, outcome",
    [(40.0, "PASS"), (20.5, "PASS"), (19.5, "FAIL")],  # vlf120 needs >= 20 dB
)
def test_a_filter_is_graded_against_its_own_limits(
    tmp_path, capsys, stopband_db, outcome
):
    replies = nanovna_replies(SLOT2, 2, scan_reply=simulated_lowpass(stopband_db))
    run(["vlf120_check", "2", "vlf120"], replies, tmp_path)

    (sweep_file,) = tmp_path.glob("data/20*/vlf120_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert metadata["part"] == "vlf120"
    assert metadata["result"] == outcome
    # The filter's own limits are recorded, as written in limits.toml...
    assert metadata["passband_hz"] == "50000 to 120000000"
    assert metadata["max_passband_loss_db"] == "1"
    assert metadata["stopband_hz"] == "300000000 to 900000000"
    assert metadata["min_stopband_rejection_db"] == "20"
    assert "nominal_db" not in metadata  # ...and no attenuator's fields
    assert metadata["limits_fingerprint"] == config_fingerprint(load_limits())
    out = capsys.readouterr().out
    assert "Limits for vlf120:" in out
    assert (
        f"{outcome}: worst passband loss 0.500 dB at 0.050 MHz, "
        f"worst stopband rejection {stopband_db:.3f} dB at 306.033 MHz"
    ) in out


def test_a_thru_graded_as_a_filter_fails_on_its_stopband(tmp_path, capsys):
    # A thru has no loss anywhere, so it can't pass as a low-pass filter:
    # catches grading with the wrong kind of limits.
    run(["thru_as_vlf120", "2", "vlf120"], nanovna_replies(SLOT2, 2), tmp_path)
    (sweep_file,) = tmp_path.glob("data/20*/thru_as_vlf120_*.csv")
    assert load_sweep(sweep_file)[1]["result"] == "FAIL"
    assert "FAIL: worst passband loss" in capsys.readouterr().out


def test_an_unknown_part_lists_the_filters_too(tmp_path):
    def must_not_open(port):
        raise AssertionError("the port was opened")

    with pytest.raises(ValueError) as error:
        main(["x", "2", "lpf_50"], open_vna=must_not_open, repo_root=tmp_path)
    assert str(error.value).endswith("\nthru\nvlf120")


@pytest.mark.parametrize(
    "bandwidth_reply, bandwidth_hz, wait_s",
    [
        (b"bandwidth\r\nbandwidth 3 (1000Hz)\r\nch> ", "1000", 11.01),  # our usual
        # The menu's 30 Hz (captured Dec 28); the wait follows the hertz.
        (b"bandwidth\r\nbandwidth 131 (30Hz)\r\nch> ", "30", 24.073),
    ],
)
def test_the_sweep_waits_by_the_if_bandwidth_and_records_how_long_it_took(
    tmp_path, bandwidth_reply, bandwidth_hz, wait_s
):
    fake = TimeoutRecordingSerial(
        nanovna_replies(SLOT2, 2, bandwidth=bandwidth_reply), timeout=10.0
    )
    main(
        ["thru_check", "2", "thru"],
        open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
        repo_root=tmp_path,
    )
    (scan_wait,) = [timeout for command, timeout in fake.reads if command == SCAN]
    assert scan_wait == pytest.approx(wait_s, abs=0.001)
    assert {timeout for command, timeout in fake.reads if command != SCAN} == {10.0}
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert float(metadata["sweep_seconds"]) >= 0
    assert metadata["if_bandwidth_hz"] == bandwidth_hz


def test_ifbw_sets_the_bandwidth_before_the_sweep_and_the_header_records_it(tmp_path):
    replies = nanovna_replies(
        SLOT2,
        2,
        # The menu's 30 Hz, as our 1.2.50 showed it (Dec 28); afterwards
        # "bandwidth" answers the same, as on the analyzer.
        bandwidth_131=b"bandwidth 131\r\nbandwidth 131 (30Hz)\r\nch> ",
        bandwidth=b"bandwidth\r\nbandwidth 131 (30Hz)\r\nch> ",
    )
    fake = TimeoutRecordingSerial(replies, timeout=10.0)
    main(
        ["thru_check", "2", "thru", "--ifbw", "30"],
        open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
        repo_root=tmp_path,
    )
    sent = fake.written
    assert sent.index(b"recall 2\r") < sent.index(b"bandwidth 131\r") < sent.index(SCAN)
    (scan_wait,) = [timeout for command, timeout in fake.reads if command == SCAN]
    assert scan_wait == pytest.approx(24.073, abs=0.001)
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert (metadata["if_bandwidth_hz"], metadata["if_bandwidth_index"]) == (
        "30",
        "131",
    )


def test_an_ifbw_off_the_menu_is_refused_before_the_port_opens(tmp_path, capsys):
    def open_vna(port):
        raise AssertionError("the port shouldn't open")

    with pytest.raises(SystemExit) as stop:
        main(
            ["thru_check", "2", "thru", "--ifbw", "300"],
            open_vna=open_vna,
            repo_root=tmp_path,
        )
    assert stop.value.code == 2  # argparse's "bad arguments"
    assert capsys.readouterr().err.endswith(
        "argument --ifbw: invalid choice: 300 "
        "(choose from 4000, 2000, 1000, 333, 100, 30)\n"
    )
    assert not list(tmp_path.rglob("*.csv"))


def test_an_ifbw_reply_that_disagrees_stops_before_the_sweep(tmp_path):
    replies = nanovna_replies(
        SLOT2, 2, bandwidth_131=b"bandwidth 131\r\nbandwidth 131 (29Hz)\r\nch> "
    )
    with pytest.raises(RuntimeError, match="expected 'bandwidth 131"):
        run(["thru_check", "2", "thru", "--ifbw", "30"], replies, tmp_path)
    assert not list(tmp_path.rglob("*.csv"))


def test_the_duration_and_where_it_saved_come_last(tmp_path, capsys):
    run(["thru_check", "2", "thru"], nanovna_replies(SLOT2, 2), tmp_path)
    lines = capsys.readouterr().out.rstrip().splitlines()
    # A first run on a fresh folder also saves the calibration's error terms.
    assert [line.split(" ")[0] for line in lines[-5:]] == [
        "",
        "Measurement",
        "Saved",
        "New",
        "Closing",
    ]
    assert lines[-4].startswith("Measurement took ")
    assert lines[-1] == "Closing COM3"
    assert lines[-6].startswith("PASS: ")


def test_the_battery_voltage_is_read_before_the_sweep_and_recorded(tmp_path, capsys):
    # 4161 mV, one of the Dec 29 reads, not the helper's usual 4159.
    replies = nanovna_replies(SLOT2, 2, vbat=b"vbat\r\n4161 mV\r\nch> ")
    fake = run(["thru_check", "2", "thru"], replies, tmp_path)
    assert fake.written.index(b"vbat\r") < fake.written.index(SCAN)
    assert "Battery: 4161 mV" in capsys.readouterr().out
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    assert load_sweep(sweep_file)[1]["battery_mv"] == "4161"


def test_a_battery_reply_it_cant_read_stops_before_the_sweep(tmp_path):
    # "-1 mV" is what the firmware prints when it has no reading.
    fake = FakeSerial(nanovna_replies(SLOT2, 2, vbat=b"vbat\r\n-1 mV\r\nch> "))
    with pytest.raises(ValueError, match="couldn't measure the battery"):
        main(
            ["thru_check", "2", "thru"],
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
        )
    assert SCAN not in fake.written  # never measured
    assert fake.written[-1] == RESUME  # but the analyzer is left running
    assert not list(tmp_path.rglob("*.csv"))


# ---------- the PT100 probe on the OWON ----------
# The meter is the real driver on a fake port (tests/test_owon_xdm1041.py):
# "*IDN?" is our meter's captured reply, FUNC? answers as captured ('"RES"'
# plus "\r"), and the resistances are SIMULATED in the meter's own format.


@pytest.fixture
def probe_waits(monkeypatch):
    """The real steady_resistance_ohm without its half-second waits; returns
    the waits it asked for."""
    waits = []
    monkeypatch.setattr(
        "scripts.bench_nanovna.steady_resistance_ohm",
        functools.partial(steady_resistance_ohm, sleep=waits.append),
    )
    return waits


def probe_meter(readings, function='"RES"\r'):
    """Return (open_meter, the meter's fake port, the names opened) for a meter
    that answers `readings`, each after a FUNC? that answers `function`."""
    fake = FakeResource(
        {
            "*IDN?": [IDN, IDN],
            "FUNC?": [function] * len(readings),
            "MEAS?": [f"{reading:.6E}\r" for reading in readings],
        }
    )
    opened = []

    def open_meter(name):
        opened.append(name)
        return OwonXDM1041(name, open_resource=lambda n, **settings: fake)

    return open_meter, fake, opened


def run_probe_refused(argv, replies, tmp_path, open_meter):
    """Run main() with a probe, expecting it to stop; return (message, fake)."""
    fake = FakeSerial(replies)
    with pytest.raises(SystemExit) as stop:
        main(
            argv,
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
            open_meter=open_meter,
        )
    return str(stop.value), fake


def test_the_probe_is_read_before_the_sweep_and_recorded(tmp_path, capsys, probe_waits):
    open_meter, meter, opened = probe_meter([109.52, 109.53, 109.51])
    fake = run(
        ["warm", "2", "thru", "--probe", "COM4"],
        nanovna_replies(SLOT2, 2),
        tmp_path,
        open_meter=open_meter,
    )
    assert opened == ["ASRL4::INSTR"]  # what PyVISA calls our meter's COM4
    assert meter.sent == ["*IDN?", "*IDN?"] + ["FUNC?", "MEAS?"] * 3
    assert probe_waits == [0.5, 0.5]
    assert meter.closed
    assert SCAN in fake.written
    out = capsys.readouterr().out
    assert "Probe: 109.520 ohms, 24.45 °C with the leads' resistance included" in out
    assert out.index("Probe: ") < out.index("PASS: ")
    (sweep_file,) = tmp_path.glob("data/20*/warm_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert metadata["probe_ohm"] == "109.520"
    assert metadata["probe_readings_ohm"] == "109.52 109.53 109.51"
    assert metadata["probe_resource"] == "ASRL4::INSTR"
    assert metadata["probe_meter"] == "OWON,XDM1041,26362371,V4.5.0,3"


@pytest.mark.parametrize(
    "given, opened_as",
    [
        ("COM4", "ASRL4::INSTR"),
        ("com12", "ASRL12::INSTR"),
        ("ASRL7::INSTR", "ASRL7::INSTR"),
    ],
)
def test_the_probe_port_can_be_given_either_way(
    tmp_path, probe_waits, given, opened_as
):
    open_meter, _, opened = probe_meter([107.79, 107.80, 107.80])
    run(
        ["warm", "2", "thru", "--probe", given],
        nanovna_replies(SLOT2, 2),
        tmp_path,
        open_meter=open_meter,
    )
    assert opened == [opened_as]
    (sweep_file,) = tmp_path.glob("data/20*/warm_*.csv")
    assert load_sweep(sweep_file)[1]["probe_ohm"] == "107.797"


def test_probe_readings_that_disagree_stop_the_run_before_the_sweep(
    tmp_path, probe_waits
):
    # A clip that slipped: the third reading jumps.
    open_meter, meter, _ = probe_meter([109.51, 109.52, 110.30])
    message, fake = run_probe_refused(
        ["warm", "2", "thru", "--probe", "COM4"],
        nanovna_replies(SLOT2, 2),
        tmp_path,
        open_meter,
    )
    assert message == (
        "Not measuring, because of the probe: The resistance readings disagree: "
        "109.510, 109.520, 110.300 ohms (spread 0.790, allowed 0.05). Check the "
        "connections and try again."
    )
    assert SCAN not in fake.written
    assert fake.written[-1] == RESUME
    assert meter.closed
    assert not list(tmp_path.rglob("*.csv"))


def test_a_meter_on_another_function_stops_the_run_before_the_sweep(
    tmp_path, probe_waits
):
    open_meter, meter, _ = probe_meter([109.52] * 3, function='"VOLT"\r')
    message, fake = run_probe_refused(
        ["warm", "2", "thru", "--probe", "COM4"],
        nanovna_replies(SLOT2, 2),
        tmp_path,
        open_meter,
    )
    assert message.startswith(
        "Not measuring, because of the probe: The meter is set to 'VOLT'"
    )
    assert "MEAS?" not in meter.sent
    assert SCAN not in fake.written
    assert meter.closed


def test_a_reading_that_isnt_a_pt100_stops_the_run_before_the_sweep(
    tmp_path, probe_waits
):
    # The meter clipped to the LOAD standard instead of the probe.
    open_meter, _, _ = probe_meter([50.01, 50.01, 50.02])
    message, fake = run_probe_refused(
        ["warm", "2", "thru", "--probe", "COM4"],
        nanovna_replies(SLOT2, 2),
        tmp_path,
        open_meter,
    )
    assert message == (
        "Not measuring, because of the probe: 50.013 ohms isn't a PT100 reading "
        "from 0 to 850 °C (100 to 390.48 ohms)"
    )
    assert SCAN not in fake.written


def test_a_meter_that_doesnt_answer_stops_the_run_before_the_analyzer_opens(tmp_path):
    silent = FakeResource({})  # no reply to *IDN?

    def open_meter(name):
        return OwonXDM1041(name, open_resource=lambda n, **settings: silent)

    def never(port):
        raise AssertionError("the NanoVNA was opened")

    with pytest.raises(ConnectionError, match="No meter answered on ASRL4::INSTR"):
        main(
            ["warm", "2", "thru", "--probe", "COM4"],
            open_vna=never,
            repo_root=tmp_path,
            open_meter=open_meter,
        )
    assert silent.closed


def test_a_probe_port_that_isnt_one_is_refused_before_anything_opens(tmp_path, capsys):
    def never(port):
        raise AssertionError("a port was opened")

    with pytest.raises(SystemExit):
        main(
            ["warm", "2", "thru", "--probe", "4"],
            open_vna=never,
            repo_root=tmp_path,
            open_meter=never,
        )
    assert (
        "'4' isn't a port: give it as COM4 or ASRL4::INSTR" in capsys.readouterr().err
    )


def test_without_a_probe_no_meter_is_opened_or_recorded(tmp_path):
    def never(name):
        raise AssertionError("the meter was opened")

    run(
        ["thru_check", "2", "thru"],
        nanovna_replies(SLOT2, 2),
        tmp_path,
        open_meter=never,
    )
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    assert not [key for key in load_sweep(sweep_file)[1] if key.startswith("probe")]


# ---------- the slot must hold the calibration config/calibrations.toml expects ----------


def run_refused(argv, replies, tmp_path):
    """Run main(), expecting it to stop; return (the message, the fake)."""
    fake = FakeSerial(replies)
    with pytest.raises(SystemExit) as stop:
        main(
            argv,
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
        )
    return str(stop.value), fake


@pytest.mark.parametrize(
    "argv",
    [["pad_check", "2", "pad_3db"], ["lpf_check", "2", "vlf120"], ["open_ports", "2"]],
)
def test_any_part_on_a_slot_holding_another_calibration_is_refused(tmp_path, argv):
    # Slot 2 recalled, but it holds the factory calibration's terms (captured
    # from slot 0): same six flags, different fingerprint.
    message, fake = run_refused(argv, nanovna_replies(SLOT0, 2), tmp_path)
    assert message.startswith(
        f"Refusing to measure: slot 2 holds calibration {SLOT0_FINGERPRINT}, but "
        f"config/calibrations.toml expects {SLOT2_FINGERPRINT} (SOLT at the cable"
    )
    assert message.endswith("python scripts/bench_nanovna.py thru_check 2 thru")
    assert SCAN not in fake.written  # never measured
    assert fake.written[-1] == RESUME
    assert not (tmp_path / "data").exists()


def test_a_slot_with_no_entry_refuses_parts(tmp_path):
    # Slot 3 isn't in config/calibrations.toml (its padded-port-2 calibration
    # was never captured).
    message, fake = run_refused(
        ["pad_check", "3", "pad_3db"], nanovna_replies(SLOT2, 3), tmp_path
    )
    assert "slot 3 has no entry in config/calibrations.toml" in message
    assert SCAN not in fake.written


def test_the_thru_vets_a_new_calibration_and_says_what_to_record(tmp_path, capsys):
    run(["thru_check", "3", "thru"], nanovna_replies(SLOT2, 3), tmp_path)

    out = capsys.readouterr().out
    assert "Slot 3's calibration is new: measuring the thru to vet it" in out
    assert "PASS: worst error" in out
    assert (
        "The thru passed on slot 3's new calibration. To measure other parts on "
        "it, put this in config/calibrations.toml:\n\n[nanovna.slots.3]\n"
        f'fingerprint = "{SLOT2_FINGERPRINT}"\n'
    ) in out
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert (metadata["cal_check"], metadata["result"]) == ("new", "PASS")


def test_a_changed_calibration_that_passes_replaces_the_slots_entry(tmp_path, capsys):
    run(["thru_check", "2", "thru"], nanovna_replies(SLOT0, 2), tmp_path)
    out = capsys.readouterr().out
    assert "Slot 2's calibration is changed: measuring the thru to vet it" in out
    assert "config/calibrations.toml, in place of slot 2's entry:" in out
    assert f'fingerprint = "{SLOT0_FINGERPRINT}"' in out


def test_a_calibration_that_fails_the_thru_isnt_offered_for_recording(tmp_path, capsys):
    # The factory calibration's Nov 19 error, on a slot expected to hold ours.
    scan = simulated_scan({np.linspace(50e3, 900e6, 101)[45]: 0.29})
    run(["thru_check", "2", "thru"], nanovna_replies(SLOT0, 2, scan), tmp_path)
    out = capsys.readouterr().out
    assert "FAIL: worst error -0.290 dB" in out
    assert (
        "The thru failed on slot 2's changed calibration. Check that the thru "
        "alone is connected, with no standard or pad left in the path, and run "
        "the check again; if it still fails, recalibrate the slot, then check it "
        "again."
    ) in out
    assert "[nanovna.slots" not in out
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert (metadata["cal_check"], metadata["result"]) == ("changed", "FAIL")


def test_the_expected_calibration_is_named_and_recorded(tmp_path, capsys):
    run(["pad_check", "2", "pad_3db"], nanovna_replies(SLOT2, 2), tmp_path)
    out = capsys.readouterr().out
    assert "Slot 2 holds its expected calibration: SOLT at the cable ends" in out
    assert "To measure other parts" not in out
    (sweep_file,) = tmp_path.glob("data/20*/pad_check_*.csv")
    assert load_sweep(sweep_file)[1]["cal_check"] == "expected"


@pytest.mark.parametrize(
    "argv",
    [["pad_check", "0", "pad_3db"], ["lpf_check", "0", "vlf120"], ["open_ports", "0"]],
)
def test_nothing_but_the_thru_runs_on_the_unverified_factory_calibration(
    tmp_path, argv
):
    # config/calibrations.toml lists slot 0's factory calibration with
    # verified = false: it fails the thru (Dec 16: +0.26 dB at 396 MHz).
    message, fake = run_refused(argv, nanovna_replies(SLOT0, 0), tmp_path)
    assert message == (
        f"Refusing to measure: slot 0 holds its listed calibration "
        f"{SLOT0_FINGERPRINT} (factory calibration, loads at power-on), but "
        "config/calibrations.toml marks it verified = false, so only the thru "
        "may be measured on it"
    )
    assert SCAN not in fake.written  # never measured
    assert fake.written[-1] == RESUME
    assert not (tmp_path / "data").exists()


def test_the_thru_on_the_unverified_calibration_is_recorded_as_unverified(
    tmp_path, capsys
):
    scan = simulated_scan({np.linspace(50e3, 900e6, 101)[45]: 0.29})
    run(["factory", "0", "thru"], nanovna_replies(SLOT0, 0, scan), tmp_path)
    out = capsys.readouterr().out
    assert "Slot 0's calibration is unverified: measuring the thru to vet it" in out
    assert (
        "The thru failed on slot 0's unverified calibration. Check that the thru "
        "alone is connected"
    ) in out
    (sweep_file,) = tmp_path.glob("data/20*/factory_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert (metadata["cal_check"], metadata["result"]) == ("unverified", "FAIL")


def test_an_unverified_calibration_that_passes_can_be_marked_verified(tmp_path, capsys):
    # Made up: slot 0's terms with a perfect simulated thru.
    run(["factory", "0", "thru"], nanovna_replies(SLOT0, 0), tmp_path)
    out = capsys.readouterr().out
    assert (
        "The thru passed on slot 0's unverified calibration. To measure other "
        "parts on it, put this in config/calibrations.toml, in place of slot "
        f'0\'s entry:\n\n[nanovna.slots.0]\nfingerprint = "{SLOT0_FINGERPRINT}"\n'
    ) in out
    assert "verified = false" not in out.split("[nanovna.slots.0]")[1]


def test_a_bad_calibration_config_stops_before_the_port_opens(tmp_path, monkeypatch):
    def bad_config():
        raise ValueError("Slot 2's fingerprint must be 12 lowercase hex digits")

    def must_not_open(port):
        raise AssertionError("the port was opened")

    monkeypatch.setattr("scripts.bench_nanovna.load_calibration_config", bad_config)
    with pytest.raises(ValueError, match="fingerprint"):
        main(["x", "2", "thru"], open_vna=must_not_open, repo_root=tmp_path)


# ---------- the port ----------


def test_without_a_port_it_finds_the_nanovna_and_records_its_port(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setattr("scripts.bench_nanovna.find_port", serial_shell.find_port)
    # The tinySA went in first and got COM3, so the NanoVNA is on COM6, as on
    # Dec 22. Every opening gets a fresh fake, so each one's commands show.
    replies = {"COM3": TINYSA, "COM6": nanovna_replies(SLOT2, 2)}
    opened = []  # (port, its fake), one per opening, in order

    def open_vna(port):
        fake = FakeSerial(replies[port])
        opened.append((port, fake))
        return NanoVNA(port, serial_factory=factory_for(fake))

    main(
        ["thru_check", "2", "thru"],
        open_vna=open_vna,
        repo_root=tmp_path,
        list_ports=lambda: ["COM3", "COM6"],
    )
    assert "Found the NanoVNA-H on COM6" in capsys.readouterr().out
    assert [port for port, _ in opened] == ["COM3", "COM6", "COM6"]
    (_, tinysa_fake), (_, probe), (_, run_fake) = opened
    assert tinysa_fake.written == [b"\r", INFO]  # the tinySA saw nothing else
    assert probe.written == [b"\r", INFO] and not probe.is_open
    assert run_fake.written[:3] == [b"\r", INFO, b"recall 2\r"]
    assert run_fake.written[-1] == RESUME
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    metadata = load_sweep(sweep_file)[1]
    assert (metadata["port"], metadata["result"]) == ("COM6", "PASS")


def test_the_runs_port_is_reported_closed_once(tmp_path, capsys, monkeypatch):
    # The search opens and closes the port first; only the run's close is said.
    monkeypatch.setattr("scripts.bench_nanovna.find_port", serial_shell.find_port)

    def open_vna(port):
        fake = FakeSerial(nanovna_replies(SLOT2, 2))
        return NanoVNA(port, serial_factory=factory_for(fake))

    main(
        ["thru_check", "2", "thru"],
        open_vna=open_vna,
        repo_root=tmp_path,
        list_ports=lambda: ["COM3"],
    )
    out = capsys.readouterr().out
    assert out.count("Closing COM3") == 1
    assert out.rstrip().endswith("Closing COM3")
    assert "closing it now" not in out


def test_a_port_on_the_command_line_skips_the_search(tmp_path):
    opened = []

    def open_vna(port):
        opened.append(port)
        return NanoVNA(
            port, serial_factory=factory_for(FakeSerial(nanovna_replies(SLOT2, 2)))
        )

    def must_not_search():
        raise AssertionError("the ports were searched")

    main(
        ["thru_check", "2", "thru", "--port", "COM6"],
        open_vna=open_vna,
        repo_root=tmp_path,
        list_ports=must_not_search,
    )
    assert opened == ["COM6"]
    (sweep_file,) = tmp_path.glob("data/20*/thru_check_*.csv")
    assert load_sweep(sweep_file)[1]["port"] == "COM6"


def test_with_no_nanovna_found_nothing_is_measured(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.bench_nanovna.find_port", serial_shell.find_port)
    fake = FakeSerial(TINYSA)
    with pytest.raises(ConnectionError) as stop:
        main(
            ["thru_check", "2", "thru"],
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
            list_ports=lambda: ["COM3"],
        )
    assert str(stop.value) == (
        "No NanoVNA-H on any of these ports:\n"
        "  COM3: COM3 isn't a NanoVNA-H: 'info' starts with 'tinySA ULTRA+ ZS406'\n"
        "If it's plugged in, another program may have its port open."
    )
    assert fake.written == [b"\r", INFO]
    assert not (tmp_path / "data").exists()


def test_a_tinysa_on_the_port_gets_nothing_but_info(tmp_path):
    # Our tinySA's real "info". Before Dec 22 the script's first command was
    # "recall 2", which would have reached the tinySA.
    replies = nanovna_replies(SLOT2, 2)
    replies[INFO] = TINYSA_INFO_REPLY
    fake = FakeSerial(replies)
    with pytest.raises(ConnectionError, match="COM3 isn't a NanoVNA-H"):
        main(
            ["thru_check", "2", "thru", "--port", "COM3"],
            open_vna=lambda port: NanoVNA(port, serial_factory=factory_for(fake)),
            repo_root=tmp_path,
        )
    assert fake.written == [b"\r", INFO]
    assert not (tmp_path / "data").exists()
