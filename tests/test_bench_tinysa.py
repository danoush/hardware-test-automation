"""Tests for scripts/bench_tinysa.py, with a fake analyzer instead of hardware.

The fake's harmonic levels follow the Dec 9 bench session (NanoVNA at CW 200
or 600 MHz, through a 10 dB pad): -11.9, -47.5, -22.9 dBm for harmonics 1-3.
"""

import csv
from pathlib import Path

import numpy as np
import pytest

from core.scan_file import load_scan
from core.spectrum_analyzer import SpectrumAnalyzer, SpectrumScan
from scripts.bench_tinysa import REPO_ROOT, main

FLOOR_DBM = -95.0


class FakeCalibration:
    """A simulated calibration record with a fixed fingerprint."""

    fingerprint = "feedfacecafe"

    def metadata(self):
        return {"cal_fingerprint": self.fingerprint, "freq_corr_ppb": "0"}

    def to_text(self, extra):
        lines = [f"# {key}: {value}" for key, value in extra.items()]
        return "\n".join(lines + ["# simulated calibration"]) + "\n"


class FakeAnalyzer(SpectrumAnalyzer):
    """Returns a flat floor plus one line at the center of each scan window.

    Args:
        line_dbm: {harmonic: level} at the starting attenuation.
        fundamental_hz: Used to work out which harmonic a window is centered on.
        moves_db: {harmonic: dB} added to that line once the attenuation is
            raised, to imitate a line made inside the analyzer.
        fail_on_scan: Raise RuntimeError on this scan (1 = the first).
        missing_lines: {(attenuation in dB, harmonic)} scans that miss their
            line and return only the floor, like the 4th harmonic's 10 dB scan
            on Dec 17.
    """

    def __init__(
        self,
        line_dbm,
        fundamental_hz,
        moves_db=None,
        fail_on_scan=None,
        missing_lines=(),
    ):
        self.line_dbm = line_dbm
        self.fundamental_hz = fundamental_hz
        self.moves_db = moves_db or {}
        self.fail_on_scan = fail_on_scan
        self.missing_lines = set(missing_lines)
        self.attenuations = []  # every set_attenuation() value, in order
        self.external_gains = []  # every set_external_gain() value, in order
        self.scan_count = 0
        self.connected = False

    def connect(self):
        self.connected = True

    def close(self):
        self.connected = False

    def identify(self):
        return "FAKE ANALYZER, simulated"

    def set_attenuation(self, db):
        self.attenuations.append(db)

    def set_rbw(self, khz):
        pass

    def set_external_gain(self, db):
        self.external_gains.append(db)

    def calibration(self):
        return FakeCalibration()

    def scan(self, start_hz, stop_hz, points):
        self.scan_count += 1
        if self.scan_count == self.fail_on_scan:
            raise RuntimeError("simulated failure mid-run")
        frequency_hz = np.linspace(start_hz, stop_hz, points)
        harmonic = round((start_hz + stop_hz) / 2 / self.fundamental_hz)
        level = np.full(points, FLOOR_DBM)
        line = self.line_dbm[harmonic]
        if len(self.attenuations) > 1:  # after the attenuation was raised
            line += self.moves_db.get(harmonic, 0.0)
        if (self.attenuations[-1], harmonic) not in self.missing_lines:
            level[points // 2] = line
        return SpectrumScan(frequency_hz=frequency_hz, level_dbm=level)


def run(argv, fake, tmp_path):
    main(argv, open_analyzer=lambda port: fake, data_root=tmp_path)
    (run_folder,) = list(tmp_path.glob("20*/*"))  # data/<date>/<label>_<time>
    return run_folder


def test_saves_every_scan_and_reports_dbc(tmp_path, capsys):
    fake = FakeAnalyzer({1: -11.9, 2: -47.5, 3: -22.9}, fundamental_hz=200e6)
    run_folder = run(
        ["vna_cw600", "COM_TEST", "200", "--lna", "off", "--harmonics", "3"],
        fake,
        tmp_path,
    )

    assert sorted(p.name for p in run_folder.glob("h*.csv")) == [
        "h1_att10db.csv",
        "h2_att10db.csv",
        "h3_att10db.csv",
    ]
    scan, metadata = load_scan(run_folder / "h3_att10db.csv")
    assert metadata["harmonic"] == "3"
    assert metadata["start_hz"] == "599000000"
    assert metadata["stop_hz"] == "601000000"
    assert metadata["lna"].startswith("off")
    assert metadata["ext_gain_db"] == "0"
    assert metadata["cal_fingerprint"] == "feedfacecafe"
    assert scan.level_dbm.max() == -22.9
    assert fake.external_gains == [0.0]  # set on every run, even to 0
    cal_file = tmp_path / "calibrations" / "tinysa_feedfacecafe.csv"
    assert "# instrument: FAKE ANALYZER, simulated" in cal_file.read_text("utf-8")

    out = capsys.readouterr().out
    assert "-11.00" in out  # 3rd harmonic: -22.9 - (-11.9) dBc
    assert "-35.60" in out  # 2nd harmonic: -47.5 - (-11.9) dBc
    rows = list(csv.DictReader((run_folder / "summary.csv").open(encoding="utf-8")))
    assert [float(row["dbc"]) for row in rows] == pytest.approx([0.0, -35.6, -11.0])
    assert not fake.connected


def test_atten_check_flags_a_line_that_moves(tmp_path, capsys):
    fake = FakeAnalyzer(
        {1: -11.9, 2: -47.5, 3: -22.9},
        fundamental_hz=200e6,
        moves_db={2: -10.0},  # the 2nd harmonic drops 10 dB: made in the analyzer
    )
    run_folder = run(
        [
            "vna_cw600",
            "COM_TEST",
            "200",
            "--lna",
            "off",
            "--harmonics",
            "3",
            "--atten-check",
        ],
        fake,
        tmp_path,
    )
    assert fake.attenuations == [10, 20]
    assert len(list(run_folder.glob("h*_att20db.csv"))) == 3
    rows = list(csv.DictReader((run_folder / "summary.csv").open(encoding="utf-8")))
    assert [row["verdict"] for row in rows] == ["reference", "analyzer-made", "real"]
    assert "analyzer-made" in capsys.readouterr().out


def test_scans_taken_before_a_failure_are_already_saved(tmp_path):
    fake = FakeAnalyzer(
        {1: -11.9, 2: -47.5, 3: -22.9}, fundamental_hz=200e6, fail_on_scan=3
    )
    with pytest.raises(RuntimeError, match="simulated failure"):
        main(
            ["vna_cw600", "COM_TEST", "200", "--lna", "off", "--harmonics", "3"],
            open_analyzer=lambda port: fake,
            data_root=tmp_path,
        )
    saved = sorted(p.name for p in tmp_path.glob("*/*/*.csv"))
    assert saved == ["h1_att10db.csv", "h2_att10db.csv"]
    assert not fake.connected  # the with-block closed the connection


@pytest.mark.parametrize(
    "extra_args",
    [
        ["--atten-db", "25", "--atten-check"],  # 35 dB is beyond the tinySA's 31
        ["--harmonics", "0"],
        ["--span-mhz", "500"],  # the fundamental's window would start below 0 Hz
        ["--ext-gain-db", "150"],  # beyond the tinySA's +100 dB
    ],
)
def test_bad_arguments_stop_before_the_analyzer_opens(tmp_path, extra_args):
    def must_not_open(port):
        raise AssertionError("the analyzer was opened")

    with pytest.raises(SystemExit):
        main(
            ["vna_cw600", "COM_TEST", "200", "--lna", "off", *extra_args],
            open_analyzer=must_not_open,
            data_root=tmp_path,
        )
    assert not list(Path(tmp_path).iterdir())


def test_a_calibration_is_saved_once_and_recorded_in_every_run(tmp_path, capsys):
    argv = ["COM_TEST", "200", "--lna", "off", "--harmonics", "2"]
    main(
        ["run1", *argv],
        open_analyzer=lambda port: FakeAnalyzer(
            {1: -11.9, 2: -47.5}, fundamental_hz=200e6
        ),
        data_root=tmp_path,
    )
    assert "New calibration" in capsys.readouterr().out
    cal_file = tmp_path / "calibrations" / "tinysa_feedfacecafe.csv"
    first_text = cal_file.read_text(encoding="utf-8")

    main(
        ["run2", *argv],
        open_analyzer=lambda port: FakeAnalyzer(
            {1: -11.9, 2: -47.5}, fundamental_hz=200e6
        ),
        data_root=tmp_path,
    )
    out = capsys.readouterr().out
    assert "Calibration fingerprint: feedfacecafe" in out
    assert "New calibration" not in out
    assert cal_file.read_text(encoding="utf-8") == first_text  # not rewritten
    assert len(list((tmp_path / "calibrations").iterdir())) == 1
    for scan_file in tmp_path.glob("20*/run2_*/h*.csv"):
        assert load_scan(scan_file)[1]["cal_fingerprint"] == "feedfacecafe"


def test_ext_gain_db_is_sent_and_recorded(tmp_path):
    fake = FakeAnalyzer({1: -11.9}, fundamental_hz=200e6)
    run_folder = run(
        [
            "with_pad",
            "COM_TEST",
            "200",
            "--lna",
            "off",
            "--harmonics",
            "1",
            "--ext-gain-db",
            "-10",
        ],
        fake,
        tmp_path,
    )
    assert fake.external_gains == [-10.0]
    assert load_scan(run_folder / "h1_att10db.csv")[1]["ext_gain_db"] == "-10"


def test_each_scan_records_its_duration_and_a_slow_one_is_noted(
    tmp_path, capsys, monkeypatch
):
    clock = iter(range(0, 600, 6))  # every reading 6 s after the one before
    monkeypatch.setattr("scripts.bench_tinysa.perf_counter", lambda: next(clock))
    fake = FakeAnalyzer({1: -11.9, 2: -47.5}, fundamental_hz=200e6)
    run_folder = run(
        ["slow", "COM_TEST", "200", "--lna", "off", "--harmonics", "2"],
        fake,
        tmp_path,
    )
    assert load_scan(run_folder / "h2_att10db.csv")[1]["scan_seconds"] == "6.00"
    assert "Note: harmonic 2 at 10 dB took 6.0 s" in capsys.readouterr().out


def test_each_scan_records_the_code_version(tmp_path, monkeypatch):
    version = "13c8930 with uncommitted changes"  # made up
    asked_about = []

    def fake_code_version(root):
        asked_about.append(root)
        return version

    monkeypatch.setattr("scripts.bench_tinysa.code_version", fake_code_version)
    fake = FakeAnalyzer({1: -11.9, 2: -47.5}, fundamental_hz=200e6)
    run_folder = run(
        ["versioned", "COM_TEST", "200", "--lna", "off", "--harmonics", "2"],
        fake,
        tmp_path,
    )
    scan_files = sorted(run_folder.glob("h*_att*db.csv"))
    assert len(scan_files) == 2
    for path in scan_files:
        assert load_scan(path)[1]["code_version"] == version
    # Asked once per run, about the script's own repository: the scans went
    # to tmp_path, which isn't one.
    assert asked_about == [REPO_ROOT]


def test_a_quick_scan_gets_no_note(tmp_path, capsys, monkeypatch):
    clock = iter(range(0, 600, 1))  # 1 s per scan, under SLOW_SCAN_S
    monkeypatch.setattr("scripts.bench_tinysa.perf_counter", lambda: next(clock))
    fake = FakeAnalyzer({1: -11.9}, fundamental_hz=200e6)
    run_folder = run(
        ["quick", "COM_TEST", "200", "--lna", "off", "--harmonics", "1"],
        fake,
        tmp_path,
    )
    assert load_scan(run_folder / "h1_att10db.csv")[1]["scan_seconds"] == "1.00"
    assert "Note:" not in capsys.readouterr().out


ATTEN_CHECK_ARGS = ["vna_cw600", "COM_TEST", "200", "--lna", "off", "--atten-check"]


def test_a_line_missing_from_the_first_scan_is_reported_not_called_noise(
    tmp_path, capsys
):
    fake = FakeAnalyzer(
        {1: -11.4, 2: -45.1, 3: -21.0, 4: -44.6},
        fundamental_hz=200e6,
        missing_lines={(10, 4)},  # Dec 17: the 10 dB scan missed the 4th
    )
    run_folder = run([*ATTEN_CHECK_ARGS, "--harmonics", "4"], fake, tmp_path)
    rows = list(csv.DictReader((run_folder / "summary.csv").open(encoding="utf-8")))
    assert [row["verdict"] for row in rows] == [
        "reference",
        "real",
        "real",
        "scans disagree",
    ]
    assert [row["note"] == "" for row in rows] == [True, True, True, False]
    assert "can't reveal a line" in rows[3]["note"]
    out = capsys.readouterr().out
    assert "Harmonic 4: the scan with more attenuation shows a line" in out
    assert "re-run before using this harmonic" in out


def test_without_a_trustworthy_fundamental_no_harmonic_gets_a_verdict(tmp_path):
    fake = FakeAnalyzer(
        {1: -11.4, 2: -45.1, 3: -21.0},
        fundamental_hz=200e6,
        missing_lines={(20, 1)},  # the fundamental vanishes from its repeat
    )
    run_folder = run([*ATTEN_CHECK_ARGS, "--harmonics", "3"], fake, tmp_path)
    rows = list(csv.DictReader((run_folder / "summary.csv").open(encoding="utf-8")))
    assert [row["verdict"] for row in rows] == [
        "scans disagree",
        "no reference",
        "no reference",
    ]


# ---------- the port ----------


class OtherInstrument(FakeAnalyzer):
    """Refuses to connect, as the tinySA driver's identity check does with a
    NanoVNA on the port (its message, with our NanoVNA's "info")."""

    def __init__(self, port):
        super().__init__({}, fundamental_hz=200e6)
        self.port = port

    def connect(self):
        raise ConnectionError(
            f"{self.port} isn't a tinySA Ultra: 'info' starts with 'Board: NanoVNA-H'"
        )


def test_without_a_port_it_finds_the_tinysa_and_records_its_port(tmp_path, capsys):
    # The NanoVNA went in first and got COM3; the tinySA is on COM6.
    opened = []

    def open_analyzer(port):
        opened.append(port)
        if port == "COM3":
            return OtherInstrument(port)
        return FakeAnalyzer({1: -11.9, 2: -47.5}, fundamental_hz=200e6)

    main(
        ["vna_cw600", "200", "--lna", "off", "--harmonics", "2"],
        open_analyzer=open_analyzer,
        data_root=tmp_path,
        list_ports=lambda: ["COM3", "COM6"],
    )
    assert "Found the tinySA Ultra on COM6" in capsys.readouterr().out
    assert opened == ["COM3", "COM6", "COM6"]  # the search, then the run
    scan_files = sorted(tmp_path.glob("20*/vna_cw600_*/h*.csv"))
    assert [path.name for path in scan_files] == ["h1_att10db.csv", "h2_att10db.csv"]
    for scan_file in scan_files:
        assert load_scan(scan_file)[1]["port"] == "COM6"


def test_a_port_on_the_command_line_skips_the_search(tmp_path):
    def must_not_search():
        raise AssertionError("the ports were searched")

    main(
        ["vna_cw600", "COM_TEST", "200", "--lna", "off", "--harmonics", "1"],
        open_analyzer=lambda port: FakeAnalyzer({1: -11.9}, fundamental_hz=200e6),
        data_root=tmp_path,
        list_ports=must_not_search,
    )
    (scan_file,) = tmp_path.glob("20*/vna_cw600_*/h1_att10db.csv")
    assert load_scan(scan_file)[1]["port"] == "COM_TEST"
