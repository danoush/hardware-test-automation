# 2026-12-16: Calibration records re-checked, a stalled scan, the tinySA's level step

The Dec 15 checks again, after the Dec 16 changes: both electrical delays read
(S11 and S21), all eight tinySA input correction tables in its record, and
`bench_nanovna.py` testable. The runs used the files committed afterwards as
07a5fff. Every number below comes from the files in this folder. Setup and
commands as on Dec 15 ([`../2026-12-15/NOTES.md`](../2026-12-15/NOTES.md)),
plus a second harmonics run (`vna_cw600_rep`).

## Thru checks

| File | Slot | Fingerprint | Worst S21, 50 kHz to 676 MHz | Result |
| ---- | ---- | ----------- | ---------------------------- | ------ |
| `thru_check_175235.csv` | 2 | `0ae4dddd085c` | -0.06 dB at 621 MHz | PASS |
| `thru_check_175306.csv` | 2 | `0ae4dddd085c` | +0.05 dB at 315 MHz | PASS |
| `thru_check_factory_175312.csv` | 0 | `7b0741b17163` | +0.26 dB at 396 MHz | FAIL |

Same fingerprints as Dec 15, and both electrical delays and the S21 offset read
0. The factory calibration's sweep repeats Dec 15's within 0.10 dB at every
point; slot 2's repeats within 0.08 dB up to 676 MHz. The calibration records
stay the Dec 15 files in [`../calibrations/`](../calibrations/), which hold when
each was first seen.

## A stalled scan

The first harmonics attempt (18:12:54; four scans, not part of this record,
kept outside the repo) saved the tinySA's calibration record
([`../calibrations/tinysa_bbe0eba5e603.csv`](../calibrations/tinysa_bbe0eba5e603.csv),
first seen 18:12:54) and the first four harmonics within two seconds, then
stopped on the 5th:

```
TimeoutError: No prompt within 30.0 s after 'scan 999000000 1001000000 201 3' on COM3
```

The tinySA was still sending that scan: its last rows (1000.98 and
1000.99 MHz) arrived as the reply to the `resume` the driver sends after every
scan, so the script ended on a `SyncError` ("out of step") that hid the
timeout. A scan normally takes under half a second (14 in about 6 seconds in
both runs below, and on Dec 14 and 15), so this one ran at least 60 times
slower. The cause is unknown; it is the only stall in six runs of the script
so far. The re-runs needed no change.

## Two runs, five minutes apart

`vna_cw600_rep_181327` (18:13:28 to 18:13:33) and `vna_cw600_cal_181831`
(18:18:31 to 18:18:37). The tinySA's fingerprint is now `bbe0eba5e603`: the
same calibration as Dec 15's `6375f12e94dd`, read with eight tables instead of
six. At 10 dB attenuation:

| Harmonic | dBc, 18:13 | dBc, 18:18 | Dec 15 dBc |
| -------- | ---------- | ---------- | ---------- |
| 1        | 0 (-11.78 dBm) | 0 (-11.75 dBm) | 0 (-11.41 dBm) |
| 2        | -33.66     | -33.66     | -33.66     |
| 3        | -10.03     | -9.53      | -10.03     |
| 4        | -32.88     | -33.38     | -32.88     |
| 5        | -16.69     | -17.19     | -16.69     |
| 6        | -41.19     | -41.19     | -41.69     |
| 7        | -24.16     | -24.66     | -24.66     |

Every line is real in both runs: with 10 dB more attenuation they moved 0 to
1.5 dB relative to the fundamental, against about 10 dB for a line made inside
the analyzer.

## The tinySA reads in 0.5 dB steps

In dBc, every harmonic differs between the two runs by exactly 0 or 0.5 dB.
Within the scans, 1,179 of the 1,600 steps between neighboring points (the 1st,
3rd, 5th and 7th harmonics' windows in both runs) are exact multiples of 0.5
dB, and 419 of the other 421 are off by 3/32 dB. So the readings move in 0.5 dB
steps, with small corrections in 1/32 dB on top (where the 3/32 dB comes from
is unverified). A difference of 0.5 dB between runs is one step, the smallest
change these scans can show. That is also why the Dec 14 and Dec 15 runs can't
reveal what the level calibration changed: they differ by at most 0.6 dB.
