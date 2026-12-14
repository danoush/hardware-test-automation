"""Save spectrum scans to CSV files and read them back.

The same layout as core/sweep_file.py: metadata comment lines first
("# key: value"), then a comment line naming the columns, then one row per
frequency point at full precision:

    # label: vna_cw600
    # attenuation_db: 10
    # frequency_hz,level_dbm
    1.990000000000000000e+08,-9.687500000000000000e+01

Saved files are measurement evidence, so save_scan never overwrites one.
"""

from pathlib import Path

import numpy as np

from core.spectrum_analyzer import SpectrumScan

COLUMNS = ("frequency_hz", "level_dbm")


def save_scan(path: Path, scan: SpectrumScan, metadata: dict[str, str]) -> None:
    """Write one scan and its metadata to a new CSV file.

    Creates any missing parent folders.

    Args:
        path: The file to create.
        scan: The scan to save.
        metadata: Short facts about the measurement, e.g.
            {"harmonic": "3", "attenuation_db": "10"}. Keys must not contain
            ": ". Values may.

    Raises:
        FileExistsError: if `path` already exists. The old file is left
            untouched.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.column_stack((scan.frequency_hz, scan.level_dbm))
    with path.open("x", encoding="utf-8") as file:
        for key, value in metadata.items():
            file.write(f"# {key}: {value}\n")
        np.savetxt(file, data, delimiter=",", header=",".join(COLUMNS), fmt="%.18e")


def load_scan(path: Path) -> tuple[SpectrumScan, dict[str, str]]:
    """Read a file written by save_scan.

    Returns:
        The scan and the metadata dict.

    Raises:
        ValueError: if the data rows don't have exactly two columns.
    """
    metadata: dict[str, str] = {}
    with path.open(encoding="utf-8") as file:
        for line in file:
            if not line.startswith("# "):
                continue
            comment = line[2:].rstrip("\r\n")
            if ": " in comment:
                key, value = comment.split(": ", 1)
                metadata[key] = value
            else:
                break  # the column-names line ends the metadata

    data = np.loadtxt(path, delimiter=",", comments="#", ndmin=2)
    if data.shape[1] != len(COLUMNS):
        raise ValueError(f"Expected {len(COLUMNS)} columns, found {data.shape[1]}")
    return SpectrumScan(frequency_hz=data[:, 0], level_dbm=data[:, 1]), metadata
