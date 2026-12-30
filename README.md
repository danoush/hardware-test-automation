# Hardware Test Automation Framework

[![tests](https://github.com/danoush/hardware-test-automation/actions/workflows/tests.yml/badge.svg)](https://github.com/danoush/hardware-test-automation/actions/workflows/tests.yml)

Python test automation built around real instruments: a NanoVNA-H vector network analyzer and a tinySA Ultra+ spectrum analyzer, both driven over their USB serial shells, and an OWON XDM1041 bench multimeter driven over SCPI with PyVISA. One bench script recalls a calibration slot, refuses to measure unless the analyzer reports a complete calibration, sweeps, saves the raw data and, given a part name, grades it PASS or FAIL against limits kept in a config file. Another measures a signal's harmonics on the spectrum analyzer and checks that each one is real by repeating every scan with more input attenuation. A pytest suite runs on every push without hardware, using fakes that replay output captured from the instruments.

I'm building this toward test and validation work in RF, optical transceivers and silicon photonics. Everything outside `prototypes/` runs against real instruments.

## At a glance

- **Drivers that check what they're talking to.** The NanoVNA and the tinySA share a USB serial shell and USB IDs, so on Windows either can end up on the same COM port. Each driver reads `info` before sending anything that changes the instrument's state, and refuses the wrong instrument: on Dec 22 a tinySA on the NanoVNA's port got nothing but an empty line and `info` before the refusal. Without a port named, both bench scripts use the same check to find their own instrument among the ports with those USB IDs.
- **No measurement on an unexpected calibration.** Each calibration is fingerprinted (a hash of its error terms) and checked against `config/calibrations.toml` before a part is measured. The status flags alone can't tell calibrations apart: the factory calibration sets all six and reads a thru about 0.3 dB off, so the config lists it as unverified and only a thru check runs on it.
- **The station measured as carefully as the parts.** Thru checks held within 0.09 dB over five hours, yet every pad in a ±0.1 dB attenuator kit read 0.21–0.41 dB light at its worst point. That's a test uncertainty ratio of about 1:1, so this station can't verify that spec. Padding port 2, and a model built from the saved error terms, show that uncorrected port-2 mismatch is a large part of the error below 676 MHz; above it, a second error that grows with attenuation turned out to depend on the drive level ([write-up](docs/port2_mismatch.md)). And the analyzer's own reading of a thru above 300 MHz moves by up to 0.4 dB at 900 MHz over the first 20–30 minutes after power-on: its warm-up, found from the shape of the change and confirmed with two cold-start logs. A minute off brings back only a fifth of it, which fits heat and rules out an effect of switching on ([Dec 28](data/2026-12-28/NOTES.md)).
- **Harmonics checked for being real.** The fundamental and six harmonics are each scanned twice, the second time with 10 dB more input attenuation: 14 scans in about 6 seconds. A consistency check caught a scan that missed a line by more than 60 dB, and the strict parser caught a firmware formatting bug.
- **Every run leaves a record.** Each sweep and scan file holds its raw data plus the code version, calibration fingerprint, instrument settings and limits it was graded against. CI replays captured instrument output on every push.

```mermaid
flowchart LR
  VNA["NanoVNA-H"] -->|USB serial| SH["core/serial_shell.py"]
  SA["tinySA Ultra+"] -->|USB serial| SH
  SH --> NV["core/nanovna.py"]
  SH --> TS["core/tinysa.py"]
  DMM["OWON XDM1041"] -->|SCPI over PyVISA| OW["core/owon_xdm1041.py"]
  NV --> BN["scripts/bench_nanovna.py"]
  TS --> BT["scripts/bench_tinysa.py"]
  CFG["config/limits.toml<br>config/calibrations.toml"] --> BN
  BN --> GR["analytics/grading.py"]
  BT --> HA["analytics/harmonics.py"]
  BN --> DATA["data/: sweeps, scans and calibration records"]
  BT --> DATA
```

## What a run looks like

A refusal from the Dec 22 bench session: slot 3 holds a calibration that isn't in the station config, so nothing is swept.

```
1.2.50
Calibration fingerprint: 5f2e78168fb8
Port COM3 is open, closing it now
Refusing to measure: slot 3 holds calibration 5f2e78168fb8, but slot 3 has no entry in config/calibrations.toml. If you recalibrated it, check the thru first: python scripts/bench_nanovna.py thru_check 3 thru
```

The header of a passing thru sweep from the same session ([`data/2026-12-22/thru_check_073441.csv`](data/2026-12-22/thru_check_073441.csv)), the record every sweep carries above its data:

```
# label: thru_check
# slot: 2
# cal_status: load isoln Es Er Et cal'ed
# firmware_version: 1.2.50
# time: 2026-12-22T07:34:41-08:00
# code_version: 49a2724
# cal_fingerprint: 0ae4dddd085c
# edelay_s11_ps: 0
# edelay_s21_ps: 0
# s21offset_db: 0
# power: auto
# if_bandwidth_hz: 1000
# harmonic_threshold_hz: 300000110
# cal_check: expected
# part: thru
# limits_fingerprint: a9155207690d
# nominal_db: 0
# tolerance_db: 0.15
# band_hz: 50000 to 676000000
# result: PASS
```

## What's in it

| Path | What it does |
|---|---|
| `core/vna.py` | The `VNA` interface every driver implements, and `SweepResult`: frequencies plus complex S11 and S21. A `SweepResult` can't be built with fewer than two points or with frequencies that aren't strictly ascending. |
| `core/nanovna.py` | The NanoVNA-H driver, on the serial shell it shares with the tinySA (`core/serial_shell.py`). `connect()` refuses any device whose `info` doesn't start with `Board: NanoVNA-H`: the tinySA answers the same prompt and has the same USB IDs, so Windows can give either one COM3, and a tinySA there only ever gets `info`. It runs `scan` for fresh data, waiting as long as the IF bandwidth needs (`sweep_timeout_s()`: 11 s at 1000 Hz, 24 s at 30 Hz) while every other command fails after 10 s. If a sweep still times out, it waits for the late reply, so the next command's answer is its own. `set_if_bandwidth()` sets the bandwidth by its index (the analyzer shows 4000 / (N + 1) Hz, rounded down) and checks the reply. `battery_mv()` reads the battery voltage (`vbat`), refusing a reply that isn't one, such as the firmware's `-1 mV` for no reading. Timeouts, malformed lines, an unknown command and a lost command echo raise exceptions instead of being skipped. `missing_cal_flags()` reads the analyzer's calibration status. `calibration()` reads the loaded calibration itself: its five error terms at every frequency, plus the settings that shift the data (electrical delay, S21 offset, output power, IF bandwidth, harmonic threshold). |
| `core/multimeter.py`, `core/owon_xdm1041.py` | The `Multimeter` interface and the OWON XDM1041 driver, over PyVISA on the meter's USB serial port. `connect()` checks `*IDN?`, so a different instrument on that port is refused. `read_resistance_ohm()` checks that the meter is on its resistance function before reading, because a bare reading carries no unit. It refuses the overload value (1E+9) instead of returning it as a measurement, and turns timeouts into exceptions. |
| `core/calibration.py` | Calibration fingerprints: the first 12 hex digits of a SHA-256 over a calibration's numbers, hashed as 64-bit floats so number formatting can't change it. Two measurements with the same fingerprint were taken with the same calibration loaded. `save_calibration()` writes a calibration's full detail to `data/calibrations/` the first time it's seen. `load_calibration_config()` reads and checks `config/calibrations.toml`, which says which calibration each NanoVNA slot should hold; an entry marked `verified = false` is a known calibration that failed the thru check, like the factory one in slot 0. `load_nanovna_calibration()` reads a saved record back and refuses one whose numbers don't give its fingerprint. |
| `core/sweep_file.py` | Saves a sweep and its metadata to CSV at full precision, never overwriting an existing file, and reads it back. |
| `core/serial_shell.py` | The USB serial shell that the NanoVNA and tinySA firmware share: send one command, check its echo, read to the `ch> ` prompt. An unknown command, a lost echo or a missing prompt raises an exception; a timeout says what arrived first (nothing, part of the echo, or the echo and some lines), which tells a command that never reached the instrument from a reply that stalled. Both instruments print the same prompt, so each driver must check the instrument's identity after opening the port. Both drivers use it. `shell_ports()` lists the ports with the two instruments' shared USB ID (0483:5740), and `find_port()` tries each one with a driver's own identity check (an empty command, then `info`), closes it again, and returns the one port that passes, or says what every port answered. |
| `core/spectrum_analyzer.py`, `core/tinysa.py` | The `SpectrumAnalyzer` interface, `SpectrumScan` (frequencies plus levels in dBm, refusing NaN, infinities and frequencies that don't ascend) and the tinySA Ultra driver. `connect()` refuses an instrument whose `info` doesn't name a tinySA Ultra, so a NanoVNA on the same COM number is caught. `scan()` checks every row, refuses frequencies off the requested grid (which catches a range the instrument quietly changed) and always sends `resume` afterwards. Written from output captured on our tinySA; the attenuation and RBW commands come from the documentation and were confirmed on the Dec 14 bench run, which also found that the firmware prints −100.0 dBm as `-:.000000e+01` (the parser reads it). `calibration()` reads the level offsets, eight input correction tables and the reference oscillator's correction; `set_external_gain()` sets the external gain, which the tinySA can't report back. After a scan times out, the driver waits for the scan's late rows before sending `resume`, so the timeout is what gets reported (on Dec 16 a stalled scan had surfaced as a sync error), and notes how late the scan finished. |
| `core/scan_file.py` | Saves a spectrum scan and its metadata to CSV, never overwriting, and reads it back. |
| `core/provenance.py` | What a saved measurement says about the code and limits behind it: `code_version()` gives the git commit and whether the code had been changed since, and `config_fingerprint()` identifies the limits a sweep was graded against. |
| `analytics/grading.py` | `grade_attenuation()`: pass/fail of measured attenuation against nominal ± tolerance across a band. It reports the worst error and its frequency, and refuses a band the sweep doesn't fully cover. `grade_lowpass()` grades a low-pass filter: the most loss across its passband and the least rejection across its stopband, each with the frequency where it occurs. `grade_part()` picks whichever of the two fits the part's limits, and each grade's `summary()` gives its worst points in words. |
| `analytics/limits.py`, `config/limits.toml` | Pass/fail limits for each part (the six pads, a thru and the VLF-120+ filter), kept in a TOML file. `load_limits()` reads the file; `attenuator_limits()` and `filter_limits()` check one part's entry (missing keys, bad values, bad bands). `part_limits()` finds a part in either section, so the scripts take any part name; an unknown one gets the list of valid names, and a name in both sections is refused. |
| `analytics/harmonics.py` | A scan's peak and noise floor, and the attenuation check: with 10 dB more input attenuation, a real signal keeps its level relative to the fundamental, while a line made inside the analyzer moves by 10 dB or more: a 2nd-order product drops 10 dB, a 3rd-order one 20 dB, and the analyzer's own spurs rise 10 dB. Spurious responses that are linear in the input, such as images, move like real signals, so this check can't see them; moving the source's frequency can. A move nothing can produce, such as a line the repeat shows but the first scan doesn't, means one of the two scans is wrong, and `scans_disagree()` flags it (added Dec 17, after exactly that happened). |
| `analytics/mismatch.py` | The NanoVNA's uncorrected port-2 mismatch. The firmware corrects S21 for response and isolation only, and no error term describes port 2's own reflection, so a bounce between port 1's source match and port 2 stays in every transmission sweep. `response_error_db()` predicts it from the calibration's source match and port 2's reflection (a thru check's S11), `enhanced_response()` removes it offline, and `thru_follows_enhanced_response()` checks a thru for the firmware's enhanced-response option, which `cal` doesn't report. |
| `scripts/bench_nanovna.py` | Bench run: `python scripts/bench_nanovna.py <label> <slot> [part] [--port COM6] [--ifbw 30]` (without `--port` it finds the NanoVNA-H itself, with `find_port()`; `--ifbw` first sets the IF bandwidth to one of the analyzer menu's, 4000, 2000, 1000, 333, 100 or 30 Hz, at the index the menu uses). It looks up the part's limits and the slot's expected calibration before touching the analyzer, recalls the calibration slot, stops unless the analyzer reports a complete calibration with correction on (and says how to fix it: press DONE, turn APPLY on, or calibrate again), reads the calibration and stops on a nonzero electrical delay (S11's or S21's) or S21 offset or a slot calibrated at other frequencies, stops if the slot's fingerprint isn't the one `config/calibrations.toml` expects, or the entry marks it `verified = false` (except for the thru, which may be measured to vet a new, changed or unverified calibration, and prints the entry to record when it passes), sweeps 50 kHz–900 MHz (101 points) and saves the sweep under `data/<date>/` with the port, the calibration's fingerprint and settings, the code version, how long the sweep took, the battery voltage and, given a part, the limits it was graded against in its header. The sweep is saved even if grading fails. A calibration it hasn't seen before is saved in full under `data/calibrations/`. Given a part, an attenuator or a filter, it prints PASS or FAIL with the worst point and its frequency. It sends `resume` in a `finally` block, so the analyzer's own live sweep restarts even after an error. Its `main()` takes the analyzer and the repo folder as arguments, so the tests run it against captured replies. |
| `scripts/regrade.py` | Re-grades saved sweeps without hardware: `python scripts/regrade.py <part> <folder> <pattern>` prints PASS or FAIL with the worst point for each matching file, then a count. The part can be an attenuator or a filter. Useful when limits change. |
| `scripts/thru_trend.py` | `python scripts/thru_trend.py <folder> <pattern> [--plot <png>]`: shows saved thru checks over time, without hardware: one row per check in the order measured, with the mean \|S21\| at 50 kHz, below 300 MHz, from 300 to 676 MHz and from 700 to 900 MHz; `--plot` also draws the four bands against time. It refuses files that aren't graded thru checks, checks on different calibrations (a calibration change would look like drift) and checks swept at other frequencies. |
| `scripts/mismatch_check.py` | `python scripts/mismatch_check.py <part> <folder> <pattern> --thru <pattern> [--calibration <record>] [--band <low_hz> <high_hz>]`: compares saved attenuator sweeps with the mismatch model and shows what removing it does, without hardware. It refuses files from another calibration or frequency grid, skips thru checks that fail the thru limits, and refuses if the thru checks show enhanced response was on. |
| `scripts/bench_tinysa.py` | `python scripts/bench_tinysa.py <label> [port] <fundamental_mhz> --lna off [--atten-check]` (without a port it finds the tinySA itself, with `find_port()`): scans a 2 MHz window around each harmonic, saves every raw scan the moment it arrives, then prints each harmonic in dBm and dBc. With `--atten-check` it repeats every scan with 10 dB more attenuation and labels each line real or analyzer-made, or says that a harmonic's two scans disagree and need a re-run. Every run sets the external gain (`--ext-gain-db`, default 0) and records the calibration's fingerprint, the code version and the scan's duration with each scan. First run Dec 14: [`data/2026-12-14/NOTES.md`](data/2026-12-14/NOTES.md). |
| `scripts/plot_nov19.py` | Draws the Nov 19 pad results (the figure below) from the saved sweeps. |
| `data/` | Raw sweeps from bench sessions, with a notes file per session describing the setup. `data/calibrations/` holds each calibration's full detail, named by its fingerprint. |
| `tests/` | pytest suite: driver tests for both analyzers and the multimeter against real captured output, plus sweep-validation, grading, limits, calibration-flag, calibration-record, file round-trip and re-grading tests, and tests of both bench scripts. Every module in `core/` and `analytics/` and every script has tests. |
| `prototypes/` | Earlier simulated-data practice code: a wafer-test pipeline into SQLite, Gage R&R and laser L-I analysis. See its README. |

## Design rules

- Drivers return raw data: frequencies and complex S-parameters. dB conversion and pass/fail decisions happen in analysis code.
- Never pass a part that wasn't measured. Bad instrument output, timeouts and lost sync raise exceptions, and grading raises on a band with no measured points.
- Limits live in `config/limits.toml`, not in code.
- Check inputs before touching hardware: a slot number outside 0–4, an unknown part name or a bad `config/calibrations.toml` stops the run before the serial port opens.
- Measurement files are evidence: they're saved at full precision, never overwritten, and saved even when the analysis after them fails. Each one records how it was made: calibration fingerprint, settings, code version and, when graded, the limits.
- Check the instrument's state, not just its answer: every driver checks the instrument's identity before measuring, the bench script checks the analyzer's calibration flags and which calibration is loaded, and the multimeter driver checks the meter's function before it reads.

## Bench results (Nov 19, 2026)

Setup: NanoVNA-H (firmware 1.2.50) with two SMA cables, SOLT and isolation calibration at the cable ends, 50 kHz–900 MHz, 101 points. Parts: a Nooelec SMA attenuator kit (1, 2, 3, 6, 10 and 20 dB, specified ±0.1 dB to 3 GHz) and a Mini-Circuits VLF-120+ low-pass filter. The raw sweeps are in [`data/2026-11-19/`](data/2026-11-19/), with [NOTES.md](data/2026-11-19/NOTES.md) describing each file. Every number below uses all 101 points of each sweep.

![Measured minus nominal attenuation of each pad from 50 kHz to 900 MHz, with port 2 bare and with a 10 dB pad on port 2](docs/nov19_pad_errors.png)

*Run 1 of each pad's two runs, drawn by `scripts/plot_nov19.py`. Blue: port 2 bare (slot 2). Orange: a 10 dB pad left on port 2 and calibrated out (slot 3); that pad was the 10 dB one, so it has no orange line. The gray band is the pads' ±0.1 dB spec, and grading stops at 676 MHz (dashed). Above 300 MHz the analyzer measures on a harmonic, with less signal, which is why the padded 20 dB trace gets noisy.*

- **Thru checks:** five checks over five hours stayed within 0.09 dB of 0 dB from 50 kHz to 676 MHz, and within 0.12 dB up to 900 MHz. One point, 315 MHz, is about five times noisier than its neighbors (±0.09 dB from run to run).
- **Wrong calibration slot:** the factory calibration (slot 0), which the analyzer loads at power-on, reports the same six calibration flags as the bench calibration but reads the thru up to +0.29 dB mid-band and −0.31 dB at 900 MHz. The flag check can't see this; a thru check can, and since Dec 15 so can the calibration fingerprint saved with every sweep (slot 2's error terms give `0ae4dddd085c`, the factory calibration's `7b0741b17163`). Since Dec 22 `config/calibrations.toml` lists the fingerprint each slot should hold, and the bench script won't measure a part on a slot holding anything else. On the bench that day it passed the thru on slot 2, refused a pad on slot 3 (not listed) before sweeping, and refused a tinySA that had taken COM3 after asking only its `info` ([`data/2026-12-22/NOTES.md`](data/2026-12-22/NOTES.md)). Since Dec 23 the config marks the factory calibration `verified = false`, so on slot 0 the script measures only the thru; on the bench that day it refused a 3 dB pad there before sweeping, and found each instrument's port itself in both plug-in orders ([`data/2026-12-23/NOTES.md`](data/2026-12-23/NOTES.md)). Re-run on Dec 15 and 16, the factory calibration failed the thru both nights (0.26 dB off at 396 MHz) with that fingerprint in each file ([`data/2026-12-16/NOTES.md`](data/2026-12-16/NOTES.md)). Graded in code against the thru limit in `config/limits.toml` (0 ± 0.15 dB from 50 kHz to 676 MHz, set from this session's data), all six thru checks taken on bench calibrations pass (the five above plus the first one, on the previous week's calibration). Both factory-calibration runs fail (worst point 0.29 dB off, at 405 MHz), as do the run with the thru disconnected and the slot 3 mix-up described in NOTES.md. `python scripts/regrade.py thru data/2026-11-19 "thru_*.csv"` reproduces this.
- **Every attenuator fails ±0.1 dB on this station.** Graded from 50 kHz to 676 MHz, each pad reads light somewhere by 0.21–0.41 dB, worst between 520 and 590 MHz. Loosening and retightening a pad between its two runs changed the reading by at most 0.11 dB.
- **Port mismatch is a large part of the error below 676 MHz.** With a 10 dB attenuator left on port 2 and calibrated out, the pads read 0.07–0.14 dB more loss on average (closer to nominal), and the drop from 675 to 900 MHz shrinks for the 3, 6 and 20 dB pads (0.27 → 0.12, 0.37 → 0.14 and 0.52 → 0.23 dB, averaging 630–676 MHz against 855–900 MHz). Padding changes two things at once, port 2's reflection and the signal level at the receiver, so a model sorts out which matters where (Dec 24, [write-up](docs/port2_mismatch.md)). Built from the calibration's source match and port 2's reflection, it predicts the shape of the 1, 2 and 3 dB pads' errors below 676 MHz (correlation 0.82–0.93), and removing it offline halves the 1 and 2 dB pads' spread. It doesn't predict the drop above 676 MHz, which grows with attenuation to about 0.5 dB for the 20 dB pad: a second error. A Dec 25 test showed it depends on the drive level: calibrated and measured at the lowest drive, the 10 and 20 dB pads lose it, at the cost of 2.5–5 times more scatter above 300 MHz ([notes](data/2026-12-25/NOTES.md)). The cost of padding is 10 dB less signal: the 20 dB pad's two padded runs differ by up to 0.38 dB.
- **At 50 kHz, where mismatch matters least,** the pads still read 0.09–0.28 dB light in both setups, the 3 and 6 dB pads most. Part of that is the station: at the lowest drive level (Dec 25) the 10 and 20 dB pads read within 0.025 dB of nominal there. On Dec 26, at the lowest drive and 30 Hz IF bandwidth, the 1 and 2 dB pads still read 0.11 dB light and the 3 and 6 dB pads 0.21–0.22 dB, while the 10 and 20 dB pads read within 0.02 dB: the small pads themselves are light ([notes](data/2026-12-26/NOTES.md)). A DC resistance check would confirm it independently.
- **Conclusion:** this station's errors (about 0.1–0.4 dB) are as large as the pads' ±0.1 dB tolerance, so it can't verify that spec. Its test uncertainty ratio is about 1:1, against the usual 4:1 target. At the lowest drive and 30 Hz IF bandwidth, with the bounce removed offline (Dec 26), the noise drops under 0.02 dB below 676 MHz, reconnecting a pad repeats within about 0.02 dB, and the corrected 10 dB pad reads within about 0.1 dB of nominal. What's left is the analyzer warming up: from power-on its error above 300 MHz climbs by 0.25 dB on average from 700 to 900 MHz (0.39 dB at 900 MHz) with a time constant of 6–8 minutes, with a step where the firmware switches to harmonic mode, and is within 0.01 dB of where it ends up after 20–26 minutes; two cold starts six hours apart agree within 0.023 dB. Switched off for a minute when warm, it comes back only 0.055 dB low and recovers with a time constant of 1.4 minutes, so part of it heats and cools fast, and switching on doesn't start it over ([Dec 27](data/2026-12-27/NOTES.md), [Dec 28](data/2026-12-28/NOTES.md)). So the station needs 30 minutes on before it's calibrated or used. Calibrated warm (slot 1, Dec 28), it read its thru within 0.01 dB of 0 in every band the next day once warm ([Dec 29](data/2026-12-29/NOTES.md)). This isn't new in kind: the [TAPR VNA software manual](https://oristopo.github.io/nanoTAPR/media) for nanoVNA firmware 0.2.3 (2019) advises a 10-minute warm-up before calibrating or measuring, because the overclocked Si5351 is somewhat temperature sensitive, most near 300 and 900 MHz. These logs measure how much, how fast and with what shape, on firmware 1.2.50 (this unit's firmware mode, ZEETK, points to a board with an SJWCH5351, a part the same Si5351 code drives; [Dec 29](data/2026-12-29/NOTES.md)).
- **VLF-120+ low-pass filter: passes its spec.** At most 0.75 dB loss up to 120 MHz (spec: 1 dB maximum) and at least 33.4 dB rejection from 300 to 900 MHz (spec: 20 dB minimum). The 3 dB point is 201 MHz (datasheet: 195 MHz nominal). Rejection near 500 MHz is 33.7 dB against 46.5 dB typical on the datasheet. The deepest stopband readings (54–71 dB) vary between runs because they reach the analyzer's noise floor. `python scripts/regrade.py vlf120 data/2026-11-19 "vlf120_*.csv"` grades both runs against the datasheet limits in `config/limits.toml`: both pass, the worst passband point 0.75 dB at 117 MHz and the worst stopband points 33.5 and 33.4 dB near 490 MHz.

## Multimeter findings (Dec 5–9, 2026)

OWON XDM1041, firmware V4.5.0, on its USB serial port at 115200 baud. These replies were captured from the meter, and the driver's tests replay them.

- **`FUNC?` names don't match the manual.** The meter answers in double quotes: "VOLT", "VOLT AC", "CURR", "CURR AC", "RES", "CAP", "FREQ", "TEMP". The programming manual says "VOLT DC" and "CURR DC".
- **The standard resistance query can't be trusted.** With the meter on DC volts, `MEAS:RES?` neither switched to resistance nor raised an error: it returned the volts reading, four times out of four. A script relying on it would record microvolts as ohms. That's why `read_resistance_ohm()` checks `FUNC?` first.
- **No error queue:** `SYST:ERR?` gets no reply. An open input on resistance reads 1E+9, the overload value.
- **Readings need settling:** right after switching to resistance with the leads open, one reading came back as 0.0129 Ω before the meter showed overload. It's a plausible-looking wrong number, so the planned DC check will take several readings and require them to agree.

## Spectrum analyzer sessions (Dec 9–18, 2026)

A tinySA Ultra+ (ZS406), read by hand from its markers on Dec 9–12 and by `scripts/bench_tinysa.py` on Dec 14–18. The numbers are in [`data/2026-12-09/NOTES.md`](data/2026-12-09/NOTES.md), [`data/2026-12-12/NOTES.md`](data/2026-12-12/NOTES.md), [`data/2026-12-14/NOTES.md`](data/2026-12-14/NOTES.md), [`data/2026-12-15/NOTES.md`](data/2026-12-15/NOTES.md), [`data/2026-12-16/NOTES.md`](data/2026-12-16/NOTES.md), [`data/2026-12-17/NOTES.md`](data/2026-12-17/NOTES.md) and [`data/2026-12-18/NOTES.md`](data/2026-12-18/NOTES.md).

- **The NanoVNA-H's harmonic mode, seen directly.** Set to 600 MHz, the NanoVNA puts out a 200 MHz square wave and measures on its 3rd harmonic: the strongest line is at 200 MHz, with the 3rd, 5th and 7th harmonics 11, 17 and 24 dB below it, and the spectrum is the same with the NanoVNA set to 200 MHz. Measuring on a harmonic 11 dB weaker is part of why the Nov 19 noise floor is about 20 dB worse above 300 MHz.
- **The same measurement, automated (Dec 14):** one command scanned a 2 MHz window around each of the first seven harmonics, then repeated every scan with 10 dB more attenuation, in about 6 seconds. The 3rd, 5th and 7th came out at −10.0, −17.3 and −25.3 dBc and the even ones at −33.7, −33.4 and −41.3 dBc, within about 1 dB of the Dec 9 readings. No line moved more than 1 dB relative to the fundamental, so all seven are real, and every peak landed on its exact 10 kHz point. The first attempt stopped on a row the firmware printed as `-:.000000e+01`, which is −100.0 dBm; the parser refused it rather than skip it, and now reads it correctly. Repeated after the tinySA's level calibration (Dec 15) and twice on Dec 16, the dBc values agree within 0.5 dB, which is one step of the tinySA's readings: they move in 0.5 dB steps.
- **A scan that missed a line (Dec 17):** the 4th harmonic's 10 dB scan read nothing at 800 MHz (−108.8 dBm, with its floor about 4 dB low), while its 20 dB repeat three seconds later read −43.8 dBm, as in the four runs before. More attenuation can't reveal a line, so the 10 dB scan was wrong. The attenuation check had called the line "near floor"; it now flags any pair of scans that no cause can explain. The same day, the first attempt stalled for 30 s on `correction ultra`, a command the firmware runs in its shell thread without touching the sweep, so the stalls aren't tied to scans. On Dec 18 two runs read the 4th harmonic normally again (−45.2 and −44.6 dBm) with every pair of scans agreeing, and a scan made late on purpose (a 0.3 s timeout) showed the driver waiting out the late rows on the real tinySA.
- **Checking the analyzer itself:** 10 dB of the tinySA's input attenuation left every harmonic in place, so none came from overload inside the tinySA. Moving the NanoVNA from 600 to 603 MHz moved the peaks above 900 MHz roughly in proportion to harmonic number, so they weren't images from the tinySA's above-900 MHz mode.
- **One filter, two instruments:** the tinySA's readings of the VLF-120+ differ from the Nov 19 VNA sweep by 1.4 dB at 200 MHz and 2.7 dB at 600 MHz, the frequencies where the filter reflects most, measured with nothing in front of it to absorb the reflections. A re-test with a 10 dB pad in front of the filter is next.
- **Tracking down interference:** with an antenna on the tinySA, GPS L1 and L5 don't show at all, since they arrive below the noise floor, but spikes appeared every 100 MHz from 1.2 to 1.5 GHz, the odd multiples strongest: a square wave's signature. The NanoVNA was set to 100 MHz, and moving it to 110 MHz moved the spikes to 1.21, 1.32, 1.43 and 1.54 GHz. They were the NanoVNA's own harmonics, radiated across the bench. A Dec 12 follow-up found where they come out: a low-pass filter or a 50 Ω load on the open end of the NanoVNA's cable changed the strongest line by 1.5 dB at most, and with the antenna held a few centimeters away, the loudest spots were the NanoVNA's case and the middle of the cable, not its open end.

![Mean |S21| of a thru on slot 4 in four bands over 73 minutes on Dec 28: the 700-900 MHz band climbs from -0.175 to +0.08 dB, dips when the analyzer is switched off for a minute, and recovers](docs/warmup_dec28.png)

*The second cold start and the warm restart on Dec 28, drawn by `python scripts/thru_trend.py data/2026-12-28 "*_1[01]????.csv" --plot docs/warmup_dec28.png`: the mean |S21| of the same thru, left connected, on slot 4 at the lowest drive and 100 Hz IF bandwidth. From power-on, 700–900 MHz climbs 0.25 dB in about 25 minutes and 300–676 MHz about 0.06 dB, while below 300 MHz nothing moves. Just before 62 minutes the analyzer was switched off for a minute: it came back 0.055 dB low and recovered within about 5 minutes.*

## Running it

```powershell
pip install -r requirements.txt
pip install -e .
pytest
python scripts/regrade.py thru data/2026-11-19 "thru_*.csv"   # re-grades saved sweeps; no hardware needed
python scripts/plot_nov19.py                                  # redraws docs/nov19_pad_errors.png; no hardware needed
python scripts/thru_trend.py data/2026-12-28 "*_1[01]????.csv" --plot docs/warmup_dec28.png   # the Dec 28 warm-up log and warm restart, drawn; no hardware needed
python scripts/mismatch_check.py pad_1db data/2026-11-19 "pad_1db_run*.csv" --thru "thru_1[23]*.csv" --calibration data/calibrations/nanovna_0ae4dddd085c.csv   # the port-2 mismatch model; no hardware needed
python scripts/bench_nanovna.py thru_check 2 thru         # finds the NanoVNA-H's port itself (or --port COM6)
python scripts/bench_nanovna.py pad_3db_run1 2 pad_3db
python scripts/bench_nanovna.py pad_3db_30hz_run1 4 pad_3db --ifbw 30   # slot 4, at 30 Hz
python scripts/bench_tinysa.py vna_cw600 200 --lna off --atten-check   # finds the tinySA's port itself
```

The bench script's arguments are a label for the file name, the calibration slot to recall (0–4) and, optionally, a part from `config/limits.toml` to grade. `regrade.py` takes a part, a folder and a file pattern (quote it: on Mac and Linux the shell expands * before Python sees it). Turn the NanoVNA on at least 30 minutes before calibrating or measuring (the Dec 28 warm-up logs), then start each session with a graded thru check. The tinySA script takes a label, optionally the tinySA's port (after the label) and the fundamental in MHz; `--lna` records the LNA setting from the screen (keep it off for cabled signals), and `--atten-check` repeats each scan with 10 dB more attenuation.

Reading the multimeter takes its port's VISA name. Windows can give the meter a different COM number after a USB replug; `python -m serial.tools.list_ports` lists the current ones.

```python
from core.owon_xdm1041 import OwonXDM1041

with OwonXDM1041("ASRL4::INSTR") as dmm:  # COM4; set the meter to resistance first
    print(dmm.identify())
    print(dmm.read_resistance_ohm())
```

## Next

- A DC resistance check of the pads with the multimeter, as an independent measurement of their attenuation.
- Keep checking slot 1 (calibrated warm on Dec 28; within 0.01 dB of 0 warm on Dec 29) on more days, and extend the session-start thru check to 900 MHz, where a cold analyzer reads 0.4 dB low and still passes today's check. Then normalize each session's pads to that session's warm thru check, and an uncertainty budget for one pad measurement at the lowest drive and 30 Hz IF bandwidth, with the bounce removed offline.
- L-I-V sweeps of a laser diode: a source-measure unit drives it and measures its current and voltage while the multimeter reads a photodiode.
