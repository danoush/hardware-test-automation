"""Measure an attenuator's loss at DC through the OWON multimeter.

Usage: python scripts/pad_dc_check.py <part> [--meter COM4]

The meter reads resistance through a lead to a spare SMA barrel. The script
waits for Enter before each of three readings:

    1. the SHORT on the barrel, nothing else: the leads' own resistance;
    2. the pad on the barrel, its far end open;
    3. the SHORT on the pad's far end.

It subtracts the leads from both pad readings and gives the pad's loss and
impedance at DC (analytics/pad_dc.py), against the part's nominal in
config/limits.toml, then saves a record to data/<date>/dc_<part>_<time>.txt.
Each reading is three readings half a second apart that must agree within
0.05 ohms (steady_resistance_ohm in core/multimeter.py), and the meter must be
on resistance.

It refuses to judge readings that can't be a 50 ohm attenuator: leads above
1 ohm (a bad contact), a shorted reading not below the open one (no pad, or
the SHORT missing), or an impedance outside 40 to 60 ohms. It's most precise
for the small pads: 0.01 ohm moves the 3 dB pad's result by about 0.001 dB and
the 20 dB pad's by about 0.02 dB.

main() takes the meter, the prompt, the reading function and the folders as
arguments, so tests/test_pad_dc_check.py can run it without a meter.
"""

import argparse
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from analytics.limits import LIMITS_PATH, AttenuatorLimits, load_limits, part_limits
from analytics.pad_dc import dc_attenuation_db, dc_impedance_ohm
from core.multimeter import Multimeter, steady_resistance_ohm
from core.owon_xdm1041 import OwonXDM1041, visa_resource
from core.provenance import code_version

REPO_ROOT = Path(__file__).resolve().parents[1]
MAX_LEADS_OHM = 1.0  # the lead and barrel read about 0.1-0.3 ohms with a good contact
IMPEDANCE_RANGE_OHM = (40.0, 60.0)  # a 50 ohm pad within VSWR 1.2 and then some

STEPS = (
    (
        "leads",
        "Screw the SHORT onto the barrel on the lead, nothing else, then press Enter: ",
    ),
    ("open", "Put the pad on the barrel with its far end open, then press Enter: "),
    ("short", "Screw the SHORT onto the pad's far end, then press Enter: "),
)


def save_record(path: Path, record: dict[str, str]) -> None:
    """Write `record` as "# key: value" lines; never overwrites a file."""
    for key, value in record.items():
        if ": " in key or "\n" in key or "\n" in value:
            raise ValueError(f"Can't save {key!r}: {value!r} as one header line")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        for key, value in record.items():
            f.write(f"# {key}: {value}\n")


def main(
    argv: Sequence[str] | None = None,
    open_meter: Callable[[str], Multimeter] = OwonXDM1041,
    ask: Callable[[str], str] = input,
    read: Callable[[Multimeter], list[float]] = steady_resistance_ohm,
    repo_root: Path = REPO_ROOT,
    limits_path: Path = LIMITS_PATH,
) -> None:
    parser = argparse.ArgumentParser(description="An attenuator's loss at DC.")
    parser.add_argument(
        "part", help="an attenuator in config/limits.toml, e.g. pad_3db"
    )
    parser.add_argument(
        "--meter",
        default="COM4",
        help="the OWON's port, COM4 or ASRL4::INSTR (default COM4)",
    )
    args = parser.parse_args(argv)

    try:
        resource = visa_resource(args.meter)
        limits = part_limits(load_limits(limits_path), args.part)
    except ValueError as err:
        raise SystemExit(str(err)) from None
    if not isinstance(limits, AttenuatorLimits) or limits.nominal_db <= 0:
        raise SystemExit(f"{args.part} isn't an attenuator with loss to check at DC.")

    started = datetime.now().astimezone()
    meter = open_meter(resource)
    meter.connect()
    readings = {}
    try:
        identity = meter.identify()
        for name, prompt in STEPS:
            ask(prompt)
            try:
                readings[name] = read(meter)
            except ValueError as err:
                raise SystemExit(f"The {name} reading: {err}") from None
            print(f"{name}: {', '.join(f'{r:.3f}' for r in readings[name])} ohms")
    finally:
        meter.close()

    mean = {name: sum(values) / len(values) for name, values in readings.items()}
    if mean["leads"] > MAX_LEADS_OHM:
        raise SystemExit(
            f"The leads read {mean['leads']:.3f} ohms, over {MAX_LEADS_OHM:g}: "
            "re-seat the connections and start again."
        )
    r_open = mean["open"] - mean["leads"]
    r_short = mean["short"] - mean["leads"]
    try:
        loss_db = dc_attenuation_db(r_open, r_short)
        impedance_ohm = dc_impedance_ohm(r_open, r_short)
    except ValueError as err:
        raise SystemExit(
            f"{err}: is the pad on, and the SHORT on its far end?"
        ) from None
    low, high = IMPEDANCE_RANGE_OHM
    if not low <= impedance_ohm <= high:
        raise SystemExit(
            f"These readings give {impedance_ohm:.1f} ohms, not a 50 ohm pad "
            f"(open {r_open:.3f}, shorted {r_short:.3f} ohms after the leads): "
            "check the connections and start again."
        )

    error_db = loss_db - limits.nominal_db
    within = abs(error_db) <= limits.tolerance_db
    print(f"Leads: {mean['leads']:.3f} ohms, subtracted from both")
    print(f"Far end open: {r_open:.3f} ohms; shorted: {r_short:.3f} ohms")
    print(
        f"{args.part} at DC: {loss_db:.3f} dB (nominal {limits.nominal_db:g}, "
        f"{error_db:+.3f} dB), impedance {impedance_ohm:.2f} ohms"
    )
    print(
        f"Within ±{limits.tolerance_db:g} dB of nominal at DC: {'yes' if within else 'no'}"
    )

    path = (
        repo_root
        / "data"
        / started.strftime("%Y-%m-%d")
        / f"dc_{args.part}_{started.strftime('%H%M%S')}.txt"
    )
    save_record(
        path,
        {
            "part": args.part,
            "time": started.isoformat(timespec="seconds"),
            "code_version": code_version(REPO_ROOT),
            "meter": identity,
            "meter_resource": resource,
            "nominal_db": f"{limits.nominal_db:g}",
            "tolerance_db": f"{limits.tolerance_db:g}",
            "leads_readings_ohm": " ".join(repr(r) for r in readings["leads"]),
            "open_readings_ohm": " ".join(repr(r) for r in readings["open"]),
            "short_readings_ohm": " ".join(repr(r) for r in readings["short"]),
            "open_ohm": f"{r_open:.4f}",
            "short_ohm": f"{r_short:.4f}",
            "attenuation_db": f"{loss_db:.4f}",
            "impedance_ohm": f"{impedance_ohm:.3f}",
        },
    )
    print(f"Saved to {path}")


if __name__ == "__main__":
    main()
