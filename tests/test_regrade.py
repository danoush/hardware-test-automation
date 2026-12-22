from pathlib import Path

import pytest

from scripts.regrade import main

data_dir = Path(__file__).resolve().parents[1] / "data" / "2026-11-19"


def test_regrades_thru_files_with_exact_output(capsys):

    main(["thru", str(data_dir), "thru_*.csv"])

    expected = "\n".join(
        [
            "thru_115311.csv  PASS  worst error +0.061 dB at 504.022 MHz",
            "thru_120355.csv  FAIL  worst error +97.135 dB at 63.047 MHz",
            "thru_120501.csv  PASS  worst error -0.069 dB at 315.033 MHz",
            "thru_124329.csv  PASS  worst error +0.090 dB at 315.033 MHz",
            "thru_125148.csv  PASS  worst error +0.033 dB at 540.020 MHz",
            "thru_130257.csv  PASS  worst error -0.057 dB at 315.033 MHz",
            "thru_slot0_130357.csv  FAIL  worst error -0.288 dB at 405.027 MHz",
            "thru_slot0_130448.csv  FAIL  worst error -0.287 dB at 405.027 MHz",
            "thru_slot2_173853.csv  PASS  worst error +0.045 dB at 486.023 MHz",
            "thru_slot3_173825.csv  FAIL  worst error -10.006 dB at 414.027 MHz",
            "6 PASS, 4 FAIL",
            "",
        ]
    )
    assert capsys.readouterr().out == expected

    main(["pad_3db", str(data_dir), "pad_3db_*.csv"])

    expected = "\n".join(
        [
            "pad_3db_padded_10db_run1_170211.csv  FAIL  worst error -0.215 dB at 0.050 MHz",
            "pad_3db_padded_10db_run2_171229.csv  FAIL  worst error -0.205 dB at 0.050 MHz",
            "pad_3db_run1_123117.csv  FAIL  worst error -0.359 dB at 549.019 MHz",
            "pad_3db_run2_123152.csv  FAIL  worst error -0.347 dB at 567.019 MHz",
            "0 PASS, 4 FAIL",
            "",
        ]
    )

    assert capsys.readouterr().out == expected


def test_faulty_inputs_raise():
    with pytest.raises(SystemExit) as exc_info:
        main(["thru", str(data_dir), "nothing_*.csv"])
    assert str(exc_info.value) == (f"No files match 'nothing_*.csv' in {data_dir}")
    with pytest.raises(ValueError, match="pad_7db is not found in part database"):
        main(["pad_7db", str(data_dir), "pad_*.csv"])


def test_regrades_filter_files_with_exact_output(capsys):
    # The Nov 19 VLF-120+ sweeps, graded against [filters.vlf120]. NOTES.md,
    # worked out separately that day: at most 0.75 dB of loss to 120 MHz and
    # at least 33.4 dB of rejection from 300 to 900 MHz.
    main(["vlf120", str(data_dir), "vlf120_*.csv"])

    expected = "\n".join(
        [
            "vlf120_run1_175300.csv  PASS  worst passband loss 0.749 dB at 117.043 MHz, worst stopband rejection 33.507 dB at 486.023 MHz",
            "vlf120_run2_175835.csv  PASS  worst passband loss 0.748 dB at 117.043 MHz, worst stopband rejection 33.429 dB at 495.022 MHz",
            "2 PASS, 0 FAIL",
            "",
        ]
    )
    assert capsys.readouterr().out == expected


def test_a_pad_graded_as_a_filter_fails(capsys):
    # A 20 dB pad has 20 dB of loss everywhere: far over the passband limit.
    main(["vlf120", str(data_dir), "pad_20db_run1_*.csv"])
    assert capsys.readouterr().out == (
        "pad_20db_run1_125448.csv  FAIL  worst passband loss 19.916 dB at 63.047 MHz, "
        "worst stopband rejection 19.248 dB at 900.000 MHz\n"
        "0 PASS, 1 FAIL\n"
    )


def test_an_unknown_part_lists_attenuators_and_filters():
    with pytest.raises(ValueError) as excinfo:
        main(["pad_7db", str(data_dir), "pad_*.csv"])
    assert str(excinfo.value).endswith("pad_20db\nthru\nvlf120")
