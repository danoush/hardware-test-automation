# Naming what changed in a thru check (Dec 31)

Two things pass the session-start thru check and still change every
measurement: an analyzer that hasn't warmed up (its thru reads up to 0.4 dB low
at 900 MHz just after switching on, while the thru limits stop at 676 MHz) and
the synthesizer set to another MODE than the calibration was made in (CONFIG >
EXPERT SETTINGS > MORE > MODE on the screen; nothing over USB reads it, and on
Dec 30 both other MODEs passed the check, the flags and the fingerprint).
`scripts/thru_diagnose.py` compares a passing thru check with a warm one on the
same calibration and says whether the change looks like either.

## How it works

Each cause has a signature, measured on the bench: the change in |S21|, in dB
at every point, between two thru checks that differ only in that cause. The
warm-up's is Dec 29's check about 15 s after switching on minus the one 35
minutes later; each MODE's is its Dec 30 check minus the mean of the ZEETK
checks before and after it. A new check's change from its reference is fitted,
by least squares, as each signature times an amplitude plus a flat offset (a
reconnected thru moves every point a little). Amplitude 1 is exactly the
measured change: a full cold start, or that MODE. 819 MHz is left out: it jumps
up to about 0.13 dB between sweeps on every calibration.

Both checks of a change are corrected by the same calibration, so its error
terms cancel in their ratio and a signature measured on one calibration applies
to another. That's testable: the warm-up signature comes from slot 1 at 30 Hz,
and it fits the Dec 28 cold starts on slot 4 at 100 Hz at 0.95 and 1.00.

Then, with the thresholds in `config/signatures.toml`:

- a warm-up amplitude above 0.3 calls the check cold (below −0.3, the
  reference), and no MODE is judged while it is: a cold start's shape shifts a
  little as it warms (it has a fast and a slow part), which moved the MS5351
  amplitude by up to 0.54 during the Dec 28 cold starts;
- a MODE amplitude above 0.5 names that MODE, unless its standard error is
  above 0.1, when it isn't judged at all;
- more than 0.025 dB rms left over after the fit means something else changed.

Amplitudes and errors are judged as printed, to two decimals.

## How it does on the December data

Every row is real, from saved checks. The reference is the warm check the
config lists for the calibration unless one is shown.

| Case | Check | Reference | Warm-up | Si5351 ± error | MS5351 ± error | Says |
|---|---|---|---|---|---|---|
| Cold, slot 1, 30 Hz | `thru_check_cold_192830` | `fan_before_0_221753` | +0.93 | −0.02 ± 0.06 | −0.13 ± 0.12 | Cold |
| Cold, slot 1, 30 Hz | `thru_check_cold_204526` | `fan_before_0_221753` | +1.03 | −0.03 ± 0.04 | +0.01 ± 0.09 | Cold |
| Cold start, slot 4, 100 Hz: 0 min | `warmup_00_044748` | `warmup_12_054920` | +0.95 | −0.04 ± 0.07 | −0.36 ± 0.15 | Cold |
| 5 min | `warmup_01_045256` | `warmup_12_054920` | +0.46 | +0.05 ± 0.05 | −0.14 ± 0.11 | Cold |
| 10 min | `warmup_02_045804` | `warmup_12_054920` | +0.20 | −0.02 ± 0.05 | −0.21 ± 0.11 | MS5351 too noisy to judge |
| 15 min | `warmup_03_050311` | `warmup_12_054920` | +0.03 | +0.01 ± 0.04 | −0.05 ± 0.09 | Nothing known |
| Second cold start: 0 min | `warmup_00_104001` | `warmup_11_113627` | +1.00 | −0.12 ± 0.07 | −0.34 ± 0.15 | Cold |
| 10 min | `warmup_02_105017` | `warmup_11_113627` | +0.32 | −0.03 ± 0.04 | −0.05 ± 0.09 | Cold |
| Warm restart, a minute off | `restart_00_114211` | `warmup_11_113627` | +0.23 | −0.10 ± 0.05 | −0.06 ± 0.12 | MS5351 too noisy to judge |
| Warm restart (Dec 29) | `thru_check_restart_120916` | `thru_check_warm_113235` | +0.14 | −0.18 ± 0.06 | +0.13 ± 0.13 | MS5351 too noisy to judge |
| Dec 27 06:36, slot 4, 30 Hz | `thru_check_before_063658` | `thru_check_after_071031` | +0.96 | +0.03 ± 0.06 | −0.26 ± 0.13 | Cold |
| Fan on 10 minutes | `fan_on_9_223322` | `fan_before_0_221753` | +0.05 | −0.02 ± 0.02 | −0.09 ± 0.05 | Nothing known |
| Warm, 27 minutes later | `fan_after_9_224441` | `fan_before_0_221753` | +0.01 | −0.01 ± 0.03 | −0.08 ± 0.06 | Nothing known |
| Warm, 68 minutes later | `mode_zeetk_before_232518` | `fan_before_0_221753` | +0.10 | +0.01 ± 0.03 | −0.02 ± 0.06 | Nothing known |
| Warm, against the day before | `fan_before_0_221753` | `thru_check_warm_113235` | −0.14 | −0.02 ± 0.04 | −0.08 ± 0.08 | Nothing known |
| MODE Si5351 | `mode_si5351_232748` | `fan_before_0_221753` | +0.10 | +0.99 ± 0.02 | −0.06 ± 0.05 | Si5351 |
| MODE MS5351 | `mode_ms5351_232829` | `fan_before_0_221753` | +0.10 | −0.01 ± 0.02 | +0.94 ± 0.05 | MS5351 |
| MODE Si5351 | `mode_si5351_232748` | `thru_check_warm_113235` | −0.04 | +0.96 ± 0.03 | −0.15 ± 0.07 | Si5351 |
| MODE MS5351 | `mode_ms5351_232829` | `thru_check_warm_113235` | −0.04 | −0.04 ± 0.03 | +0.85 ± 0.07 | MS5351 |
| Slot 4, 1000 Hz | `thru_check_231306` | `thru_check_230158` | −0.13 | −0.16 ± 0.16 | +0.22 ± 0.35 | Both MODEs too noisy to judge |
| Second night: MODE Si5351 | `mode2_si5351_024639` | `fan_before_0_221753` | +0.08 | +0.77 ± 0.04 | −0.18 ± 0.08 | Si5351 |
| Second night: MODE MS5351 | `mode2_ms5351_024724` | `fan_before_0_221753` | +0.10 | −0.05 ± 0.03 | +0.85 ± 0.06 | MS5351 |
| Second night: back in ZEETK | `mode2_zeetk_after_025104` | `fan_before_0_221753` | +0.09 | −0.03 ± 0.03 | −0.04 ± 0.06 | Nothing known |

Across the 62 pairs of consecutive passing checks on one calibration at the
lowest drive, Dec 25 to 30, with no MODE change, the Si5351 amplitude ran from
−0.18 to +0.10 and the MS5351 amplitude from −0.54 to +0.42, its extremes
during cold starts, when no MODE is judged. In the 56 pairs where a MODE would
be judged, none came within 0.27 of the 0.5 threshold (MS5351 was judged in 46
of them, at −0.16 to +0.23).

## What it can't say yet

- **The MODE detection has been tested on one other night.** On Dec 31, with
  the Dec 30 signatures and reference, it named Si5351 (0.77 ± 0.04) and
  MS5351 (0.85 ± 0.06) and found nothing in either ZEETK check
  ([Dec 31 notes](../data/2026-12-31/NOTES.md)). Si5351 came in under 1
  because its signature leans on one point, 585 MHz, whose size varied between
  the nights (+0.094 and +0.062 dB); left out, the two nights' changes agree at
  1.06. A signature averaged over both nights would be steadier. The warm-up
  detection has had the same kind of test: its signature is from Dec 29, and it
  names the Dec 27, 28 and 30 cold checks.
- **Short restarts aren't named.** A minute off read 0.14 to 0.23 of a cold
  start, below the 0.3 threshold. It catches the first 5 to 10 minutes after
  power-on (0.46 at 5 minutes, 0.20 and 0.32 at 10), so the 30-minute rule
  stays a procedure.
- **MS5351 is small.** Its change is about 0.01 dB from 300 to 588 MHz, so its
  standard error is 0.04 to 0.09 at 30 Hz, 0.08 to 0.15 at 100 Hz and up to
  0.35 at 1000 Hz. At 100 Hz it often can't be judged; at 1000 Hz neither MODE
  can.
- **Only the lowest drive.** Every signature was measured at `power: 0`, so
  checks at another drive are refused.
- **Only known causes.** Anything else, such as a connection that moved, shows
  up as left over, and only above 0.025 dB rms; the largest left between
  passing checks Dec 25 to 30 was 0.021 dB (1000 Hz).

## Running it

```powershell
python scripts/thru_diagnose.py data/2026-12-30/mode_si5351_232748.csv
python scripts/thru_diagnose.py data/2026-12-28/warmup_00_044748.csv
python scripts/thru_diagnose.py data/2026-12-25/thru_check_231306.csv --reference data/2026-12-25/thru_check_230158.csv
```

Next: the bench script runs the diagnosis after each session-start thru check
on a calibration with a listed reference, as a note under the grade; the
Si5351 signature averaged over both nights; and adding a signature (another
cause, measured the same way) is a config change.
