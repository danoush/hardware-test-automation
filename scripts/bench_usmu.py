"""Usage: python scripts/bench_usmu.py <label> <port> <start_v> <stop_v> <step_v> [--limit-ma MA] [--config FILE]

Sweeps the µSMU's output voltage from start to stop and saves every step's set
voltage, measured voltage and current in data/<date>/<label>_<HHMMSS>.csv,
with the µSMU's identity, the limits and the code version in the header.

    python scripts/bench_usmu.py open_iv COM9 0 1 0.1 --limit-ma 1

Limits come from config/usmu.toml: voltages outside its range are refused
before the port opens, no current limit above its cap is set, and a reading
over the cap stops the sweep with the output at 0 V and off. The hardware limit
isn't exact (it clamped a short at 1.371 mA when set to 1 mA, Dec 31), which is
why the cap is checked on every reading. Whatever happens, the output ends at
0 V and off, and the steps measured so far are saved.
"""

import argparse
import tomllib
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from core.iv_file import save_iv
from core.provenance import code_version
from core.source_meter import SourceMeter
from core.usmu import USMU, OverCurrentError

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "config" / "usmu.toml"
MAX_STEPS = 1000
LIMIT_KEYS = ("max_current_ma", "min_volts", "max_volts")


def read_limits(path: Path) -> dict[str, float]:
    """Read config/usmu.toml.

    Raises:
        SystemExit: if the file is missing or a limit isn't a number.
    """
    try:
        with path.open("rb") as file:
            config = tomllib.load(file)
    except FileNotFoundError:
        raise SystemExit(f"There's no config at {path}") from None
    for key in LIMIT_KEYS:
        value = config.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise SystemExit(f"{path.name}: {key} must be a number")
    return {key: float(config[key]) for key in LIMIT_KEYS}


def sweep_volts(start: float, stop: float, step: float) -> list[float]:
    """The voltages from start to stop, both included, `step` apart.

    Raises:
        SystemExit: if the step isn't above 0, doesn't fit a whole number of
            times into the span, or makes more than MAX_STEPS steps.
    """
    if step <= 0:
        raise SystemExit(f"The step must be above 0 V, not {step}")
    intervals = round(abs(stop - start) / step)
    if abs(intervals * step - abs(stop - start)) > 1e-9:
        raise SystemExit(
            f"A {step} V step doesn't fit a whole number of times from {start} to {stop} V"
        )
    if intervals + 1 > MAX_STEPS:
        raise SystemExit(f"{intervals + 1} steps is more than {MAX_STEPS}")
    direction = 1 if stop >= start else -1
    return [round(start + direction * i * step, 9) for i in range(intervals + 1)]


def main(
    argv: Sequence[str] | None = None,
    open_smu: Callable[..., SourceMeter] = USMU,
    repo_root: Path = REPO_ROOT,
) -> None:
    parser = argparse.ArgumentParser(description="Sweep the µSMU's output voltage.")
    parser.add_argument("label", help="names the saved file, e.g. open_iv")
    parser.add_argument("port", help="the µSMU's port, e.g. COM9")
    parser.add_argument("start_v", type=float)
    parser.add_argument("stop_v", type=float)
    parser.add_argument("step_v", type=float)
    parser.add_argument(
        "--limit-ma", type=float, default=1.0, help="hardware current limit (default 1)"
    )
    parser.add_argument("--config", type=Path, help="default: config/usmu.toml")
    args = parser.parse_args(argv)

    limits = read_limits(args.config or CONFIG_PATH)
    volts = sweep_volts(args.start_v, args.stop_v, args.step_v)
    outside = [v for v in volts if not limits["min_volts"] <= v <= limits["max_volts"]]
    if outside:
        raise SystemExit(
            f"{outside[0]:g} V is outside the {limits['min_volts']:g} to "
            f"{limits['max_volts']:g} V in the config"
        )
    if not 0 < args.limit_ma <= limits["max_current_ma"]:
        raise SystemExit(
            f"--limit-ma must be above 0 and at most the {limits['max_current_ma']:g} "
            f"mA cap in the config, not {args.limit_ma:g}"
        )

    started = datetime.now().astimezone()
    path = (
        repo_root
        / "data"
        / started.strftime("%Y-%m-%d")
        / f"{args.label}_{started.strftime('%H%M%S')}.csv"
    )
    smu = open_smu(
        args.port,
        max_current_ma=limits["max_current_ma"],
        min_volts=limits["min_volts"],
        max_volts=limits["max_volts"],
    )
    readings = []
    result = "complete"
    metadata = {
        "label": args.label,
        "time": started.isoformat(timespec="seconds"),
        "code_version": code_version(REPO_ROOT),
        "port": args.port,
        "current_limit_ma": f"{args.limit_ma:g}",
        "max_current_ma": f"{limits['max_current_ma']:g}",
        "min_volts": f"{limits['min_volts']:g}",
        "max_volts": f"{limits['max_volts']:g}",
    }
    smu.connect()
    try:
        metadata["identity"] = smu.identity
        print(f"{args.port}: {smu.identity}")
        smu.set_current_limit_ma(args.limit_ma)
        smu.enable()
        print(f"{'set V':>8}  {'V':>8}  {'mA':>12}")
        for set_volts in volts:
            reading = smu.measure_at(set_volts)
            readings.append(reading)
            print(
                f"{reading.set_volts:8.3f}  {reading.volts:8.3f}  {reading.amps * 1000:12.6f}"
            )
    except OverCurrentError as err:
        result = f"stopped: {err}"
    except BaseException as err:
        result = f"stopped: {type(err).__name__}: {err}"
        raise
    finally:
        smu.close()
        metadata["result"] = result.replace("\n", " ")
        save_iv(path, readings, metadata)
        print(f"Saved {len(readings)} steps to {path}")
    if result != "complete":
        raise SystemExit(result)


if __name__ == "__main__":
    main()
