"""Save and load a voltage sweep from a source-measure unit as CSV.

The layout matches the sweep and scan files: "# key: value" metadata lines,
a header line, then one row per step (set volts, measured volts, amps).
"""

from pathlib import Path

import numpy as np

from core.source_meter import SourceReading

COLUMNS = ("set_volts", "volts", "amps")


def save_iv(
    path: Path, readings: list[SourceReading], metadata: dict[str, str]
) -> None:
    """Write the readings and their metadata to a new CSV file.

    Creates any missing parent folders. An empty list writes the metadata and
    the header only (a run stopped before its first step).

    Raises:
        FileExistsError: if `path` already exists; it is left untouched.
        ValueError: if a metadata key contains ": " or a newline.
    """
    for key, value in metadata.items():
        if ": " in key or "\n" in key or "\n" in str(value):
            raise ValueError(f"Metadata can't hold {key!r}: {value!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = np.array(
        [(r.set_volts, r.volts, r.amps) for r in readings], dtype=float
    ).reshape(-1, len(COLUMNS))
    with path.open("x", encoding="utf-8") as file:
        for key, value in metadata.items():
            file.write(f"# {key}: {value}\n")
        np.savetxt(file, rows, delimiter=",", header=",".join(COLUMNS), fmt="%.18e")


def load_iv(path: Path) -> tuple[list[SourceReading], dict[str, str]]:
    """Read a file written by save_iv.

    Raises:
        ValueError: if the column header isn't the one save_iv writes.
    """
    metadata: dict[str, str] = {}
    rows = []
    header_seen = False
    with path.open(encoding="utf-8") as file:
        for line in file:
            line = line.rstrip("\n")
            if line.startswith("# ") and not header_seen:
                text = line[2:]
                if text == ",".join(COLUMNS):
                    header_seen = True
                    continue
                key, _, value = text.partition(": ")
                metadata[key] = value
            elif line:
                rows.append([float(part) for part in line.split(",")])
    if not header_seen:
        raise ValueError(f"{path} has no {','.join(COLUMNS)} header")
    return [SourceReading(*row) for row in rows], metadata
