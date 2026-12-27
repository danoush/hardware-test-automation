# 2026-12-25: The station's second error depends on the drive level

Code: commit `48e1bb3` (the port-2 mismatch model). Files after 23:01 record
`48e1bb3 with uncommitted changes`: the slot 4 entry, added to
`config/calibrations.toml` at that point. Setup: the usual thru, cable 2's male
end on the barrel at the end of cable 1; each pad was unscrewed and screwed back
on between its runs. Slot 2 shows no E (enhanced response) in the screen's
calibration column.

## What was run

| Time | File | Slot (drive) | What |
| --- | --- | --- | --- |
| 22:56:49 | `thru_check_225649` | 2 (auto) | Session-start thru: PASS (worst −0.073 dB at 585 MHz up to 676 MHz) |
| | | 4 | A new calibration at the lowest drive (`power: 0`, P2 on the screen), first saved without DONE: refused twice (below) |
| 23:01:58 | `thru_check_230158` | 4 (P2) | Vets the new calibration `bb6f9564d9b1` (`cal_check: new`): PASS; its entry went into the config |
| 23:10:19, 23:11:14 | `pad_10db_run1`, `run2` | 4 (P2) | 10 dB pad: FAIL |
| 23:13:06 | `thru_check_231306` | 4 (P2) | PASS |
| 23:15:16, 23:15:51 | `pad_20db_run1`, `run2` | 4 (P2) | 20 dB pad: FAIL |
| 23:23:01, 23:23:33 | `pad_10db_run3`, `run4` | 2 (auto) | 10 dB pad: FAIL |
| 23:24:12 | `thru_check_232412` | 2 (auto) | PASS |
| 23:25:18, 23:25:49 | `pad_10db_run5`, `run6` | 2 (auto) | 10 dB pad again (saved as `pad_20db_run3` and `run4`; relabeled Dec 26): FAIL |
| 23:30:57, 23:31:25 | `pad_20db_run3`, `run4` | 2 (auto) | 20 dB pad: FAIL |

- `pad_10db_run2` was saved as a second `pad_10db_run1` by mistake. Its file
  name and `label` line were changed by hand afterwards; the data and the other
  header lines are as saved.
- The two runs at 23:25 had the 10 dB pad on but were saved as `pad_20db_run3`
  and `run4`, and the 20 dB reruns as `pad_20db_run3_real` and `run4_real`. On
  Dec 26 the first two became `pad_10db_run5` and `run6`, with their label, part
  and nominal fixed in the header (graded as the 10 dB pad they still FAIL:
  worst −0.219 and −0.212 dB at 540–549 MHz), and the reruns became
  `pad_20db_run3` and `run4`. The data rows are as saved; git has the old names.

## A calibration saved without DONE

The first `thru_check 4 thru` stopped with
`Missing calibration flags: Er, Es, Et, cal'ed; raw calibration status: 'load open short thru isoln'`.
Turning APPLY on gave `'load open short thru isoln cal'ed'`, still refused. The
firmware works the error terms out at DONE (main.c, `cal_done`); until then it
keeps the raw OPEN, SHORT and THRU readings in the arrays that later hold Es, Er
and Et (nanovna.h), so APPLY alone would have corrected with raw readings as
error terms. Pressing DONE and saving fixed it. The refusal now says which step
was missed (`calibration_advice()` in `core/nanovna.py`).

## The drive level

Errors are measured loss minus nominal, in dB, from `scripts/mismatch_check.py`
(commands below). The difference is the 700–900 MHz mean minus the 50 kHz value,
the pad's own error where the bounce is negligible.

| Pad | Slot (drive) | Run | Error at 50 kHz | Mean error, 700–900 MHz | Difference |
| --- | --- | --- | --- | --- | --- |
| 10 dB | 4 (P2) | 1 | −0.014 | −0.029 | −0.015 |
| 10 dB | 4 (P2) | 2 | −0.015 | −0.021 | −0.006 |
| 10 dB | 2 (auto) | 3 | −0.084 | −0.446 | −0.362 |
| 10 dB | 2 (auto) | 4 | −0.083 | −0.462 | −0.379 |
| 10 dB | 2 (auto) | 5 | −0.083 | −0.484 | −0.401 |
| 10 dB | 2 (auto) | 6 | −0.086 | −0.462 | −0.376 |
| 20 dB | 4 (P2) | 1 | −0.024 | −0.081 | −0.057 |
| 20 dB | 4 (P2) | 2 | −0.012 | −0.007 | +0.005 |
| 20 dB | 2 (auto) | 3 | −0.081 | −0.560 | −0.479 |
| 20 dB | 2 (auto) | 4 | −0.072 | −0.598 | −0.526 |

- **At auto drive, slot 2 repeats Nov 19.** The differences then were −0.378 dB
  (10 dB pad) and −0.480 dB (20 dB pad), run 1, on the same calibration
  ([`../../docs/port2_mismatch.md`](../../docs/port2_mismatch.md)): within
  0.05 dB, five weeks apart.
- **At the lowest drive the drop is gone,** and the 50 kHz error falls from
  0.07–0.08 dB light to 0.01–0.02 dB. So the second error depends on the signal
  level, and part of the pads' "light" reading at 50 kHz was the station too.
- **Not the calibration's age.** Slot 4 is newer as well as lower in drive, so
  both changed at once. But on Nov 19 the drop was there within an hour of
  calibrating, slot 2 reproduces it now, and slot 2's thru checks pass.
- **The cost is noise.** Run-to-run differences (rms of run 1 minus run 2, the
  pad reconnected in between): the 20 dB pad 0.085 dB from 300 to 676 MHz and
  0.29 dB from 700 to 900 MHz at P2, against 0.033 and 0.053 dB at auto; the
  10 dB pad 0.037 and 0.067 dB against 0.013 and 0.023 dB. The slot 4 thru checks
  read up to +0.29 dB at 882–900 MHz for the same reason.
- **The mismatch model fits better at low drive:** r = +0.73 and +0.82 for the
  10 dB pad below 676 MHz, against +0.59 and +0.58 at auto, as it should once the
  level-dependent error is gone.

Both slots' thru checks read port 2's reflection as on Dec 22–23: −40.3 to
−41.2 dB at 50 kHz, peaking at −19.6 to −20.0 dB between 594 and 630 MHz.

## Commands

```powershell
python scripts/mismatch_check.py pad_10db data/2026-12-25 "pad_10db_run[12]_*.csv" --thru "thru_check_23[01]*.csv" --band 700e6 900e6
python scripts/mismatch_check.py pad_10db data/2026-12-25 "pad_10db_run[3-6]_*.csv" --thru "thru_check_2[23][25]*.csv" --band 700e6 900e6
python scripts/mismatch_check.py pad_20db data/2026-12-25 "pad_20db_run[12]_*.csv" --thru "thru_check_23[01]*.csv" --band 700e6 900e6
python scripts/mismatch_check.py pad_20db data/2026-12-25 "pad_20db_run[34]_*.csv" --thru "thru_check_2[23][25]*.csv" --band 700e6 900e6
```

The thru patterns pick each slot's two thru checks (slot 4: 23:01 and 23:13;
slot 2: 22:56 and 23:24). The files record their calibration, so the script
finds each record and refuses a mix. Leave out `--band` for 50 kHz to 676 MHz.
