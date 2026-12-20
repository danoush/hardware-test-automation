"""Plot the Nov 19 pad measurements for the README.

Usage: python scripts/plot_nov19.py [--out PATH]

One panel per Nooelec pad: the measured attenuation minus the pad's nominal
value across the sweep, with port 2 bare (slot 2) and with a 10 dB pad on
port 2 (slot 3), against the pads' +/-0.1 dB spec. Run 1 of each pair; the
sweeps and their notes are in data/2026-11-19.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from core.sweep_file import load_sweep

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data" / "2026-11-19"
OUT_PATH = REPO_ROOT / "docs" / "nov19_pad_errors.png"
PADS_DB = (1, 2, 3, 6, 10, 20)
# Setup name: (file pattern with {db} for the pad's value, legend label)
SETUPS = {
    "bare": ("pad_{db}db_run1_*.csv", "Port 2 bare (slot 2)"),
    "padded": ("pad_{db}db_padded_10db_run1_*.csv", "10 dB pad on port 2 (slot 3)"),
}
SPEC_DB = 0.1  # the pads' spec: nominal +/-0.1 dB
GRADED_TO_HZ = 676e6  # the top of the band the station grades

# Chart colors: categorical slots 1 and 2, then ink, grid and spec-band grays.
COLORS = {"bare": "#257de0", "padded": "#f47230"}
INK, SECONDARY_INK = "#191919", "#666666"
GRID, AXIS, SPEC_FILL = "#e7e7e7", "#c2c2c2", "#efefef"


def attenuation_errors(
    data_dir: Path, pattern: str
) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Measured minus nominal attenuation, in dB, for each pad `pattern` finds.

    Args:
        data_dir: The folder with the sweeps.
        pattern: A file pattern with {db} where the pad's value goes, e.g.
            "pad_{db}db_run1_*.csv".

    Returns:
        {pad in dB: (frequencies in Hz, error in dB)}. A negative error means
        the pad reads light: less loss than its nominal value. Pads with no
        file are left out (the 10 dB pad has no padded run: it was the pad on
        port 2).

    Raises:
        ValueError: if more than one file matches for a pad.
    """
    errors = {}
    for pad_db in PADS_DB:
        name = pattern.format(db=pad_db)
        paths = sorted(data_dir.glob(name))
        if len(paths) > 1:
            found = ", ".join(path.name for path in paths)
            raise ValueError(f"{len(paths)} files match {name}: {found}")
        if paths:
            sweep, _ = load_sweep(paths[0])
            loss_db = -20 * np.log10(np.abs(sweep.s21))
            errors[pad_db] = (sweep.frequency_hz, loss_db - pad_db)
    return errors


def plot(errors: dict[str, dict], out_path: Path) -> None:
    """Draw one panel per pad and save the figure as a PNG at `out_path`.

    Args:
        errors: {setup name from SETUPS: attenuation_errors() for it}.
        out_path: Where to write the PNG; its folder is created if needed.
    """
    import matplotlib

    matplotlib.use("Agg")  # draw to a file, no window
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(
        2, 3, figsize=(10.5, 6.2), dpi=150, sharex=True, sharey=True
    )
    for ax, pad_db in zip(axes.flat, PADS_DB, strict=True):
        ax.axhspan(-SPEC_DB, SPEC_DB, color=SPEC_FILL, zorder=0, lw=0)
        ax.axvline(GRADED_TO_HZ / 1e6, color=AXIS, lw=1, ls=(0, (3, 3)), zorder=1)
        ax.axhline(0, color=AXIS, lw=0.8, zorder=1)
        for setup in SETUPS:
            if pad_db in errors[setup]:
                frequency_hz, error_db = errors[setup][pad_db]
                ax.plot(
                    frequency_hz / 1e6,
                    error_db,
                    color=COLORS[setup],
                    lw=1.1,
                    zorder=3,
                    solid_capstyle="round",
                )
        title = f"{pad_db} dB pad"
        if pad_db not in errors["padded"]:
            title += " (bare only)"
        ax.set_title(title, loc="left", fontsize=11.5, color=INK, pad=6)
        ax.grid(axis="y", color=GRID, lw=0.6, zorder=0)
        ax.tick_params(colors=SECONDARY_INK, labelsize=9.5, length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(AXIS)

    first = axes.flat[0]
    first.set_xlim(0, 900)
    first.set_ylim(-0.9, 0.5)
    first.set_xticks([0, 300, 600, 900])
    first.text(12, SPEC_DB + 0.03, "spec ±0.1 dB", fontsize=9, color=SECONDARY_INK)
    first.text(
        GRADED_TO_HZ / 1e6 - 12,
        0.38,
        "graded\nto 676 MHz",
        fontsize=9,
        color=SECONDARY_INK,
        ha="right",
        va="top",
    )
    # Name the two lines where they sit far apart (6 dB pad, near 800 MHz).
    labeled = axes.flat[PADS_DB.index(6)]
    labeled.text(790, -0.07, "padded", fontsize=9.5, color=INK, ha="center")
    labeled.text(790, -0.74, "bare", fontsize=9.5, color=INK, ha="center", va="top")
    for ax in axes[1]:
        ax.set_xlabel("Frequency (MHz)", fontsize=10, color=SECONDARY_INK)
    for ax in axes[:, 0]:
        ax.set_ylabel("Measured − nominal (dB)", fontsize=10, color=SECONDARY_INK)

    handles = [
        plt.Line2D([], [], color=COLORS[setup], lw=2, label=label)
        for setup, (_, label) in SETUPS.items()
    ]
    fig.legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(0.06, 0.95),
        ncol=2,
        frameon=False,
        fontsize=10.5,
        labelcolor=INK,
        handlelength=1.6,
    )
    fig.suptitle(
        "Nooelec pads, Nov 19: measured minus nominal attenuation "
        "(below 0 = less loss than printed)",
        x=0.06,
        ha="left",
        fontsize=13,
        color=INK,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.925))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor="white")
    plt.close(fig)


def main(argv: Sequence[str] | None = None, data_dir: Path = DATA_DIR) -> None:
    parser = argparse.ArgumentParser(description="Plot the Nov 19 pad errors.")
    parser.add_argument(
        "--out", type=Path, default=OUT_PATH, help="where to save the PNG"
    )
    args = parser.parse_args(argv)
    errors = {
        setup: attenuation_errors(data_dir, pattern)
        for setup, (pattern, _) in SETUPS.items()
    }
    plot(errors, args.out)
    print(f"Saved the plot to {args.out}")


if __name__ == "__main__":
    main()
