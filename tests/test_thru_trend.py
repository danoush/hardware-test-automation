"""Tests for scripts/thru_trend.py, on the real Dec 27 and Dec 28 thru checks and
on copies of them (two copies have edited headers or data, and say so)."""

import math
import shutil
from pathlib import Path

import pytest

from core.sweep_file import load_sweep, save_sweep
from core.vna import SweepResult
from scripts.thru_trend import BANDS, main, plot_trend

DATA = Path(__file__).resolve().parents[1] / "data"
DEC27 = DATA / "2026-12-27"
WARMUP = DATA / "2026-12-28"
COLUMNS = (
    "time      minutes  IF bandwidth  result       50 kHz     <300 MHz  300-676 MHz"
    "  700-900 MHz"
)


def test_the_warm_up_log(capsys):
    # The morning's cold start: files saved at 04:xx and 05:xx.
    main([str(WARMUP), "warmup_*_0[45]????.csv"])
    assert capsys.readouterr().out.splitlines() == [
        "Calibration bb6f9564d9b1: 13 thru checks, 2026-12-28 04:47:48 to 05:49:20;"
        " mean |S21| in dB, 0 is right",
        COLUMNS,
        "04:47:48      0.0        100 Hz  PASS         +0.012       +0.016       -0.025       -0.177",
        "04:52:56      5.1        100 Hz  PASS         +0.009       +0.015       +0.004       -0.047",
        "04:58:04     10.3        100 Hz  PASS         +0.009       +0.015       +0.016       +0.016",
        "05:03:11     15.4        100 Hz  PASS         +0.008       +0.016       +0.027       +0.056",
        "05:08:19     20.5        100 Hz  PASS         +0.008       +0.016       +0.031       +0.076",
        "05:13:27     25.6        100 Hz  PASS         +0.007       +0.015       +0.031       +0.075",
        "05:18:34     30.8        100 Hz  PASS         +0.006       +0.014       +0.029       +0.077",
        "05:23:42     35.9        100 Hz  PASS         +0.006       +0.014       +0.030       +0.077",
        "05:28:50     41.0        100 Hz  PASS         +0.005       +0.013       +0.025       +0.060",
        "05:33:57     46.1        100 Hz  PASS         +0.007       +0.015       +0.028       +0.067",
        "05:39:05     51.3        100 Hz  PASS         +0.007       +0.015       +0.028       +0.064",
        "05:44:13     56.4        100 Hz  PASS         +0.007       +0.015       +0.030       +0.067",
        "05:49:20     61.5        100 Hz  PASS         +0.007       +0.015       +0.031       +0.068",
    ]


def test_rows_come_in_the_order_measured_not_the_order_of_the_names(capsys):
    # By name, thru_check_after_071031 sorts before thru_check_before_063658.
    main([str(DEC27), "thru_*.csv"])
    assert capsys.readouterr().out.splitlines() == [
        "Calibration bb6f9564d9b1: 4 thru checks, 2026-12-27 01:55:44 to 07:10:31;"
        " mean |S21| in dB, 0 is right",
        COLUMNS,
        "01:55:44      0.0        100 Hz  PASS         +0.012       -0.006       -0.036       -0.159",
        "01:56:23      0.7        100 Hz  PASS         +0.011       -0.007       -0.036       -0.152",
        "06:36:58    281.2         30 Hz  PASS         +0.014       -0.003       -0.040       -0.176",
        "07:10:31    314.8         30 Hz  PASS         +0.008       +0.014       +0.026       +0.086",
    ]


def test_checks_on_different_days_show_both_dates(tmp_path, capsys):
    shutil.copy(DEC27 / "thru_check_after_071031.csv", tmp_path)
    shutil.copy(WARMUP / "warmup_00_044748.csv", tmp_path)
    main([str(tmp_path), "*.csv"])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == (
        "Calibration bb6f9564d9b1: 2 thru checks, 2026-12-27 07:10:31 to "
        "2026-12-28 04:47:48; mean |S21| in dB, 0 is right"
    )
    assert lines[3].startswith("04:47:48   1297.3")


def probe_copies(tmp_path, probe_ohm_by_name):
    """Copy Dec 28's first two warm-up checks into tmp_path, adding a
    SIMULATED probe_ohm to the headers named in probe_ohm_by_name."""
    for name in ("warmup_00_044748.csv", "warmup_01_045256.csv"):
        sweep, metadata = load_sweep(WARMUP / name)
        if name in probe_ohm_by_name:
            metadata["probe_ohm"] = probe_ohm_by_name[name]
        save_sweep(tmp_path / name, sweep, metadata)


def test_checks_that_read_the_probe_show_it_in_degrees(tmp_path, capsys):
    probe_copies(tmp_path, {"warmup_01_045256.csv": "109.520"})
    main([str(tmp_path), "*.csv"])
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == [
        COLUMNS + "  probe °C",
        "04:47:48      0.0        100 Hz  PASS         +0.012       +0.016       -0.025       -0.177         -",
        "04:52:56      5.1        100 Hz  PASS         +0.009       +0.015       +0.004       -0.047     24.45",
    ]


def test_a_probe_reading_that_isnt_a_pt100_is_refused(tmp_path):
    probe_copies(tmp_path, {"warmup_00_044748.csv": "50.0"})
    with pytest.raises(SystemExit) as stop:
        main([str(tmp_path), "*.csv"])
    assert str(stop.value) == (
        "warmup_00_044748.csv's probe_ohm can't be used: 50.000 ohms isn't a PT100 "
        "reading from 0 to 850 °C (100 to 390.48 ohms)"
    )


@pytest.mark.parametrize(
    "folder, pattern, message",
    [
        (
            DEC27,
            "*.csv",
            "pad_10db_30hz_run1_063907.csv isn't a graded thru check (part: pad_10db)",
        ),
        (
            DATA / "2026-11-19",
            "thru_115311.csv",
            "thru_115311.csv isn't a graded thru check (part: none)",
        ),
        (WARMUP, "nothing_*.csv", f"No files match 'nothing_*.csv' in {WARMUP}"),
    ],
)
def test_it_refuses(folder, pattern, message):
    with pytest.raises(SystemExit) as stop:
        main([str(folder), pattern])
    assert str(stop.value) == message


def test_it_refuses_thru_checks_on_two_calibrations(tmp_path):
    shutil.copy(DATA / "2026-12-22" / "thru_check_073441.csv", tmp_path)  # slot 2
    shutil.copy(WARMUP / "warmup_00_044748.csv", tmp_path)  # slot 4
    with pytest.raises(SystemExit) as stop:
        main([str(tmp_path), "*.csv"])
    assert str(stop.value) == (
        "These thru checks were measured on 2 calibrations (0ae4dddd085c: 1 file, "
        "bb6f9564d9b1: 1 file); a trend across calibrations would mix a "
        "calibration change with drift"
    )


def test_it_refuses_a_thru_check_without_a_fingerprint(tmp_path):
    # A copy of a real check with its fingerprint taken out of the header.
    sweep, metadata = load_sweep(WARMUP / "warmup_01_045256.csv")
    del metadata["cal_fingerprint"]
    save_sweep(tmp_path / "no_fingerprint.csv", sweep, metadata)
    with pytest.raises(SystemExit) as stop:
        main([str(tmp_path), "*.csv"])
    assert str(stop.value) == (
        "no_fingerprint.csv records no calibration fingerprint (saved before Dec 15),"
        " so it can't be shown to share a calibration with the others"
    )


def test_it_refuses_a_thru_check_swept_at_other_frequencies(tmp_path):
    shutil.copy(WARMUP / "warmup_00_044748.csv", tmp_path)
    sweep, metadata = load_sweep(WARMUP / "warmup_01_045256.csv")
    shifted = SweepResult(
        frequency_hz=sweep.frequency_hz + 1.0, s11=sweep.s11, s21=sweep.s21
    )
    metadata["label"] = "SIMULATED: warmup_01's data at frequencies moved by 1 Hz"
    save_sweep(tmp_path / "shifted.csv", shifted, metadata)
    with pytest.raises(SystemExit) as stop:
        main([str(tmp_path), "*.csv"])
    assert str(stop.value) == (
        "shifted.csv was swept at other frequencies than warmup_00_044748.csv"
    )


def test_plot_writes_a_png_and_says_where(tmp_path, capsys):
    # The second cold start and the warm restart, as in the README.
    png = tmp_path / "plots" / "trend.png"
    main([str(WARMUP), "*_1[01]????.csv", "--plot", str(png)])
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("Calibration bb6f9564d9b1: 18 thru checks, ")
    assert out[-1] == f"Saved the plot to {png}"
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_plot_draws_each_band_with_its_numbers(tmp_path):
    minutes = [0.0, 5.0, 10.0]
    means = [
        [0.01, 0.02, -0.03, -0.18],
        [0.01, 0.02, 0.00, -0.05],
        [0.01, 0.02, 0.03, 0.07],
    ]
    fig = plot_trend(minutes, means, "made-up numbers", tmp_path / "trend.png")
    lines = [
        line
        for line in fig.axes[0].get_lines()
        if line.get_label() in {band for band, _, _ in BANDS}
    ]
    assert [line.get_label() for line in lines] == [band for band, _, _ in BANDS]
    for column, line in enumerate(lines):
        assert list(line.get_xdata()) == minutes
        assert list(line.get_ydata()) == [row[column] for row in means]
    # Each band is labeled at the right, as well as in the legend.
    labels = {text.get_text() for text in fig.axes[0].texts}
    assert labels == {band for band, _, _ in BANDS}


def test_plot_leaves_out_a_band_with_no_points(tmp_path):
    nan = math.nan
    means = [[nan, 0.02, 0.03, 0.07], [nan, 0.02, 0.03, 0.06]]
    fig = plot_trend([0.0, 5.0], means, "made-up numbers", tmp_path / "trend.png")
    drawn = [line.get_label() for line in fig.axes[0].get_lines()]
    assert "50 kHz" not in drawn
    assert {"<300 MHz", "300-676 MHz", "700-900 MHz"} <= set(drawn)


RECORDS = DATA / "calibrations"
SLOT1_RECORD = RECORDS / "nanovna_3e90090552e7.csv"


def test_recorrecting_puts_slot_4s_checks_on_slot_1s_terms(capsys):
    # The Dec 28 warm restart on slot 4: as saved it recovers to +0.069 dB from
    # 700 to 900 MHz; with slot 1's terms, to 0.
    main([str(WARMUP), "restart_*.csv", "--recorrect", str(SLOT1_RECORD)])
    assert capsys.readouterr().out.splitlines() == [
        "Calibration 3e90090552e7 (re-corrected; measured on bb6f9564d9b1: 6): 6 thru"
        " checks, 2026-12-28 11:42:11 to 11:52:50; mean |S21| in dB, 0 is right",
        COLUMNS,
        "11:42:11      0.0        100 Hz  PASS         +0.006       +0.005       -0.011       -0.045",
        "11:43:19      1.1        100 Hz  PASS         +0.004       +0.003       -0.004       -0.018",
        "11:44:26      2.2        100 Hz  PASS         +0.002       +0.001       -0.003       -0.010",
        "11:45:34      3.4        100 Hz  PASS         +0.001       +0.001       -0.003       -0.003",
        "11:47:42      5.5        100 Hz  PASS         +0.000       -0.000       -0.001       +0.003",
        "11:52:50     10.7        100 Hz  PASS         -0.001       -0.000       -0.000       -0.000",
    ]


def test_recorrecting_with_the_checks_own_calibration_changes_no_number(capsys):
    main([str(WARMUP), "restart_*.csv"])
    plain = capsys.readouterr().out.splitlines()
    main(
        [
            str(WARMUP),
            "restart_*.csv",
            "--recorrect",
            str(RECORDS / "nanovna_bb6f9564d9b1.csv"),
        ]
    )
    same = capsys.readouterr().out.splitlines()
    assert same[0].startswith(
        "Calibration bb6f9564d9b1 (re-corrected; measured on bb6f9564d9b1: 6): 6 thru"
    )
    assert same[1:] == plain[1:]


def test_recorrected_checks_on_two_calibrations_share_a_trend(tmp_path, capsys):
    shutil.copy(WARMUP / "restart_05_115250.csv", tmp_path)  # slot 4
    shutil.copy(WARMUP / "thru_check_141300.csv", tmp_path)  # slot 1
    main([str(tmp_path), "*.csv", "--recorrect", str(SLOT1_RECORD)])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == (
        "Calibration 3e90090552e7 (re-corrected; measured on 3e90090552e7: 1,"
        " bb6f9564d9b1: 1): 2 thru checks, 2026-12-28 11:52:50 to 14:13:00; mean"
        " |S21| in dB, 0 is right"
    )
    assert lines[2:] == [
        "11:52:50      0.0        100 Hz  PASS         -0.001       -0.000       -0.000       -0.000",
        "14:13:00    140.2         30 Hz  PASS         -0.001       -0.002       +0.000       -0.001",
    ]


def test_recorrecting_refuses_a_check_whose_calibration_has_no_record(tmp_path):
    folder = tmp_path / "records"
    folder.mkdir()
    shutil.copy(SLOT1_RECORD, folder)
    record = folder / SLOT1_RECORD.name
    with pytest.raises(SystemExit) as excinfo:
        main([str(WARMUP), "restart_00_*.csv", "--recorrect", str(record)])
    assert str(excinfo.value) == (
        f"restart_00_114211.csv was measured on calibration bb6f9564d9b1, and {folder}"
        " has no record of it"
    )


def test_recorrecting_refuses_another_drive():
    record = RECORDS / "nanovna_0ae4dddd085c.csv"  # slot 2, at auto drive
    with pytest.raises(SystemExit) as excinfo:
        main([str(WARMUP), "restart_00_*.csv", "--recorrect", str(record)])
    assert str(excinfo.value) == (
        "restart_00_114211.csv was measured at power 0 and calibration 0ae4dddd085c"
        " was made at power auto: the error terms depend on the drive"
    )


def test_recorrecting_refuses_an_edited_record(tmp_path):
    # A copy of slot 1's record with one digit of the last line changed.
    text = SLOT1_RECORD.read_text(encoding="utf-8").splitlines()
    last = text[-1]
    text[-1] = last[:-1] + ("1" if last[-1] != "1" else "2")
    record = tmp_path / SLOT1_RECORD.name
    record.write_text("\n".join(text) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        main([str(WARMUP), "restart_00_*.csv", "--recorrect", str(record)])
    assert str(excinfo.value) == (
        f"Can't use {record} as a calibration record: nanovna_3e90090552e7.csv: its"
        " numbers don't give its fingerprint 3e90090552e7, so the file was changed"
    )


def test_recorrected_checks_minutes_apart_on_the_bench_agree(capsys):
    # Dec 31: slot 4, then slot 1 7.6 minutes later, both on slot 1's terms.
    main(
        [str(DATA / "2026-12-31"), "recorrect_*.csv", "--recorrect", str(SLOT1_RECORD)]
    )
    assert capsys.readouterr().out.splitlines()[2:] == [
        "02:55:07      0.0         30 Hz  PASS         -0.008       -0.003       -0.008       -0.003",
        "03:02:41      7.6         30 Hz  PASS         -0.009       -0.003       -0.010       +0.002",
    ]
