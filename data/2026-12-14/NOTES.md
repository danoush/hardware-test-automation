# 2026-12-14: NanoVNA-H harmonics on the tinySA Ultra+, first automated run

`scripts/bench_tinysa.py` repeated the Dec 9 harmonic measurement
([`../2026-12-09/NOTES.md`](../2026-12-09/NOTES.md), sections 1 and 2) with one
command. Every number below comes from the saved scans in
[`vna_cw600_032328/`](vna_cw600_032328/) and its `summary.csv`.

## Setup

- The Dec 9 cabled chain: NanoVNA-H port 1, cable 1 with its barrel, the
  Nooelec 10 dB pad, the tinySA's short SMA cable, then the tinySA's RF input.
  Cable 2 stayed on port 2.
- NanoVNA on CW 600 MHz, which makes a 200 MHz square wave.
- tinySA Ultra+ ZS406, firmware tinySA4_v1.4-217-gc5dd31f, Ultra mode on, LNA
  off (set on the screen). Levels are as displayed: the 10 dB pad is not added
  back.

```
python scripts/bench_tinysa.py vna_cw600 COM3 200 --lna off --atten-check
```

The script set RBW 30 kHz and scanned a 2 MHz window of 201 points, 10 kHz
apart, around each of the first seven harmonics: first at 10 dB of tinySA
attenuation, then all seven again at 20 dB. The 14 scans took about 6 seconds
(03:23:28 to 03:23:34).

## Harmonic levels at 10 dB attenuation

| Harmonic | Frequency (MHz) | Level (dBm) | dBc    | Dec 9, 10 dB attenuation (dBm) |
| -------- | --------------- | ----------- | ------ | ------------------------------ |
| 1        | 200.000         | -11.22      | 0      | -12.3                          |
| 2        | 400.000         | -44.88      | -33.66 | -46.9                          |
| 3        | 600.000         | -21.25      | -10.03 | -21.3                          |
| 4        | 800.000         | -44.59      | -33.38 | -45.2                          |
| 5        | 1000.000        | -28.50      | -17.28 | -29.1                          |
| 6        | 1200.000        | -52.50      | -41.28 | about -53                      |
| 7        | 1400.000        | -36.47      | -25.25 | -36.5                          |

The odd harmonics match Dec 9 within 0.6 dB. The fundamental reads 1.1 dB
higher and the even harmonics 0.5 to 2 dB higher; the even ones wandered by
3 dB on Dec 9.

## Attenuation check, 10 to 20 dB

| Harmonic | Move relative to the fundamental (dB) | Above the floor at 20 dB (dB) | Verdict   |
| -------- | ------------------------------------- | ----------------------------- | --------- |
| 1        | 0 (reference)                         | 68.5                          | reference |
| 2        | -0.50                                 | 44.5                          | real      |
| 3        | -1.00                                 | 62.5                          | real      |
| 4        | -0.50                                 | 45.5                          | real      |
| 5        | -0.50                                 | 59.5                          | real      |
| 6        | -0.28                                 | 38.2                          | real      |
| 7        | 0.00                                  | 53.5                          | real      |

A line made inside the analyzer would move about 10 dB; none moved more than
1 dB. The fundamental itself read 0.5 dB higher at 20 dB, so the internal
attenuator's step isn't exactly 10.0 dB at 200 MHz.

## The parse error on the first attempt

The first attempt (folder `vna_cw600_031843`, 03:18:43; it holds only the
first scan and isn't part of this record) stopped on row 134 of the 2nd
harmonic's scan:

```
400330000 -:.000000e+01 0.000000000
```

The level is -100.0 dBm. Most likely the firmware's formatter rounds a value
just above -100 up to a mantissa of 10 and prints that digit as ':', the
character after '9' in ASCII. `parse_scan` refused the row instead of skipping
it. It now reads `-:` as `-10` (a fix suggested by Gemini, with a test), and
the second attempt ran clean. Readings of exactly -100.0 dBm are common when
the floor sits near -100 dBm: 8 of the 201 points in the 6th harmonic's scan at
10 dB.

## What else the scans show

- **Frequencies.** At 10 dB, every peak fell on its exact 10 kHz point,
  n × 200.000 MHz (at 20 dB the 3rd peaked one point high, at 600.010 MHz). The
  7th within 5 kHz of 1400 MHz puts the NanoVNA's and tinySA's frequency
  references within about 4 ppm of each other. Dec 9's wide sweeps, with
  points about 3 MHz apart, read the peaks up to 0.9 MHz off.
- **The analyzer's own noise floor.** In the 2nd and 6th harmonics' windows,
  the median level rose 10.0 and 9.5 dB with 10 dB more attenuation. The
  tinySA corrects its display for the attenuator, so its own noise, referred
  to the input, rises dB for dB: these medians are the analyzer's floor, about
  -99.7 dBm in 30 kHz at 10 dB attenuation.
- **Near strong lines, the floor is the signal's own skirt.** The median
  barely moved in the fundamental's window (+1.0 dB), the 3rd's (+2.0) and the
  5th's (+2.8). There it is set by the line itself (its phase noise and the
  RBW filter's shape), which follows the signal, not the attenuator.
- **Noise figure, roughly.** Thermal noise in 30 kHz is -174 dBm/Hz +
  10·log10(30 000) = -129.2 dBm. The floor sits about 30 dB above that, so the
  tinySA's noise figure is about 30 dB with 10 dB of attenuation in, and about
  20 dB at 0 dB, give or take a few dB: a median of noise readings sits up to
  1.6 dB under the noise power, and the RBW filter's noise bandwidth isn't
  exactly 30 kHz.
- **Duty cycle, inferred.** The 2nd and 4th harmonics are equal (-33.7 and
  -33.4 dBc). A square wave whose duty cycle is off 50% by δ has every even
  harmonic at about π·δ of the fundamental, the same for each, so -33.5 dBc
  means δ ≈ 0.67%: a duty cycle of about 50.7% (or 49.3%), with the high and
  low halves differing by about 67 ps at 200 MHz. Unequal rise and fall times
  would instead make the 4th stronger than the 2nd (about 6 dB, to first
  order). The 6th sits
  8 dB lower, in line with the 5th and 7th falling 3.3 and 8.4 dB below a
  square wave's 1/n (finite edge speed and the response above 1 GHz). This is
  an inference from levels, not a time-domain measurement.
