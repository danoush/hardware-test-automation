# 2026-12-17: Scan timing, a second stall, and a scan that missed a line

Setup and command as on Dec 14 ([`../2026-12-14/NOTES.md`](../2026-12-14/NOTES.md)),
with the label `vna_cw600_timing`: the NanoVNA-H on CW 600 MHz (a 200 MHz
square wave) through cable 1, its barrel and the 10 dB pad into the tinySA
(Ultra mode, LNA off), with only the tinySA on USB. The scans were taken with
the stall-fix code, which writes each scan's duration into its header.
`summary.csv` was written before the `scans disagree` check existed, so it
calls the 4th harmonic "near floor" (see below).

## The first attempt stalled before any scan

```
tinySA ULTRA+ ZS406, tinySA4_v1.4-217-gc5dd31f
TimeoutError: No prompt within 30.0 s after 'correction ultra' on COM3
```

It stopped while reading the tinySA's calibration: `info`, `ext_gain 0`,
`leveloffset`, `correction low` and `correction lna` had answered, and
`correction ultra` (a 749-byte reply on Dec 15) didn't. Nothing was saved: no
scan had been taken, and the calibration record is written only once all of it
has been read. The next attempt (17:54), after unplugging and replugging the
tinySA's USB, ran cleanly; on Dec 16 the re-run worked without replugging.

What the firmware source says (tinySA firmware at this unit's commit,
c5dd31f; `main.c` and `sa_cmd.c`, checked Dec 17):

- `correction`, `leveloffset`, `ext_gain` and `info` run directly in the
  shell's thread. `scan`, `resume`, `rbw` and `attenuate` are handed to the
  sweep thread and run between sweeps.
- The shell's thread runs at a higher priority than the sweep thread, so a
  slow sweep can't hold up `correction ultra`.
- A scan's rows are printed only after every point has been measured.

On Dec 16 all but the last three rows of the stalled scan had arrived when the
timeout ran out, so that measurement had finished and its reply stalled. Today
the stalled command doesn't measure anything. Both stalls therefore look like
the reply stalling on the USB link, not the measurement. Whether the tinySA's
side or the laptop's side stalls is unknown. The NanoVNA, read through the
same Windows driver with the same reset-write-read pattern, hasn't stalled in
any session, which leans toward the tinySA's side without proving it. Both
stalls were the first run of a session (two sessions out of four); too few to
call a pattern.

Since Dec 17, a timeout says what had arrived: nothing, part of the echo, or
the echo and how many lines. The firmware echoes each character as it
arrives, so the next stall will show whether the command reached the tinySA.

## The run: 14 scans, 0.34 to 0.54 s each

`vna_cw600_timing_175456` (17:54:57 to 17:55:03). The tinySA's calibration
fingerprint was `bbe0eba5e603`, the same as Dec 16, so no new calibration
record was written.

| Harmonic | Scan at 10 dB, s | Scan at 20 dB, s |
| -------- | ---------------- | ---------------- |
| 1        | 0.42             | 0.42             |
| 2        | 0.42             | 0.34             |
| 3        | 0.43             | 0.36             |
| 4        | 0.54             | 0.34             |
| 5        | 0.47             | 0.47             |
| 6        | 0.47             | 0.47             |
| 7        | 0.48             | 0.48             |

The 14 scans add up to 6.1 s, nearly all of the run's 6 seconds.

At 10 dB attenuation, against Dec 16:

| Harmonic | dBc, Dec 16 18:13 | dBc, Dec 16 18:18 | dBc, Dec 17 |
| -------- | ----------------- | ----------------- | ----------- |
| 1        | 0 (-11.78 dBm)    | 0 (-11.75 dBm)    | 0 (-11.44 dBm) |
| 2        | -33.66            | -33.66            | -33.66      |
| 3        | -10.03            | -9.53             | -9.53       |
| 4        | -32.88            | -33.38            | missed (below) |
| 5        | -16.69            | -17.19            | -16.66      |
| 6        | -41.19            | -41.19            | -41.16      |
| 7        | -24.16            | -24.66            | -24.62      |

Every other harmonic is within 0.5 dB of Dec 16, one step of the tinySA's
readings.

## The 4th harmonic's 10 dB scan missed its line

- The 10 dB scan (`h4_att10db.csv`, 17:54:58, the slowest of the 14 at
  0.54 s) reads -108.8 dBm at 800.000 MHz. Its strongest point is a noise
  point at 800.54 MHz (-96.8 dBm), and its median, -103.4 dBm, sits about
  4 dB below the floor of the other windows (about -99 dBm away from the line
  in today's 2nd-harmonic window and in the 4th's on Dec 16), all across the
  window.
- The 20 dB scan three seconds later (`h4_att20db.csv`) reads -43.8 dBm at
  exactly 800.000 MHz, with the usual shape around it: -33.4 dBc, as in the
  four runs since Dec 14 (-44.3 to -45.1 dBm, measured at 10 dB).
- The 2nd and 6th harmonics, which a change in the NanoVNA's waveform would
  also move, were unchanged within 0.5 dB. The signal was there; the 10 dB
  scan missed it. Why is unknown.

The script's check compared the two scans at the 10 dB scan's strongest
point, which was noise, and called the line "near floor". But more
attenuation can't make a line appear: a real line keeps its level, a product
of overload inside the analyzer drops, and a spur from the analyzer's own
oscillators rises about 10 dB. Here the 20 dB scan reads 64 dB higher at
800 MHz, relative to the fundamental. `analytics/harmonics.py` now has
`scans_disagree()`, which flags any pair of scans that none of those causes
can explain, and `scripts/bench_tinysa.py` marks such a harmonic "scans
disagree" and asks for a re-run. Applied to every `--atten-check` run so far
(Dec 14, Dec 15, Dec 16 twice and today), it flags only this one: every other
harmonic moved between -1.5 and 0 dB relative to the fundamental, and the
fundamental itself between +0.5 and +1.03 dB. The real scans from today and
from Dec 16 are copied into `tests/fixtures/` as test cases.
