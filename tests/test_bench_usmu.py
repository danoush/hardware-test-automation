"""Tests for scripts/bench_usmu.py, with the µSMU driver on the captured
replies (tests/test_usmu.py's fake port)."""

from pathlib import Path

import pytest
from test_usmu import OPEN, SHORT, FakeUSMUPort

from core.iv_file import load_iv
from core.usmu import USMU
from scripts.bench_usmu import main

CONFIG = """max_current_ma = 5.0
min_volts = 0.0
max_volts = 2.5
"""


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "usmu.toml"
    path.write_text(CONFIG, encoding="utf-8")
    return path


def run(tmp_path, config, replies, *args):
    port = FakeUSMUPort(replies)

    def open_smu(name, **caps):
        return USMU(
            name, serial_factory=lambda *a, **k: port, sleep=lambda s: None, **caps
        )

    main([*args, "--config", str(config)], open_smu=open_smu, repo_root=tmp_path)
    return port


def saved(tmp_path):
    files = sorted((tmp_path / "data").glob("*/*.csv"))
    assert len(files) == 1, files
    return files[0], *load_iv(files[0])


def test_a_sweep_is_printed_and_saved_with_its_record(tmp_path, config, capsys):
    port = run(
        tmp_path, config, OPEN, "open_iv", "COM9", "0", "1", "0.5", "--limit-ma", "1"
    )
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "COM9: uSMU version 1.0 ID:1857522565"
    assert out[2:5] == [
        "   0.000    -0.009      0.000014",
        "   0.500     0.493     -0.000034",
        "   1.000     0.991     -0.000034",
    ]
    path, readings, metadata = saved(tmp_path)
    assert path.name.startswith("open_iv_")
    assert out[5] == f"Saved 3 steps to {path}"
    assert [r.volts for r in readings] == [-0.009, 0.493, 0.991]
    assert {
        k: metadata[k] for k in ("port", "current_limit_ma", "max_current_ma", "result")
    } == {
        "port": "COM9",
        "current_limit_ma": "1",
        "max_current_ma": "5",
        "result": "complete",
    }
    assert metadata["identity"] == "uSMU version 1.0 ID:1857522565"
    assert port.written[-2:] == [b"CH1:VOL 0\n", b"CH1:DIS\n"]


def test_a_reading_over_the_cap_stops_saves_what_was_measured_and_fails(
    tmp_path, capsys
):
    strict = tmp_path / "strict.toml"
    strict.write_text(CONFIG.replace("5.0", "1.2"), encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        run(
            tmp_path,
            strict,
            SHORT,
            "short_iv",
            "COM9",
            "0.5",
            "1",
            "0.5",
            "--limit-ma",
            "1",
        )
    assert str(excinfo.value).startswith(
        "stopped: 1.371 mA at 0.5 V is over the 1.2 mA cap"
    )
    _, readings, metadata = saved(tmp_path)
    assert readings == []
    assert metadata["result"].startswith("stopped: 1.371 mA at 0.5 V")


@pytest.mark.parametrize(
    "args, message",
    [
        (["x", "COM9", "0", "3", "0.5"], "3 V is outside the 0 to 2.5 V in the config"),
        (
            ["x", "COM9", "-0.5", "1", "0.5"],
            "-0.5 V is outside the 0 to 2.5 V in the config",
        ),
        (
            ["x", "COM9", "0", "1", "0.3"],
            "A 0.3 V step doesn't fit a whole number of times",
        ),
        (["x", "COM9", "0", "1", "0"], "The step must be above 0 V"),
        (
            ["x", "COM9", "0", "1", "0.5", "--limit-ma", "6"],
            "--limit-ma must be above 0 and at most the 5 mA cap",
        ),
    ],
)
def test_bad_sweeps_are_refused_before_the_port_opens(tmp_path, config, args, message):
    def never(*a, **k):
        raise AssertionError("the port was opened")

    with pytest.raises(SystemExit) as excinfo:
        main([*args, "--config", str(config)], open_smu=never, repo_root=tmp_path)
    assert str(excinfo.value).startswith(message)
    assert not (tmp_path / "data").exists()


def test_a_sweep_can_run_downward(tmp_path, config, capsys):
    run(tmp_path, config, OPEN, "down_iv", "COM9", "1", "0", "0.5")
    _, readings, _ = saved(tmp_path)
    assert [r.set_volts for r in readings] == [1.0, 0.5, 0.0]


def test_the_repo_config_keeps_the_laser_safe_defaults():
    # The real config: no negative voltage, and a cap well under the µSMU's 50 mA.
    from scripts.bench_usmu import CONFIG_PATH, read_limits

    limits = read_limits(CONFIG_PATH)
    assert limits["min_volts"] == 0.0
    assert 0 < limits["max_current_ma"] <= 5.0
    assert limits["max_volts"] <= 2.5
    assert Path(CONFIG_PATH).name == "usmu.toml"
