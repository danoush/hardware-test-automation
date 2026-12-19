# 2026-12-18: A late scan on purpose, and two clean runs

## A late scan, on purpose

A real stall can't be made on demand, but the driver's path for one can.
`Claude outputs/force_late_scan.py` (a local check, not in the repo) opens the
tinySA with a 0.3 s timeout, sets RBW 30 kHz and 10 dB attenuation, and asks
for one 201-point scan of 999 to 1001 MHz, which takes about 0.45 s:

```
TimeoutError: No prompt within 0.3 s after 'scan 999000000 1001000000 201 3' on COM3: the echo and 0 more lines arrived
  note: The scan finished 0.2 s after the timeout: 201 more lines arrived late.
```

- The echo came at once, and no rows arrived before the timeout: the firmware
  prints a scan's rows only after measuring every point, as its source says
  (see [`../2026-12-17/NOTES.md`](../2026-12-17/NOTES.md)).
- The driver waited out the 201 late rows, sent `resume` in step, and raised
  the timeout with its note, as the Dec 17 code intends.

## Two runs of the harmonics script

Setup and command as on Dec 14 ([`../2026-12-14/NOTES.md`](../2026-12-14/NOTES.md)),
with the label `vna_cw600_check`. The tinySA's RF connector was found loose
while setting up and was tightened. After the first run (17:05:44 to 17:05:50)
the 10 dB pad looked slightly loose, so it was retightened and the script run
again (17:22:43 to 17:22:49).

At 10 dB attenuation:

| Harmonic | dBc, 17:05     | dBc, 17:22     | dBc, Dec 17    |
| -------- | -------------- | -------------- | -------------- |
| 1        | 0 (-11.81 dBm) | 0 (-11.72 dBm) | 0 (-11.44 dBm) |
| 2        | -33.66         | -33.66         | -33.66         |
| 3        | -9.53          | -9.53          | -9.53          |
| 4        | -33.38         | -32.84         | missed         |
| 5        | -17.19         | -16.66         | -16.66         |
| 6        | -41.19         | -41.16         | -41.16         |
| 7        | -24.16         | -24.13         | -24.62         |

- Every line is real in both runs, and the new check found no pair of scans
  that disagree. With 10 dB more attenuation the lines moved -0.4 to +0.5 dB
  relative to the fundamental in the first run and -1.5 to -0.5 dB in the
  second.
- The two runs agree within one 0.5 dB step in dBc and within 0.63 dB in
  absolute level, so the slightly loose pad made no difference these scans can
  show.
- The 4th harmonic read -45.19 and -44.56 dBm at 10 dB attenuation, in line
  with Dec 14 to 16 (-44.3 to -45.1 dBm).
- Every scan took 0.34 to 0.48 s. No stall this session: both stalls so far
  came on a session's first run, now 2 sessions out of 5.
- The calibration fingerprint was `bbe0eba5e603`, unchanged.

## What this says about Dec 17's missed line

A loose connector doesn't fit it. On Dec 17 the scans a second before and
after the bad one read normally, and the bad scan's floor sat about 4 dB below
the analyzer's usual floor. That floor is the analyzer's own noise (it rises
10 dB when 10 dB of attenuation is added), so nothing outside the analyzer can
lower it. And today a slightly loose pad changed nothing measurable. The cause
is still unknown.
