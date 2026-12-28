"""Tests for scripts/mismatch_check.py, on the real Nov 19 sweeps and on copies of
them saved with a fingerprint (one copy is SIMULATED, and says so)."""

from pathlib import Path

import pytest

from core.calibration import load_nanovna_calibration
from core.sweep_file import load_sweep, save_sweep
from core.vna import SweepResult
from scripts.mismatch_check import main

REPO = Path(__file__).resolve().parents[1]
NOV19 = REPO / "data" / "2026-11-19"
RECORD = REPO / "data" / "calibrations" / "nanovna_0ae4dddd085c.csv"
NOV19_ARGS = ["--thru", "thru_1[23]*.csv", "--calibration", str(RECORD)]
HEADER = [
    "Calibration 0ae4dddd085c (slot 2)",
    "7 files record no fingerprint (saved before Dec 15): matched by slot only",
    "thru_120355.csv: skipped, fails the thru limits (worst error +97.135 dB at 63.047 MHz)",
    "Port 2's reflection: the mean S11 of 4 thru checks, largest -19.9 dB at 603.016 MHz",
    "Enhanced response looks off: the thru checks follow its pattern with r = -0.18",
]


def test_the_model_follows_the_1db_pads_errors(capsys):
    main(["pad_1db", str(NOV19), "pad_1db_run*.csv", *NOV19_ARGS])
    assert capsys.readouterr().out == "\n".join(
        HEADER
        + [
            "pad_1db: nominal 1 dB, 0.050 to 676.000 MHz; errors are measured loss minus nominal",
            "pad_1db_run1_122223.csv (at 0.050 MHz: -0.122 dB)",
            "  as measured: mean -0.095, worst -0.208 at 585.018 MHz, spread 0.200 dB",
            "  corrected:   mean -0.088, worst -0.152 at 315.033 MHz, spread 0.108 dB",
            "  model: predicts -0.139 to +0.119 dB, r = +0.92",
            "pad_1db_run2_122503.csv (at 0.050 MHz: -0.123 dB)",
            "  as measured: mean -0.099, worst -0.212 at 576.018 MHz, spread 0.195 dB",
            "  corrected:   mean -0.092, worst -0.131 at 675.013 MHz, spread 0.087 dB",
            "  model: predicts -0.139 to +0.118 dB, r = +0.92",
            "",
        ]
    )


def test_above_676_mhz_the_20db_pad_reads_light_by_more_than_the_model_explains(capsys):
    main(
        [
            "pad_20db",
            str(NOV19),
            "pad_20db_run1*.csv",
            *NOV19_ARGS,
            "--band",
            "700e6",
            "900e6",
        ]
    )
    assert capsys.readouterr().out.splitlines()[-5:] == [
        "pad_20db: nominal 20 dB, 700.000 to 900.000 MHz; errors are measured loss minus nominal",
        "pad_20db_run1_125448.csv (at 0.050 MHz: -0.093 dB)",
        "  as measured: mean -0.573, worst -0.752 at 900.000 MHz, spread 0.385 dB",
        "  corrected:   mean -0.571, worst -0.713 at 819.005 MHz, spread 0.294 dB",
        "  model: predicts -0.088 to +0.075 dB, r = +0.13",
    ]


@pytest.mark.parametrize(
    "argv, message",
    [
        (
            ["vlf120", str(NOV19), "vlf120_*.csv", *NOV19_ARGS],
            "vlf120 isn't an attenuator: the model assumes a matched part",
        ),
        (
            ["pad_1db", str(NOV19), "nothing_*.csv", *NOV19_ARGS],
            f"No files match 'nothing_*.csv' in {NOV19}",
        ),
        (  # the Nov 19 files predate fingerprints, so the record must be named
            ["pad_1db", str(NOV19), "pad_1db_run*.csv", "--thru", "thru_1[23]*.csv"],
            "pad_1db_run1_122223.csv records no calibration fingerprint "
            "(saved before Dec 15), so pass --calibration",
        ),
        (  # port 2 padded: slot 3's calibration, not this one
            ["pad_3db", str(NOV19), "pad_3db_padded_10db_run1*.csv", *NOV19_ARGS],
            "pad_3db_padded_10db_run1_170211.csv was taken on slot 3, "
            "and calibration 0ae4dddd085c is slot 2's",
        ),
        (  # the thru disconnected by mistake is all there is
            ["pad_1db", str(NOV19), "pad_1db_run1*.csv", "--thru", "thru_120355.csv"]
            + ["--calibration", str(RECORD)],
            "No thru check passes the thru limits, so port 2's reflection is unknown",
        ),
        (
            [
                "pad_1db",
                str(NOV19),
                "pad_1db_run1*.csv",
                *NOV19_ARGS,
                "--band",
                "1e3",
                "676e6",
            ],
            "The band must lie within the sweep (50000 to 9e+08 Hz) and hold at least 3 points",
        ),
    ],
)
def test_it_refuses(argv, message, capsys):
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert str(stop.value) == message


def copy_with_metadata(folder, name, source, metadata, change=None):
    """Save a Nov 19 sweep under `name` with new metadata (and changed data)."""
    sweep, _ = load_sweep(NOV19 / source)
    if change:
        sweep = change(sweep)
    save_sweep(folder / name, sweep, metadata)


FINGERPRINTED = {"slot": "2", "cal_fingerprint": "0ae4dddd085c"}


def test_files_with_a_fingerprint_find_their_record(tmp_path, capsys):
    copy_with_metadata(
        tmp_path, "pad_check.csv", "pad_1db_run1_122223.csv", FINGERPRINTED
    )
    copy_with_metadata(tmp_path, "thru_check.csv", "thru_124329.csv", FINGERPRINTED)
    main(
        ["pad_1db", str(tmp_path), "pad_check.csv", "--thru", "thru_check.csv"],
        repo_root=REPO,
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Calibration 0ae4dddd085c (slot 2)"
    assert not any("record no fingerprint" in line for line in lines)


def test_files_on_two_calibrations_are_refused(tmp_path):
    factory = {"slot": "0", "cal_fingerprint": "7b0741b17163"}
    copy_with_metadata(
        tmp_path, "pad_check.csv", "pad_1db_run1_122223.csv", FINGERPRINTED
    )
    copy_with_metadata(tmp_path, "thru_check.csv", "thru_slot0_130357.csv", factory)
    with pytest.raises(SystemExit) as stop:
        main(["pad_1db", str(tmp_path), "pad_check.csv", "--thru", "thru_check.csv"])
    assert str(stop.value) == (
        "The files were taken on more than one calibration: 0ae4dddd085c, 7b0741b17163"
    )
    with pytest.raises(SystemExit) as stop:  # naming the record doesn't change that
        main(
            ["pad_1db", str(tmp_path), "pad_check.csv", "--thru", "thru_check.csv"]
            + ["--calibration", str(RECORD)]
        )
    assert (
        str(stop.value)
        == "thru_check.csv was taken on calibration 7b0741b17163, not 0ae4dddd085c"
    )


def test_a_sweep_at_other_frequencies_is_refused(tmp_path):
    def shift(sweep):
        return SweepResult(sweep.frequency_hz + 1000, sweep.s11, sweep.s21)

    copy_with_metadata(
        tmp_path, "pad_check.csv", "pad_1db_run1_122223.csv", FINGERPRINTED, shift
    )
    copy_with_metadata(tmp_path, "thru_check.csv", "thru_124329.csv", FINGERPRINTED)
    with pytest.raises(SystemExit) as stop:
        main(["pad_1db", str(tmp_path), "pad_check.csv", "--thru", "thru_check.csv"])
    assert (
        str(stop.value)
        == "pad_check.csv was swept at other frequencies than calibration 0ae4dddd085c"
    )


SOURCE_MATCH = load_nanovna_calibration(RECORD).terms["source_match"]


def thru_with_enhanced_response(port2_scale):
    """SIMULATED: a real thru's S11 (port 2's reflection) scaled by port2_scale,
    with the S21 that enhanced response would report for it."""

    def change(sweep):
        s11 = sweep.s11 * port2_scale
        return SweepResult(sweep.frequency_hz, s11, 1 - SOURCE_MATCH * s11)

    return change


def test_a_thru_check_with_enhanced_response_on_fails_and_says_why(tmp_path, capsys):
    # With our port 2, enhanced response pushes the thru 0.175 dB off: a FAIL.
    copy_with_metadata(
        tmp_path, "pad_check.csv", "pad_1db_run1_122223.csv", FINGERPRINTED
    )
    copy_with_metadata(
        tmp_path,
        "thru_check.csv",
        "thru_124329.csv",
        FINGERPRINTED,
        thru_with_enhanced_response(1.0),
    )
    with pytest.raises(SystemExit) as stop:
        main(["pad_1db", str(tmp_path), "pad_check.csv", "--thru", "thru_check.csv"])
    assert (
        str(stop.value)
        == "No thru check passes the thru limits, so port 2's reflection is unknown"
    )
    assert capsys.readouterr().out.splitlines()[-1] == (
        "thru_check.csv: skipped, fails the thru limits (worst error +0.175 dB at 648.014 MHz); "
        "it follows enhanced response's pattern (r = +1.00), so that may be on"
    )


def test_passing_thru_checks_with_enhanced_response_on_are_refused(tmp_path):
    # A better-matched port 2 (half the reflection) keeps the thru within limits.
    copy_with_metadata(
        tmp_path, "pad_check.csv", "pad_1db_run1_122223.csv", FINGERPRINTED
    )
    copy_with_metadata(
        tmp_path,
        "thru_check.csv",
        "thru_124329.csv",
        FINGERPRINTED,
        thru_with_enhanced_response(0.5),
    )
    with pytest.raises(SystemExit) as stop:
        main(["pad_1db", str(tmp_path), "pad_check.csv", "--thru", "thru_check.csv"])
    assert str(stop.value) == (
        "The thru checks follow the pattern enhanced response leaves (r = +1.00): "
        "it looks on, and this correction would apply it twice"
    )


DEC25 = REPO / "data" / "2026-12-25"


@pytest.mark.parametrize(
    "pattern, thru, expected",
    [
        (  # slot 4, calibrated and measured at the lowest drive (power 0)
            "pad_20db_run[12]_*.csv",
            "thru_check_23[01]*.csv",
            [
                "  as measured: mean -0.081, worst +0.434 at 891.000 MHz, spread 0.798 dB",
                "  as measured: mean -0.007, worst +0.712 at 882.001 MHz, spread 1.116 dB",
            ],
        ),
        (  # slot 2 the same night, at auto drive
            "pad_20db_run[34]_*.csv",
            "thru_check_2[23][25]*.csv",
            [
                "  as measured: mean -0.560, worst -0.746 at 900.000 MHz, spread 0.439 dB",
                "  as measured: mean -0.598, worst -0.867 at 900.000 MHz, spread 0.564 dB",
            ],
        ),
    ],
)
def test_on_dec_25_the_20db_pads_drop_depends_on_the_drive_level(
    pattern, thru, expected, capsys
):
    main(["pad_20db", str(DEC25), pattern, "--thru", thru, "--band", "700e6", "900e6"])
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith("  as measured:")] == expected


DEC26 = REPO / "data" / "2026-12-26"


def test_on_dec_26_the_corrected_10db_pad_stays_within_its_tolerance(capsys):
    # Slot 4 at the lowest drive and 30 Hz IF bandwidth, with the evening thru
    # check giving port 2's reflection (data/2026-12-26/NOTES.md).
    main(
        [
            "pad_10db",
            str(DEC26),
            "pad_10db_30hz_*.csv",
            "--thru",
            "thru_timeout_test_19*.csv",
        ]
    )
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith("  corrected:")] == [
        "  corrected:   mean +0.031, worst +0.069 at 549.019 MHz, spread 0.121 dB",
        "  corrected:   mean +0.030, worst +0.075 at 576.018 MHz, spread 0.132 dB",
    ]


DEC27 = REPO / "data" / "2026-12-27"


def test_on_dec_27_the_reconnected_10db_pad_stays_near_its_tolerance(capsys):
    # Runs 2-5, reconnected before each run, in the station's state after the
    # switch, so the after-check gives port 2's reflection (data/2026-12-27/NOTES.md).
    main(
        [
            "pad_10db",
            str(DEC27),
            "pad_10db_30hz_run[2-5]_*.csv",
            "--thru",
            "thru_check_after_*.csv",
        ]
    )
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith("  corrected:")] == [
        "  corrected:   mean -0.007, worst -0.099 at 675.013 MHz, spread 0.124 dB",
        "  corrected:   mean +0.026, worst -0.082 at 675.013 MHz, spread 0.141 dB",
        "  corrected:   mean +0.010, worst -0.094 at 675.013 MHz, spread 0.144 dB",
        "  corrected:   mean -0.006, worst -0.103 at 675.013 MHz, spread 0.129 dB",
    ]
