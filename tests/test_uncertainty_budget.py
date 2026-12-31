"""Tests for scripts/uncertainty_budget.py, on the real sweeps the budget is
built from. The config is pinned here, a copy of config/uncertainty.toml as of
Dec 30, so adding evidence to the real one doesn't change these numbers; the
refusals edit copies of it."""

from pathlib import Path

import pytest

from core.sweep_file import load_sweep, save_sweep
from core.vna import SweepResult
from scripts.uncertainty_budget import main

REPO = Path(__file__).resolve().parents[1]
CONFIG = """# Evidence for the uncertainty budget (scripts/uncertainty_budget.py, Dec 30).
#
# Every number in the budget comes from the saved sweeps named here, so the
# budget changes when the evidence does: list another warm thru check, a
# torqued reconnection test or a new pair, and it's worked out again. Paths
# are from the repo's root. The budget covers only measurements made under
# [conditions].

[conditions]
power = 0          # the drive every sweep and calibration records: P2, the lowest
if_bandwidth_hz = 30
warm_minutes = 30  # the rule: on this long before calibrating or measuring
connections = "by hand, no torque wrench"

# The analyzer's warm-up: a thru check about 15 s after switching on and one
# 35 minutes later, on one calibration. What's left after warm_minutes is the
# climb times exp(-warm_minutes / time_constant_minutes), using the time
# constant of the slower of the two Dec 28 cold starts.
[warm_up]
cold = "data/2026-12-29/thru_check_cold_105720.csv"
warm = "data/2026-12-29/thru_check_warm_113235.csv"
time_constant_minutes = 8.4

# One pad reconnected by hand between runs: Dec 27, runs 2 to 5 (run 1 was
# still warming up). Their spread, less that pad's own noise, is the
# reconnection term, used for every pad.
[reconnection]
part = "pad_10db"
files = [
    "data/2026-12-27/pad_10db_30hz_run2_070134.csv",
    "data/2026-12-27/pad_10db_30hz_run3_070338.csv",
    "data/2026-12-27/pad_10db_30hz_run4_070509.csv",
    "data/2026-12-27/pad_10db_30hz_run5_070822.csv",
]

# Each station: a calibration and its warm session-start thru checks, one per
# session. A thru should read 0 dB, so their readings give the zero term, and
# their S11 is port 2's reflection.
[stations.slot1]
calibration = "data/calibrations/nanovna_3e90090552e7.csv"
warm_thru_checks = [
    "data/2026-12-28/thru_check_141300.csv",       # minutes after calibrating
    "data/2026-12-29/thru_check_warm_113235.csv",
]

[stations.slot4]
calibration = "data/calibrations/nanovna_bb6f9564d9b1.csv"
warm_thru_checks = [
    "data/2026-12-26/thru_timeout_test_094753.csv",
    "data/2026-12-27/thru_check_after_071031.csv",
]

# Each pad: two sweeps back to back without reconnecting (Dec 26, 30 Hz),
# which give its noise and the S21 the port-2 bounce is worked out from, and
# sweeps whose S11 bounds its own match (the worst |S11| in each band; S22,
# never measured, is taken to be the same). The reflection sweeps are Nov 19's
# with port 2 padded by the 10 dB pad, so port 2's reflection barely reaches
# them; the 10 dB pad was that padding, so its own are unpadded, where port 2
# reaches its S11 at under -40 dB.
[parts.pad_1db]
pair = [
    "data/2026-12-26/pad_1db_30hz_run1_195515.csv",
    "data/2026-12-26/pad_1db_30hz_run2_195848.csv",
]
reconnected = true  # reconnected between its runs, so its noise term holds a reconnection too
reflection = [
    "data/2026-11-19/pad_1db_padded_10db_run1_164540.csv",
    "data/2026-11-19/pad_1db_padded_10db_run2_164908.csv",
]

[parts.pad_2db]
pair = [
    "data/2026-12-26/pad_2db_30hz_run1_200529.csv",
    "data/2026-12-26/pad_2db_30hz_run2_200558.csv",
]
reflection = [
    "data/2026-11-19/pad_2db_padded_10db_run1_165438.csv",
    "data/2026-11-19/pad_2db_padded_10db_run2_165629.csv",
]

[parts.pad_3db]
pair = [
    "data/2026-12-26/pad_3db_30hz_run1_205750.csv",
    "data/2026-12-26/pad_3db_30hz_run2_205824.csv",
]
reflection = [
    "data/2026-11-19/pad_3db_padded_10db_run1_170211.csv",
    "data/2026-11-19/pad_3db_padded_10db_run2_171229.csv",
]

[parts.pad_6db]
pair = [
    "data/2026-12-26/pad_6db_30hz_run1_210037.csv",
    "data/2026-12-26/pad_6db_30hz_run2_210237.csv",
]
reflection = [
    "data/2026-11-19/pad_6db_padded_10db_run1_171613.csv",
    "data/2026-11-19/pad_6db_padded_10db_run2_171755.csv",
]

[parts.pad_10db]
pair = [
    "data/2026-12-26/pad_10db_30hz_run1_210602.csv",
    "data/2026-12-26/pad_10db_30hz_run2_210639.csv",
]
reflection = [
    "data/2026-11-19/pad_10db_run1_123705.csv",
    "data/2026-11-19/pad_10db_run2_124114.csv",
]

[parts.pad_20db]
pair = [
    "data/2026-12-26/pad_20db_30hz_run1_210944.csv",
    "data/2026-12-26/pad_20db_30hz_run2_212120.csv",
]
reflection = [
    "data/2026-11-19/pad_20db_padded_10db_run1_172003.csv",
    "data/2026-11-19/pad_20db_padded_10db_run2_172247.csv",
]
"""
HEADER = [
    "Uncertainty budget: slot1, calibration 3e90090552e7 (slot 1)",
    "Covers: power setting 0, 30 Hz IF bandwidth, 30+ minutes warm, connections by hand, no torque wrench",
    "Evidence: 2 warm thru checks (2026-12-28, 2026-12-29), 4 reconnection runs of pad_10db, a back-to-back pair and reflection sweeps of each pad, a cold and a warm thru check",
    "U = k u_c, k for 95.45% at the effective degrees of freedom; TUR = tolerance / U",
]
NOTE = "pad_1db's pair was reconnected between its runs, so its noise term includes a reconnection, counted twice"


def run(tmp_path, *args, config=CONFIG):
    path = tmp_path / "uncertainty.toml"
    path.write_text(config, encoding="utf-8")
    main([*args, "--config", str(path)])


def refused(tmp_path, *args, config=CONFIG):
    with pytest.raises(SystemExit) as error:
        run(tmp_path, *args, config=config)
    return str(error.value)


def edited(old, new):
    assert CONFIG.count(old) == 1, old
    return CONFIG.replace(old, new)


# ---------- the budget ----------


def test_the_summary_for_slot1(tmp_path, capsys):
    run(tmp_path, "slot1")
    assert capsys.readouterr().out.splitlines() == HEADER + [
        "0.050 to 676.000 MHz, graded:",
        "  part      corrected: U (k), worst point        TUR     accept within  as graded: bounce + U, worst point   TUR",
        "  pad_1db   0.053 dB (3.31) at 144.042 MHz       1.9:1   ±0.047 dB      0.213 dB at 567.019 MHz              0.47:1",
        "  pad_2db   0.058 dB (3.31) at 459.024 MHz       1.7:1   ±0.042 dB      0.199 dB at 567.019 MHz              0.5:1",
        "  pad_3db   0.057 dB (3.31) at 333.031 MHz       1.8:1   ±0.043 dB      0.195 dB at 558.019 MHz              0.51:1",
        "  pad_6db   0.058 dB (3.31) at 414.027 MHz       1.7:1   ±0.042 dB      0.204 dB at 540.020 MHz              0.49:1",
        "  pad_10db  0.057 dB (3.31) at 414.027 MHz       1.7:1   ±0.043 dB      0.220 dB at 657.014 MHz              0.45:1",
        "  pad_20db  0.052 dB (2.25) at 639.014 MHz       1.9:1   ±0.048 dB      0.227 dB at 648.014 MHz              0.44:1",
        "above 676.000 MHz, not graded:",
        "  part      corrected: U (k), worst point        TUR     accept within  as graded: bounce + U, worst point   TUR",
        "  pad_1db   0.440 dB (4.53) at 819.005 MHz       0.23:1  none           0.491 dB at 819.005 MHz              0.2:1",
        "  pad_2db   0.433 dB (4.53) at 819.005 MHz       0.23:1  none           0.494 dB at 819.005 MHz              0.2:1",
        "  pad_3db   0.432 dB (4.53) at 819.005 MHz       0.23:1  none           0.489 dB at 819.005 MHz              0.2:1",
        "  pad_6db   0.434 dB (4.53) at 819.005 MHz       0.23:1  none           0.504 dB at 819.005 MHz              0.2:1",
        "  pad_10db  0.435 dB (4.53) at 819.005 MHz       0.23:1  none           0.502 dB at 819.005 MHz              0.2:1",
        "  pad_20db  0.456 dB (4.53) at 819.005 MHz       0.22:1  none           0.543 dB at 819.005 MHz              0.18:1",
        NOTE,
    ]


def test_one_pads_terms(tmp_path, capsys):
    run(tmp_path, "slot1", "--part", "pad_10db")
    assert capsys.readouterr().out.splitlines() == HEADER + [
        "pad_10db, 0.050 to 676.000 MHz, graded: corrected reading, worst at 414.027 MHz",
        "    term                               u (dB)   type distribution dof",
        "    noise                              0.0039   A    normal       42",
        "    reconnection                       0.0162   A    normal       3",
        "    zero (warm thru checks)            0.0041   A    normal       2",
        "    warm-up left after the rule        0.0005   B    rectangular  inf",
        "    port 2 x pad S22                   0.0027   B    U-shaped     inf",
        "    combined u_c                       0.0173   effective dof 3",
        "    expanded U (k = 3.31)              0.0574",
        "pad_10db, 0.050 to 676.000 MHz, graded: as graded today, worst at 657.014 MHz",
        "    term                               u (dB)   type distribution dof",
        "    noise                              0.0039   A    normal       42",
        "    reconnection                       0.0162   A    normal       3",
        "    zero (warm thru checks)            0.0047   A    normal       2",
        "    warm-up left after the rule        0.0014   B    rectangular  inf",
        "    port 2 x pad S22                   0.0062   B    U-shaped     inf",
        "    source match x pad S11             0.0135   B    U-shaped     inf",
        "    combined u_c                       0.0228   effective dof 11",
        "    expanded U (k = 2.87)              0.0654   (the corrected reading's k)",
        "    port-2 bounce, a known error       +0.1547",
        "    bounce + U                         0.2201",
        "pad_10db, above 676.000 MHz, not graded: corrected reading, worst at 819.005 MHz",
        "    term                               u (dB)   type distribution dof",
        "    noise                              0.0119   A    normal       25",
        "    reconnection                       0.0201   A    normal       3",
        "    zero (warm thru checks)            0.0928   A    normal       2",
        "    warm-up left after the rule        0.0064   B    rectangular  inf",
        "    port 2 x pad S22                   0.0058   B    U-shaped     inf",
        "    combined u_c                       0.0960   effective dof 2",
        "    expanded U (k = 4.53)              0.4351",
        "pad_10db, above 676.000 MHz, not graded: as graded today, worst at 819.005 MHz",
        "    term                               u (dB)   type distribution dof",
        "    noise                              0.0119   A    normal       25",
        "    reconnection                       0.0201   A    normal       3",
        "    zero (warm thru checks)            0.0928   A    normal       2",
        "    warm-up left after the rule        0.0064   B    rectangular  inf",
        "    port 2 x pad S22                   0.0058   B    U-shaped     inf",
        "    source match x pad S11             0.0220   B    U-shaped     inf",
        "    combined u_c                       0.0985   effective dof 2",
        "    expanded U (k = 4.53)              0.4464",
        "    port-2 bounce, a known error       +0.0560",
        "    bounce + U                         0.5024",
        NOTE,
    ]


def test_grading_the_dec26_pads_on_their_calibration(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(REPO)
    run(tmp_path, "slot4", "--grade", "data/2026-12-26", "pad_*_30hz_*.csv")
    assert capsys.readouterr().out.splitlines() == [
        "Uncertainty budget: slot4, calibration bb6f9564d9b1 (slot 4)",
        "Covers: power setting 0, 30 Hz IF bandwidth, 30+ minutes warm, connections by hand, no torque wrench",
        "Evidence: 2 warm thru checks (2026-12-26, 2026-12-27), 4 reconnection runs of pad_10db, a back-to-back pair and reflection sweeps of each pad, a cold and a warm thru check",
        "U = k u_c, k for 95.45% at the effective degrees of freedom; TUR = tolerance / U",
        "Verdicts on the corrected readings, guard band U (non-binary, ILAC-G8:09/2019):",
        "  pad_10db_30hz_run1_210602.csv (pad_10db): CONDITIONAL PASS: -0.056 dB at 675.013 MHz, U there 0.374 dB; bench script: FAIL",
        "  pad_10db_30hz_run2_210639.csv (pad_10db): CONDITIONAL PASS: -0.061 dB at 675.013 MHz, U there 0.374 dB; bench script: FAIL",
        "  pad_1db_30hz_run1_195515.csv (pad_1db): CONDITIONAL FAIL: -0.115 dB at 0.050 MHz, U there 0.051 dB; bench script: FAIL",
        "  pad_1db_30hz_run2_195848.csv (pad_1db): CONDITIONAL FAIL: -0.113 dB at 0.050 MHz, U there 0.051 dB; bench script: FAIL",
        "  pad_20db_30hz_run1_210944.csv (pad_20db): CONDITIONAL FAIL: +0.101 dB at 378.029 MHz, U there 0.074 dB; bench script: FAIL",
        "  pad_20db_30hz_run2_212120.csv (pad_20db): CONDITIONAL FAIL: +0.111 dB at 540.020 MHz, U there 0.092 dB; bench script: FAIL",
        "  pad_2db_30hz_run1_200529.csv (pad_2db): CONDITIONAL FAIL: -0.113 dB at 0.050 MHz, U there 0.050 dB; bench script: FAIL",
        "  pad_2db_30hz_run2_200558.csv (pad_2db): CONDITIONAL FAIL: -0.113 dB at 0.050 MHz, U there 0.050 dB; bench script: FAIL",
        "  pad_3db_30hz_run1_205750.csv (pad_3db): FAIL: -0.221 dB at 0.050 MHz, U there 0.050 dB; bench script: FAIL",
        "  pad_3db_30hz_run2_205824.csv (pad_3db): FAIL: -0.220 dB at 0.050 MHz, U there 0.050 dB; bench script: FAIL",
        "  pad_6db_30hz_run1_210037.csv (pad_6db): FAIL: -0.214 dB at 0.050 MHz, U there 0.050 dB; bench script: FAIL",
        "  pad_6db_30hz_run2_210237.csv (pad_6db): FAIL: -0.215 dB at 0.050 MHz, U there 0.050 dB; bench script: FAIL",
        NOTE,
    ]


def test_the_budget_follows_its_evidence(tmp_path, capsys):
    # Without the check taken minutes after calibrating, whose 819 MHz point read
    # -0.131 dB, slot 1's zero term above 676 MHz is far smaller.
    config = edited(
        '    "data/2026-12-28/thru_check_141300.csv",       # minutes after calibrating\n',
        "",
    )
    run(tmp_path, "slot1", config=config)
    out = capsys.readouterr().out.splitlines()
    assert out[2].startswith("Evidence: 1 warm thru check (2026-12-29), ")
    assert (
        "  pad_10db  0.076 dB (2.52) at 711.010 MHz       1.3:1   ±0.024 dB      "
        "0.203 dB at 684.012 MHz              0.49:1"
    ) in out


# ---------- what it refuses ----------


def test_an_unknown_station(tmp_path):
    assert refused(tmp_path, "slot9") == (
        "No station 'slot9' in uncertainty.toml: slot1, slot4"
    )


def test_a_warm_check_on_another_calibration(tmp_path):
    config = edited(
        '"data/2026-12-28/thru_check_141300.csv",       # minutes after calibrating',
        '"data/2026-12-27/thru_check_after_071031.csv",',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        "data/2026-12-27/thru_check_after_071031.csv wasn't taken on calibration "
        "3e90090552e7"
    )


def test_a_warm_check_that_failed(tmp_path):
    # Dec 28, 14:11: slot 1's first thru check, with the LOAD still on.
    config = edited(
        '"data/2026-12-28/thru_check_141300.csv",       # minutes after calibrating',
        '"data/2026-12-28/thru_check_141129.csv",',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        "data/2026-12-28/thru_check_141129.csv didn't pass its thru limits"
    )


def test_a_pair_at_another_if_bandwidth(tmp_path):
    config = edited(
        '"data/2026-12-26/pad_2db_30hz_run1_200529.csv",',
        '"data/2026-12-26/pad_2db_100hz_run1_082520.csv",',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        "data/2026-12-26/pad_2db_100hz_run1_082520.csv records if_bandwidth_hz 100, "
        "and the budget covers 30"
    )


def test_a_pair_of_another_pad(tmp_path):
    config = edited(
        '"data/2026-12-26/pad_1db_30hz_run1_195515.csv",',
        '"data/2026-12-26/pad_2db_30hz_run1_200529.csv",',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        "data/2026-12-26/pad_2db_30hz_run1_200529.csv isn't a sweep of pad_1db"
    )


def test_a_reflection_sweep_of_another_pad(tmp_path):
    # Nov 19 files have no part line, so the label decides: "pad_10db_run1"
    # doesn't start with "pad_1db_".
    config = edited(
        '"data/2026-11-19/pad_1db_padded_10db_run1_164540.csv",',
        '"data/2026-11-19/pad_10db_run1_123705.csv",',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        "data/2026-11-19/pad_10db_run1_123705.csv isn't a sweep of pad_1db"
    )


def test_reconnection_runs_need_their_pads_noise(tmp_path):
    config = edited('part = "pad_10db"', 'part = "pad_7db"')
    assert refused(tmp_path, "slot1", config=config) == (
        "[reconnection]'s part pad_7db needs a [parts.pad_7db] entry for its noise"
    )


def test_reconnection_runs_of_another_pad(tmp_path):
    config = edited('part = "pad_10db"', 'part = "pad_20db"')
    assert refused(tmp_path, "slot1", config=config) == (
        "data/2026-12-27/pad_10db_30hz_run2_070134.csv isn't a sweep of pad_20db"
    )


def test_the_warm_up_checks_must_share_a_calibration(tmp_path):
    config = edited(
        'cold = "data/2026-12-29/thru_check_cold_105720.csv"',
        'cold = "data/2026-12-27/thru_check_before_063658.csv"',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        "[warm_up]'s cold and warm checks must be on one calibration"
    )


def test_a_calibration_at_another_drive(tmp_path):
    # Slot 2's calibration, from Nov 19, was made at automatic power.
    config = edited(
        'calibration = "data/calibrations/nanovna_bb6f9564d9b1.csv"',
        'calibration = "data/calibrations/nanovna_0ae4dddd085c.csv"',
    )
    assert refused(tmp_path, "slot4", config=config) == (
        "data/calibrations/nanovna_0ae4dddd085c.csv was made at power auto, and the "
        "budget covers 0"
    )


def test_a_part_that_isnt_an_attenuator(tmp_path):
    config = CONFIG + "\n[parts.vlf120]\npair = []\nreflection = []\n"
    assert refused(tmp_path, "slot1", config=config) == (
        "vlf120 isn't an attenuator: the budget is for matched pads"
    )


def test_a_sweep_at_other_frequencies(tmp_path):
    sweep, metadata = load_sweep(REPO / "data/2026-12-29/thru_check_warm_113235.csv")
    # SIMULATED: the real check with every frequency moved up 1 Hz.
    shifted = SweepResult(sweep.frequency_hz + 1.0, sweep.s11, sweep.s21)
    path = tmp_path / "shifted.csv"
    save_sweep(path, shifted, {**metadata, "label": "SIMULATED frequencies moved 1 Hz"})
    config = edited(
        '"data/2026-12-29/thru_check_warm_113235.csv",\n]',
        f'"{path.as_posix()}",\n]',
    )
    assert refused(tmp_path, "slot1", config=config) == (
        f"{path.as_posix()} was swept at other frequencies than the calibration"
    )


def test_grading_sweeps_from_another_calibration(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    assert (
        refused(tmp_path, "slot1", "--grade", "data/2026-12-26", "pad_3db_30hz_*.csv")
        == "pad_3db_30hz_run1_205750.csv wasn't taken on calibration 3e90090552e7"
    )


def test_grading_with_nothing_to_grade(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    assert (
        refused(tmp_path, "slot4", "--grade", "data/2026-12-26", "pad_*_7hz_*.csv")
        == f"No files match 'pad_*_7hz_*.csv' in {Path('data/2026-12-26')}"
    )


def test_a_verdict_is_on_the_corrected_reading(tmp_path, capsys, monkeypatch):
    # The 10 dB pad's raw reading fails the bench script's limits (the bounce
    # puts it 0.13 dB heavy near 648 MHz); corrected, it's within U of passing.
    monkeypatch.chdir(REPO)
    run(tmp_path, "slot4", "--grade", "data/2026-12-26", "pad_10db_30hz_run2_*.csv")
    line = capsys.readouterr().out.splitlines()[5]
    assert line.startswith(
        "  pad_10db_30hz_run2_210639.csv (pad_10db): CONDITIONAL PASS"
    )
    assert line.endswith("bench script: FAIL")
