"""Tests for scripts/thru_diagnose.py, on the real December thru checks. The config
is pinned here, a copy of config/signatures.toml as of Dec 31, so a new
reference or signature in the real one doesn't change these numbers; the
refusals edit copies of it."""

from pathlib import Path

import pytest

from scripts.thru_diagnose import main

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data"
CONFIG = """# Pinned copy of config/signatures.toml (Dec 31).
reference_mode = "ZEETK"
leave_out_hz = [819004500]

[thresholds]
cold = 0.3
mode = 0.5
max_standard_error = 0.1
left_over_db = 0.025

[warm_up]
measured = "a cold start: 15 s after switching on, minus 35 minutes later (Dec 29, slot 1, 30 Hz)"
check = "data/2026-12-29/thru_check_cold_105720.csv"
reference = ["data/2026-12-29/thru_check_warm_113235.csv"]

[modes.Si5351]
measured = "MODE Si5351 minus ZEETK, warm (Dec 30, slot 1, 30 Hz)"
check = "data/2026-12-30/mode_si5351_232748.csv"
reference = [
    "data/2026-12-30/mode_zeetk_before_232518.csv",
    "data/2026-12-30/mode_zeetk_after_232913.csv",
]

[modes.MS5351]
measured = "MODE MS5351 minus ZEETK, warm (Dec 30, slot 1, 30 Hz)"
check = "data/2026-12-30/mode_ms5351_232829.csv"
reference = [
    "data/2026-12-30/mode_zeetk_before_232518.csv",
    "data/2026-12-30/mode_zeetk_after_232913.csv",
]

[references]
"3e90090552e7" = "data/2026-12-30/fan_before_0_221753.csv"
"bb6f9564d9b1" = "data/2026-12-28/warmup_12_054920.csv"
"""
WARM_UP_ROW = "a cold start: 15 s after switching on, minus 35 minutes later (Dec 29, slot 1, 30 Hz)"
SI_ROW = "MODE Si5351 minus ZEETK, warm (Dec 30, slot 1, 30 Hz)"
MS_ROW = "MODE MS5351 minus ZEETK, warm (Dec 30, slot 1, 30 Hz)"


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "signatures.toml"
    path.write_text(CONFIG, encoding="utf-8")
    return path


def run(capsys, config, *args):
    main([*map(str, args), "--config", str(config)], repo_root=REPO)
    return capsys.readouterr().out.splitlines()


def test_the_wrong_mode_is_named_with_the_whole_fit(capsys, config):
    check = DATA / "2026-12-30" / "mode_si5351_232748.csv"
    assert run(capsys, config, check) == [
        f"Check:      {check}, 2026-12-30 23:27:48, 30 Hz",
        "Reference:  data/2026-12-30/fan_before_0_221753.csv, 2026-12-30 22:17:53, 30 Hz",
        "Calibration 3e90090552e7, power 0: 100 of 101 points fitted"
        " (left out: 819.0045 MHz)",
        "Change from the reference: 0.0143 dB rms",
        "",
        "signature     amplitude  std. error  measured as",
        f"warm-up           +0.10        0.00  {WARM_UP_ROW}",
        f"Si5351            +0.99        0.02  {SI_ROW}",
        f"MS5351            -0.06        0.05  {MS_ROW}",
        "flat offset     -0.0002 dB",
        "left over        0.0030 dB rms",
        "",
        "Looks like synthesizer MODE Si5351: amplitude 0.99, where 1 is that MODE"
        " and 0 is ZEETK. Set CONFIG > EXPERT SETTINGS > MORE > MODE back to ZEETK,"
        " then check again.",
    ]


def test_the_other_mode_is_named_too(capsys, config):
    lines = run(capsys, config, DATA / "2026-12-30" / "mode_ms5351_232829.csv")
    assert lines[6:9] == [
        f"warm-up           +0.10        0.00  {WARM_UP_ROW}",
        f"Si5351            -0.01        0.02  {SI_ROW}",
        f"MS5351            +0.94        0.05  {MS_ROW}",
    ]
    assert lines[-1].startswith("Looks like synthesizer MODE MS5351: amplitude 0.94,")


def test_a_cold_check_is_named_and_no_mode_is_judged(capsys, config):
    lines = run(capsys, config, DATA / "2026-12-30" / "thru_check_cold_204526.csv")
    assert lines[6] == f"warm-up           +1.03        0.01  {WARM_UP_ROW}"
    assert lines[11:] == [
        "",
        "Looks like a cold analyzer: 103% of a full cold start. Wait until it has"
        " been on 30 minutes, then check again.",
    ]


def test_a_cold_start_on_another_calibration_and_bandwidth(capsys, config):
    # Dec 28, slot 4 at 100 Hz, a second after switching on; the signature was
    # measured on slot 1 at 30 Hz the next day.
    check = DATA / "2026-12-28" / "warmup_00_044748.csv"
    lines = run(capsys, config, check)
    assert lines[:4] == [
        f"Check:      {check}, 2026-12-28 04:47:48, 100 Hz",
        "Reference:  data/2026-12-28/warmup_12_054920.csv, 2026-12-28 05:49:20, 100 Hz",
        "Calibration bb6f9564d9b1, power 0: 100 of 101 points fitted"
        " (left out: 819.0045 MHz)",
        "Change from the reference: 0.1252 dB rms",
    ]
    assert lines[6] == f"warm-up           +0.95        0.01  {WARM_UP_ROW}"
    assert lines[-1].startswith("Looks like a cold analyzer: 95% of a full cold start.")


def test_fifteen_minutes_after_switching_on_reads_warm(capsys, config):
    lines = run(capsys, config, DATA / "2026-12-28" / "warmup_03_050311.csv")
    assert lines[6] == f"warm-up           +0.03        0.01  {WARM_UP_ROW}"
    assert lines[-1] == (
        "No known cause: after a flat offset of -0.0016 dB, 0.0052 dB rms is left."
    )


@pytest.mark.parametrize(
    "check",
    [
        "2026-12-30/fan_after_9_224441.csv",  # 27 minutes after the reference
        "2026-12-30/fan_on_9_223322.csv",  # ten minutes of fan: 5% of a cold start
        "2026-12-30/mode_zeetk_after_232913.csv",  # 71 minutes after, back in ZEETK
        "2026-12-28/warmup_11_054413.csv",  # slot 4, 100 Hz, 57 minutes on
    ],
)
def test_warm_checks_name_nothing(capsys, config, check):
    assert run(capsys, config, DATA / check)[-1].startswith("No known cause: ")


def test_at_100_hz_ms5351_is_at_the_edge_of_what_can_be_judged(capsys, config):
    # Its standard error is 0.103 here, printed 0.10, so it's judged (and not
    # found); at 100 Hz it runs 0.08 to 0.15.
    lines = run(capsys, config, DATA / "2026-12-28" / "warmup_11_054413.csv")
    assert lines[8] == f"MS5351            -0.04        0.10  {MS_ROW}"


def test_1000_hz_is_too_noisy_to_judge_a_mode(capsys, config):
    check = DATA / "2026-12-25" / "thru_check_231306.csv"
    reference = DATA / "2026-12-25" / "thru_check_230158.csv"
    lines = run(capsys, config, check, "--reference", reference)
    assert lines[1] == f"Reference:  {reference}, 2026-12-25 23:01:58, 1000 Hz"
    assert lines[-2:] == [
        "Too noisy to judge MODE Si5351: its amplitude's standard error is 0.16, above 0.1.",
        "Too noisy to judge MODE MS5351: its amplitude's standard error is 0.35, above 0.1.",
    ]


def test_a_cold_reference_is_called_out(capsys, config):
    check = DATA / "2026-12-30" / "fan_before_0_221753.csv"
    reference = DATA / "2026-12-30" / "thru_check_cold_204526.csv"
    assert run(capsys, config, check, "--reference", reference)[-1] == (
        "The reference reads colder than this check, by 103% of a full cold start:"
        " it was probably taken before the analyzer had warmed up. Compare with a"
        " warm check instead."
    )


def test_the_thresholds_come_from_the_config(capsys, tmp_path):
    stricter = tmp_path / "signatures.toml"
    stricter.write_text(CONFIG.replace("mode = 0.5", "mode = 0.995"), encoding="utf-8")
    lines = run(capsys, stricter, DATA / "2026-12-30" / "mode_si5351_232748.csv")
    assert lines[-1] == (
        "No known cause: after a flat offset of -0.0002 dB, 0.0030 dB rms is left."
    )


@pytest.mark.parametrize(
    "args, message",
    [
        (
            ["2026-12-28/thru_check_141129.csv"],  # the LOAD was still on
            "{0} failed its grade: check that the thru alone is connected first."
            " Only passing checks are diagnosed.",
        ),
        (
            ["2026-12-27/pad_10db_30hz_run2_070134.csv"],
            "{0} isn't a graded thru check (part: pad_10db)",
        ),
        (
            ["2026-12-28/warmup_00_044748.csv", "2026-12-30/fan_before_0_221753.csv"],
            "{0} was measured on calibration bb6f9564d9b1 and {1} on 3e90090552e7: a"
            " change of calibration would look like a change in the analyzer",
        ),
        (
            ["2026-12-30/fan_before_0_221753.csv"],
            "The check and the reference are the same file",
        ),
        (
            ["2026-12-22/thru_check_073830.csv"],  # slot 2: no warm reference listed
            "The config lists no warm reference for calibration 0ae4dddd085c; give one"
            " with --reference",
        ),
        (
            ["2026-12-22/thru_check_073830.csv", "2026-12-22/thru_check_073441.csv"],
            "The warm-up signature was measured at power 0 and {0} at power auto: the"
            " changes haven't been measured at that drive",
        ),
        (
            ["2026-12-30/no_such_check.csv"],
            "There's no file {0}",
        ),
    ],
)
def test_refusals(capsys, config, args, message):
    paths = [DATA / arg for arg in args]
    argv = [paths[0]] + (["--reference", paths[1]] if len(paths) > 1 else [])
    with pytest.raises(SystemExit) as excinfo:
        run(capsys, config, *argv)
    assert str(excinfo.value) == message.format(*paths)


def edited(tmp_path, old, new):
    assert old in CONFIG
    path = tmp_path / "signatures.toml"
    path.write_text(CONFIG.replace(old, new, 1), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "old, new, message",
    [
        (
            "leave_out_hz = [819004500]",
            "leave_out_hz = [819000000]",
            "leave_out_hz 819000000 isn't one of the sweep's points",
        ),
        (
            "mode = 0.5",
            'mode = "0.5"',
            "signatures.toml: [thresholds] mode must be a number above 0",
        ),
        (
            "cold = 0.3",
            "cold = 0",
            "signatures.toml: [thresholds] cold must be a number above 0",
        ),
        (
            'check = "data/2026-12-30/mode_si5351_232748.csv"',
            'file = "data/2026-12-30/mode_si5351_232748.csv"',
            "signatures.toml: [modes.Si5351] needs measured (words), check (a file)"
            " and reference (a list of files)",
        ),
        (
            '"data/2026-12-30/mode_zeetk_after_232913.csv",\n]\n\n[modes.MS5351]',
            '"data/2026-12-28/warmup_12_054920.csv",\n]\n\n[modes.MS5351]',
            "The Si5351 signature's files are on 2 calibrations (3e90090552e7,"
            " bb6f9564d9b1); it has to be one",
        ),
        (
            'reference = ["data/2026-12-29/thru_check_warm_113235.csv"]',
            'reference = ["data/2026-12-22/thru_check_073441.csv"]',
            "The warm-up signature was measured at power auto and {check} at power 0:"
            " the changes haven't been measured at that drive",
        ),
        (
            'reference_mode = "ZEETK"',
            'reference_mode = ""',
            'signatures.toml: reference_mode must be the MODE\'s name, e.g. "ZEETK"',
        ),
    ],
)
def test_config_refusals(capsys, tmp_path, old, new, message):
    check = DATA / "2026-12-30" / "mode_si5351_232748.csv"
    with pytest.raises(SystemExit) as excinfo:
        run(capsys, edited(tmp_path, old, new), check)
    assert str(excinfo.value) == message.format(check=check)


def test_a_missing_config_is_named(capsys, tmp_path):
    missing = tmp_path / "nowhere.toml"
    with pytest.raises(SystemExit) as excinfo:
        run(capsys, missing, DATA / "2026-12-30" / "mode_si5351_232748.csv")
    assert str(excinfo.value) == f"There's no config at {missing}"


@pytest.mark.parametrize(
    "check, finding",
    [
        (
            "mode2_si5351_024639.csv",
            "Looks like synthesizer MODE Si5351: amplitude 0.77,",
        ),
        (
            "mode2_ms5351_024724.csv",
            "Looks like synthesizer MODE MS5351: amplitude 0.85,",
        ),
        (
            "mode2_zeetk_after_025104.csv",
            "No known cause: after a flat offset of -0.0027 dB,",
        ),
    ],
)
def test_the_mode_signatures_name_the_modes_on_another_night(
    capsys, config, check, finding
):
    # Dec 31, the held-out test: the Dec 30 signatures and reference, a new run.
    assert run(capsys, config, DATA / "2026-12-31" / check)[-1].startswith(finding)
