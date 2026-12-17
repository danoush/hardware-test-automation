# 2026-12-15: Calibration records, first bench check

The first runs of the calibration records: every sweep and scan now saves a
fingerprint of the calibration that was loaded, and the first run with a new
calibration saves the calibration itself to [`../calibrations/`](../calibrations/).
The code is commit 46fd35a. Every number below comes from the files in this
folder.

## Setup

- Each instrument alone on USB in turn, since the NanoVNA-H and the tinySA
  report the same USB ID.
- Thru checks: the usual session-start thru, cable 1's barrel to cable 2.
- Harmonics: the Dec 14 chain ([`../2026-12-14/NOTES.md`](../2026-12-14/NOTES.md)),
  NanoVNA on CW 600 MHz, tinySA LNA off.
- Earlier that evening the tinySA's level calibration was run from its screen
  (CONFIG > LEVEL CAL, CAL output cabled to the RF input, the step above
  5.42 GHz skipped because it needs an outside source). It ended with a "done"
  message. Its tables from before weren't recorded, so there is nothing to
  compare them with.

```
python scripts/bench_nanovna.py thru_check 2 thru
python scripts/bench_nanovna.py thru_check 2 thru
python scripts/bench_nanovna.py thru_check_factory 0 thru
python scripts/bench_tinysa.py vna_cw600_cal COM3 200 --lna off --atten-check
```

## Thru checks: same flags, different calibrations

| File | Slot | Fingerprint | Worst S21, 50 kHz to 676 MHz | Result |
| ---- | ---- | ----------- | ---------------------------- | ------ |
| `thru_check_232140.csv` | 2 | `0ae4dddd085c` | -0.04 dB at 612 MHz | PASS |
| `thru_check_232257.csv` | 2 | `0ae4dddd085c` | -0.03 dB at 9 MHz | PASS |
| `thru_check_factory_232315.csv` | 0 | `7b0741b17163` | +0.26 dB at 396 MHz | FAIL |

All three report the same six calibration flags; only the fingerprint tells
our calibration from the factory one. The factory calibration also reads
-0.43 dB at 900 MHz; on Nov 19 it read +0.29 dB at 405 MHz and -0.31 dB at
900 MHz. The second slot 2 run found its fingerprint already recorded and saved
no new calibration file. Electrical delay and S21 offset read 0 (this version
read only S11's delay; Dec 16's reads both).

## Calibration records first seen

- `nanovna_0ae4dddd085c.csv` (slot 2, 23:21:40) and `nanovna_7b0741b17163.csv`
  (slot 0, 23:23:15): the five error terms at all 101 points, plus the
  settings.
- `tinysa_6375f12e94dd.csv` (23:39:41): 22 level offsets and six correction
  tables. From Dec 16 the record holds eight tables, so the same calibration
  fingerprints as `bbe0eba5e603` there.

## Harmonics after the level calibration

The 14 scans took about 6 seconds (23:39:42 to 23:39:48). At 10 dB of tinySA
attenuation, with Dec 14 for comparison:

| Harmonic | Level (dBm) | dBc    | Dec 14 dBc |
| -------- | ----------- | ------ | ---------- |
| 1        | -11.41      | 0      | 0          |
| 2        | -45.06      | -33.66 | -33.66     |
| 3        | -21.44      | -10.03 | -10.03     |
| 4        | -44.28      | -32.88 | -33.38     |
| 5        | -28.09      | -16.69 | -17.28     |
| 6        | -53.09      | -41.69 | -41.28     |
| 7        | -36.06      | -24.66 | -25.25     |

With 10 dB more attenuation every line moved 0.5 dB or less relative to the
fundamental, so all seven are real. The 2nd and 3rd match Dec 14 exactly; the
rest differ by 0.4 to 0.6 dB. On Dec 16, two runs five minutes apart differed
by up to 0.5 dB, which is one step of the tinySA's level readings
([`../2026-12-16/NOTES.md`](../2026-12-16/NOTES.md)), so this comparison can't
show what the level calibration changed.
