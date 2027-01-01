"""Run a NanoVNA sweep and save its raw data and measurement metadata.

Usage: python scripts/bench_nanovna.py <label> <slot> [part] [--port COM6]
           [--ifbw 30] [--probe COM4]

The part, if given, can be an attenuator (e.g. thru) or a filter (e.g.
vlf120) from config/limits.toml. Each sweep's file records how it was made:
the slot, the calibration's fingerprint and settings, the battery voltage, the
code version and, with a part, the limits it was graded against. The sweep is saved even if
grading fails.

The recalled slot must hold the calibration config/calibrations.toml expects
for it, or nothing is measured: the status flags can't tell calibrations apart.
On a slot with a new or changed calibration, or one the config marks
verified = false (the factory calibration in slot 0), only the verification
part (the thru) is measured, to vet it; if it passes, the script prints the
entry to add.

Without --port, the script finds the NanoVNA-H itself: it asks every port with
the NanoVNA's and tinySA's shared USB ID for "info" (core/serial_shell.py's
find_port), so it doesn't matter which one Windows gave COM3. With --port, it
uses that port, and the driver still refuses anything there that isn't a
NanoVNA-H.

With --probe, the OWON multimeter on that port reads a PT100 probe taped to
the analyzer: right before the sweep it takes three readings half a second
apart, which must agree within 0.05 ohms (about 0.13 °C), and the file
records them and their mean. The meter must be on resistance. The file keeps
ohms, as measured; analysis turns them into °C (analytics/temperature.py).

main() takes the analyzer, the meter and the repo folder as arguments, so
tests/test_bench_nanovna.py can run it against replies captured from ours.
"""

import argparse
import dataclasses
import re
from collections.abc import Callable, Sequence
from contextlib import closing, nullcontext
from datetime import datetime
from pathlib import Path
from time import perf_counter

import numpy as np

from analytics.grading import grade_part
from analytics.limits import AttenuatorLimits, FilterLimits, load_limits, part_limits
from analytics.temperature import pt100_celsius
from core.calibration import (
    CalibrationConfig,
    load_calibration_config,
    save_calibration,
)
from core.multimeter import Multimeter, steady_resistance_ohm
from core.nanovna import (
    MENU_IF_BANDWIDTHS,
    NanoVNA,
    calibration_advice,
    missing_cal_flags,
    sweep_timeout_s,
)
from core.owon_xdm1041 import OwonXDM1041
from core.provenance import code_version, config_fingerprint
from core.serial_shell import find_port, shell_ports
from core.sweep_file import save_sweep

REPO_ROOT = Path(__file__).resolve().parents[1]
# The sweep, which must land on the calibration's own frequency points.
START_HZ, STOP_HZ, POINTS = 50e3, 900e6, 101


def probe_resource(text: str) -> str:
    """The PyVISA name for the meter's port: "COM4" becomes "ASRL4::INSTR"
    (what PyVISA calls our OWON's COM4); a name with "::" is kept as given."""
    match = re.fullmatch(r"COM(\d+)", text, flags=re.IGNORECASE)
    if match:
        return f"ASRL{match[1]}::INSTR"
    if "::" in text:
        return text
    raise argparse.ArgumentTypeError(
        f"{text!r} isn't a port: give it as COM4 or ASRL4::INSTR"
    )


def limits_metadata(limits: AttenuatorLimits | FilterLimits) -> dict[str, str]:
    """The limits as header lines, named like their fields in limits.toml:
    dB values as written (0, 0.15), bands as "low to high" in whole hertz."""
    metadata = {}
    for field in dataclasses.fields(limits):
        value = getattr(limits, field.name)
        if isinstance(value, tuple):
            metadata[field.name] = f"{value[0]:.0f} to {value[1]:.0f}"
        else:
            metadata[field.name] = f"{value:g}"
    return metadata


def calibration_check(
    slot: int, fingerprint: str, part: str | None, cal_config: CalibrationConfig
) -> str:
    """Decide whether the calibration in `slot` may be used to measure `part`.

    Returns:
        What the sweep's file records as cal_check: "expected" when the
        fingerprint matches the slot's entry in config/calibrations.toml.
        When `part` is the verification part, which may be measured to vet
        the calibration, also "new" (the slot has no entry), "changed" (it
        holds something else) or "unverified" (it holds its entry's
        calibration, which the entry marks verified = false).

    Raises:
        SystemExit: for any other part, or no part, on a calibration that
            isn't the slot's expected one or is marked unverified. Nothing has
            been measured yet.
    """
    expected = cal_config.slots.get(slot)
    verify = cal_config.verification_part
    if expected is not None and fingerprint == expected.fingerprint:
        if expected.verified:
            return "expected"
        if part == verify:
            return "unverified"
        raise SystemExit(
            f"Refusing to measure: slot {slot} holds its listed calibration "
            f"{fingerprint} ({expected.note}), but config/calibrations.toml marks it "
            f"verified = false, so only the {verify} may be measured on it"
        )
    if expected is None:
        status = "new"
        problem = f"slot {slot} has no entry in config/calibrations.toml"
    else:
        status = "changed"
        problem = (
            f"config/calibrations.toml expects {expected.fingerprint} ({expected.note})"
        )
    if part == verify:
        return status
    raise SystemExit(
        f"Refusing to measure: slot {slot} holds calibration {fingerprint}, but "
        f"{problem}. If you recalibrated it, check the {verify} first: "
        f"python scripts/bench_nanovna.py {verify}_check {slot} {verify}"
    )


def vetting_advice(
    slot: int, fingerprint: str, cal_check: str, part: str, passed: bool
) -> str:
    """What to do after the verification part was measured on a new, changed
    or unverified calibration: record it if the part passed. If it failed,
    the setup comes first: a standard or pad left in the path fails it too
    (the 10 dB pad on Dec 23, the LOAD on Dec 28), and recalibrating wouldn't
    fix that."""
    if not passed:
        return (
            f"The {part} failed on slot {slot}'s {cal_check} calibration. Check "
            f"that the {part} alone is connected, with no standard or pad left in "
            "the path, and run the check again; if it still fails, recalibrate "
            "the slot, then check it again."
        )
    replacing = f", in place of slot {slot}'s entry" if cal_check != "new" else ""
    return (
        f"The {part} passed on slot {slot}'s {cal_check} calibration. To measure "
        f"other parts on it, put this in config/calibrations.toml{replacing}:\n\n"
        f"[nanovna.slots.{slot}]\n"
        f'fingerprint = "{fingerprint}"\n'
        'note = "what it is: where the reference plane is, the band, the date"'
    )


def main(
    argv: Sequence[str] | None = None,
    open_vna: Callable[[str], NanoVNA] = NanoVNA,
    repo_root: Path = REPO_ROOT,
    list_ports: Callable[[], list[str]] = shell_ports,
    open_meter: Callable[[str], Multimeter] = OwonXDM1041,
) -> None:
    """Run one sweep. Tests pass in a fake NanoVNA, a temporary folder, the
    ports to search and a fake meter."""
    parser = argparse.ArgumentParser(description="Run NanoVNA bench sweep.")
    parser.add_argument("label", help="Test or measurement name (e.g., thru_check)")
    parser.add_argument(
        "slot",
        type=int,
        choices=range(5),
        metavar="slot",
        help="Saved calibration/recall slot number (0-4)",
    )
    parser.add_argument(
        "part",
        nargs="?",
        default=None,
        help="Optional part from config/limits.toml (e.g., thru or vlf120)",
    )
    parser.add_argument(
        "--port",
        default=None,
        help="Serial port, e.g. COM6 (default: find the NanoVNA-H by asking "
        "each NanoVNA/tinySA USB port for 'info')",
    )
    parser.add_argument(
        "--ifbw",
        type=int,
        choices=MENU_IF_BANDWIDTHS,
        default=None,
        metavar="HZ",
        help="Set the IF bandwidth first to one of the analyzer menu's "
        "(4000, 2000, 1000, 333, 100 or 30 Hz), at the index the menu uses "
        "(default: leave it as set). It stays set afterwards: recall doesn't "
        "change it.",
    )
    parser.add_argument(
        "--probe",
        type=probe_resource,
        default=None,
        metavar="PORT",
        help="The OWON multimeter's port, e.g. COM4, when it reads a PT100 probe "
        "on the analyzer: the probe's resistance is read right before the sweep "
        "and recorded. The meter must be on resistance.",
    )
    args = parser.parse_args(argv)
    label = args.label
    slot = args.slot
    part = args.part  # None when no part is given

    config = None
    limits = None

    # Config problems stop the run here, before the port opens.
    cal_config = load_calibration_config()
    if part is not None:
        config = load_limits()
        limits = part_limits(config, part)

    port = args.port
    if port is None:
        port = find_port(open_vna, list_ports(), "NanoVNA-H")
        print(f"Found the NanoVNA-H on {port}")

    meter = None
    if args.probe is not None:
        # Connected before the analyzer is opened for the run, so a meter that
        # isn't there stops it before the recall.
        meter = open_meter(args.probe)
        meter.connect()
    probe_context = closing(meter) if meter is not None else nullcontext()

    wrap_up = []  # printed at the end, even after an error
    with probe_context, open_vna(port) as vna:
        try:
            recall_reply = vna._query(f"recall {slot}")
            if recall_reply:
                raise SystemExit(
                    f"Could not recall calibration slot {slot!r}: {recall_reply}"
                )

            firmware_version = vna.identify()
            print(firmware_version)
            if args.ifbw is not None:
                vna.set_if_bandwidth(args.ifbw)
                print(f"IF bandwidth set to {args.ifbw} Hz")

            cal_status = vna._query("cal")
            missing_cals = missing_cal_flags(cal_status)
            if missing_cals:
                raise SystemExit(
                    f"Missing calibration flags: {', '.join(sorted(missing_cals))}; "
                    f"raw calibration status: {cal_status!r}. "
                    + calibration_advice(cal_status)
                )

            # The flags can't tell calibrations apart (the factory one sets all
            # six too), so record the calibration itself, and refuse settings
            # that would shift the data without any warning.
            calibration = vna.calibration()
            problems = calibration.setting_problems()
            if problems:
                raise SystemExit("Refusing to measure: " + "; ".join(problems) + ".")
            planned_hz = np.linspace(START_HZ, STOP_HZ, POINTS)
            if len(calibration.frequency_hz) != POINTS or not np.allclose(
                calibration.frequency_hz, planned_hz, rtol=0, atol=1.0
            ):
                raise SystemExit(
                    f"Slot {slot} was calibrated at other frequencies "
                    f"({calibration.frequency_hz[0]:.0f} to "
                    f"{calibration.frequency_hz[-1]:.0f} Hz, "
                    f"{len(calibration.frequency_hz)} points), so the sweep wouldn't "
                    "land on its calibrated points"
                )
            print(f"Calibration fingerprint: {calibration.fingerprint}")
            cal_check = calibration_check(
                slot, calibration.fingerprint, part, cal_config
            )
            if cal_check == "expected":
                note = cal_config.slots[slot].note
                print(f"Slot {slot} holds its expected calibration: {note}")
            else:
                print(
                    f"Slot {slot}'s calibration is {cal_check}: measuring the "
                    f"{part} to vet it"
                )
            # The supply, so runs can be compared by it: on Dec 28 only the
            # charge LED said whether the battery was charging.
            battery_mv = vna.battery_mv()
            print(f"Battery: {battery_mv} mV")
            probe_metadata = {}
            if meter is not None:
                # The case temperature, just before the sweep (seconds long, so
                # the temperature can't move much during it).
                probe_meter = meter.identify()
                try:
                    probe_readings = steady_resistance_ohm(meter)
                    probe_ohm = sum(probe_readings) / len(probe_readings)
                    probe_celsius = pt100_celsius(probe_ohm)
                except ValueError as err:
                    raise SystemExit(
                        f"Not measuring, because of the probe: {err}"
                    ) from None
                print(
                    f"Probe: {probe_ohm:.3f} ohms, {probe_celsius:.2f} °C with the "
                    "leads' resistance included"
                )
                probe_metadata = {
                    "probe_meter": probe_meter,
                    "probe_resource": args.probe,
                    "probe_ohm": f"{probe_ohm:.3f}",
                    "probe_readings_ohm": " ".join(repr(r) for r in probe_readings),
                }

            # A narrow IF bandwidth makes the sweep slow, so it gets a timeout
            # to match; every other command keeps the usual one.
            start = perf_counter()
            result = vna.measure(
                START_HZ,
                STOP_HZ,
                POINTS,
                timeout_s=sweep_timeout_s(POINTS, calibration.if_bandwidth_hz),
            )
            end = perf_counter()
            # Said last, with where the files went, after the sweep's printout.
            wrap_up.append(f"Measurement took {end - start:.3f} seconds.")
            measurement_time = datetime.now().astimezone()

            metadata = {
                "label": label,
                "slot": str(slot),
                "port": port,
                "cal_status": cal_status,
                "firmware_version": firmware_version,
                "time": measurement_time.isoformat(timespec="seconds"),
                "code_version": code_version(REPO_ROOT),
                **calibration.metadata(),
                "sweep_seconds": f"{end - start:.2f}",
                "battery_mv": str(battery_mv),
                **probe_metadata,
                "cal_check": cal_check,
            }
            output_path = (
                repo_root
                / "data"
                / measurement_time.strftime("%Y-%m-%d")
                / f"{label}_{measurement_time.strftime('%H%M%S')}.csv"
            )
            try:
                if limits is not None:
                    metadata.update(
                        {
                            "part": part,
                            "limits_fingerprint": config_fingerprint(config),
                            **limits_metadata(limits),
                        }
                    )
                    grade = grade_part(result, limits)
                    grade_outcome = "PASS" if grade.passed else "FAIL"
                    metadata["result"] = grade_outcome
            finally:
                # The raw sweep is saved even if grading fails; the grading
                # error still stops the script, after this.
                save_sweep(output_path, result, metadata)
                wrap_up.append(f"Saved sweep to {output_path}")
            cal_path = (
                repo_root
                / "data"
                / "calibrations"
                / f"nanovna_{calibration.fingerprint}.csv"
            )
            cal_extra = {
                "first_seen": metadata["time"],
                "slot": str(slot),
                "firmware_version": firmware_version,
            }
            if save_calibration(cal_path, calibration.to_text(cal_extra)):
                wrap_up.append(f"New calibration: saved its error terms to {cal_path}")

            # Calculate S21 in dB (Insertion Loss / Attenuation)
            s21_db = 20 * np.log10(np.abs(result.s21))

            # Specify S21 in dB at 0.05 MHz, 450.025 MHz, and 900 MHz (given above, just isolated here)
            # Automatically pick 5 evenly-spaced sample points across the 101-point sweep
            num_samples = 5
            indices = np.linspace(
                0, len(result.frequency_hz) - 1, num_samples, dtype=int
            )
            s21_db_samples = s21_db[indices]

            # Calculate S11 in dB (Reflection / Return Loss)
            s11_db = 20 * np.log10(np.abs(result.s11))

            # Find the maximum (worst) S11 value across the sweep
            # (Since they are negative numbers, max() finds the number closest to 0 / least negative)
            worst_s11 = np.max(s11_db)

            print("S21 in dB:")
            for freq, db in zip(result.frequency_hz, s21_db):
                print(f"{freq / 1e6:8.3f} MHz: {db:.2f} dB")
            print("\nS21 samples at target frequencies:")
            for freq, val in zip(result.frequency_hz[indices], s21_db_samples):
                print(f"{freq / 1e6:8.3f} MHz: {val:.2f} dB")
            print(f"\nWorst S11 (Reflection):\n{worst_s11:.2f} dB")
            print("\nCalibration data:", cal_status)
            print("\nIF Bandwidth:", vna._query("bandwidth"))
            if limits is not None:
                print(f"\nLimits for {part}:")
                for name, value in limits_metadata(limits).items():
                    print(f"  {name}: {value}")
                print(f"{grade_outcome}: {grade.summary()}")
            if cal_check != "expected":
                print(
                    "\n"
                    + vetting_advice(
                        slot, calibration.fingerprint, cal_check, part, grade.passed
                    )
                )
        finally:
            if wrap_up:
                print()
            for line in wrap_up:
                print(line)
            vna._query("resume")
            print(f"Closing {port}")


if __name__ == "__main__":
    main()
