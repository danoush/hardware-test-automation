# 2026-12-30: Two cold starts, a fan on the analyzer, and the synthesizer modes

A small fan on the analyzer's case for ten minutes lowered its 702–900 MHz
reading by 0.015 dB, with the warm-up's shape, and the reading came back within
0.001 dB once the fan was off: changing the temperature moves it, which is the
strongest evidence yet that the drift is heat. Two cold starts repeat the
warm-up's size. Switching the synthesizer MODE on the screen away from ZEETK
adds up to 0.09 dB below 676 MHz, in the bands where the other tables differ,
and every one of those sweeps passes the thru check. And 819 MHz: the Dec 28
prediction had the wrong sign; corrected, slot 1's own thru term explains why
that point reads low.

29 thru checks on slot 1 (`3e90090552e7`) at 30 Hz (index 131) and the lowest
drive (`power: 0`), all `cal_check: expected`, all PASS, battery 4159–4192 mV,
sweeps 6.94–7.04 s. Code `388fb80`; from 22:17 on the headers say "with
uncommitted changes", which was the uncertainty budget's files, not yet
committed then.

Mean |S21| in dB (`python scripts/thru_trend.py data/2026-12-30 "*.csv"`):

```
Calibration 3e90090552e7: 29 thru checks, 2026-12-30 19:28:30 to 23:29:13; mean |S21| in dB, 0 is right
time      minutes  IF bandwidth  result       50 kHz     <300 MHz  300-676 MHz  700-900 MHz
19:28:30      0.0         30 Hz  PASS         -0.007       -0.004       -0.052       -0.215
20:45:26     76.9         30 Hz  PASS         -0.004       +0.001       -0.048       -0.235
22:17:53    169.4         30 Hz  PASS         -0.007       -0.001       -0.002       +0.021
22:19:00    170.5         30 Hz  PASS         -0.007       -0.001       -0.002       +0.025
22:20:07    171.6         30 Hz  PASS         -0.007       -0.001       -0.002       +0.024
22:23:21    174.8         30 Hz  PASS         -0.008       -0.002       -0.003       +0.021
22:24:27    175.9         30 Hz  PASS         -0.008       -0.003       -0.004       +0.016
22:25:34    177.1         30 Hz  PASS         -0.009       -0.003       -0.006       +0.010
22:26:41    178.2         30 Hz  PASS         -0.009       -0.004       -0.007       +0.010
22:27:48    179.3         30 Hz  PASS         -0.010       -0.004       -0.007       +0.009
22:28:54    180.4         30 Hz  PASS         -0.010       -0.004       -0.009       +0.005
22:30:01    181.5         30 Hz  PASS         -0.010       -0.004       -0.009       +0.012
22:31:08    182.6         30 Hz  PASS         -0.010       -0.004       -0.009       +0.009
22:32:15    183.8         30 Hz  PASS         -0.009       -0.003       -0.008       +0.008
22:33:22    184.9         30 Hz  PASS         -0.009       -0.003       -0.007       +0.009
22:34:41    186.2         30 Hz  PASS         -0.009       -0.003       -0.007       +0.009
22:35:47    187.3         30 Hz  PASS         -0.009       -0.003       -0.007       +0.016
22:36:54    188.4         30 Hz  PASS         -0.008       -0.002       -0.005       +0.016
22:38:01    189.5         30 Hz  PASS         -0.008       -0.002       -0.003       +0.018
22:39:07    190.6         30 Hz  PASS         -0.008       -0.001       -0.003       +0.020
22:40:14    191.7         30 Hz  PASS         -0.008       -0.002       -0.002       +0.023
22:41:21    192.8         30 Hz  PASS         -0.008       -0.002       -0.002       +0.021
22:42:27    193.9         30 Hz  PASS         -0.009       -0.003       -0.002       +0.021
22:43:34    195.1         30 Hz  PASS         -0.009       -0.003       -0.002       +0.023
22:44:41    196.2         30 Hz  PASS         -0.009       -0.003       -0.002       +0.022
23:25:18    236.8         30 Hz  PASS         -0.008       -0.002       -0.004       +0.001
23:27:48    239.3         30 Hz  PASS         -0.009       -0.002       -0.002       +0.016
23:28:29    240.0         30 Hz  PASS         -0.010       -0.004       +0.001       -0.005
23:29:13    240.7         30 Hz  PASS         -0.009       -0.003       -0.007       -0.005
```

The first two are the cold checks, 22:17–22:44 the fan test (three checks
with the fan off, ten with it on, ten after), and 23:25–23:29 the MODE test
(ZEETK, Si5351, MS5351, ZEETK). Each time is the end of that check's sweep.

## The cold starts

- 19:28:30 and 20:45:26 read −0.215 and −0.235 dB from 702 to 900 MHz (−0.33
  and −0.36 dB at 900 MHz). How long after switching on they ran, and how long
  the analyzer had been off before 20:45, weren't noted. Both passed: the thru
  limits stop at 676 MHz, where they read +0.087 and +0.093 dB.
- Against the evening's warm level (+0.023 dB, the fan test's first three
  checks), the climb is 0.238 and 0.258 dB (Dec 28: 0.249 and 0.255; Dec 29:
  0.249). Five cold starts on three days: 0.24–0.26 dB.
- 19:28:30 was the first bench run to print "Battery: 4161 mV" and record
  `battery_mv`.

## The fan test

- The fan sat on a notebook beside the analyzer, propped and angled upward,
  so not pointed straight at it. It was switched on just before the second
  block of checks and off just before the third; the times weren't noted.
- 702–900 MHz: +0.023 dB before (three checks), +0.009 with the fan on (the
  last six), +0.022 after (the last five): a dip of 0.015 dB, 6% of a cold
  start's climb, that came back within 0.001 dB. 864–900 MHz: +0.044 to
  +0.025. 300–676 MHz: −0.002 to −0.008 and back to −0.002.
- How fast: fitted as one exponential each way, about 1.5 minutes to cool with
  the fan on (0.0018 dB rms) and 2.6 minutes to warm back after (0.0012 dB
  rms). The fits put the switch-on within seconds of the second block's start:
  its first check had barely moved. Had the fan been on since the end of the
  first block, the cooling time constant would be 6 minutes, but that fits
  worse (0.0027 dB rms). Faster with the fan on is what forced air does: a
  time constant is heat capacity over the rate of heat loss, and the fan
  raises the loss. Both are the fast part the warm restarts showed (1.4
  minutes, Dec 28), not the 6–8 minutes of a cold start.
- The shape: point by point, the change with the fan on correlates with the
  warm-up's change run backwards at r = +0.94 above 300 MHz (+0.96 over all
  points), whether the warm-up change is Dec 29's or either of tonight's
  cold-to-warm. Fitted above 300 MHz, it's 4.1% of the warm-up's change plus a
  flat −0.004 dB.
- Not the cables: cooled copper loses less, which would raise S21, and the
  reading fell.
- Below 300 MHz a smaller change the warm-up doesn't make: −0.0024 dB at
  50 kHz, sloping to −0.004 at 297 MHz, against 0.0002 dB of noise per point.
  The warm-up leaves 9–297 MHz flat (Dec 28). It came back only about halfway
  (−0.0015 dB after) and kept wandering. Too big for the cables at 50 kHz,
  where their whole loss is tiny, so it's something in the analyzer that the
  fan cools and the warm-up doesn't change; unknown.
- What it shows: a change of temperature from outside moved the reading the
  way the warm-up does, with its shape, and it came back when the temperature
  did. Earlier evidence was observed; this was caused. The analyzer's
  temperature itself still isn't measured.
- Measured from the saved sweeps with NumPy in a scratch analysis (the mean
  of each group of checks, their difference point by point, Pearson r against
  `thru_check_warm_113235` minus `thru_check_cold_105720` from Dec 29), not
  yet a repo script.

## Forty minutes later

At 23:25, the first MODE check (still ZEETK), 702–900 MHz read +0.001 dB:
0.021 lower than at 22:44, again with the warm-up's shape (r = +0.97 above 300
MHz; 10% of a cold start). From 300 to 676 MHz it moved 0.0015 dB, below 300
MHz 0.0004. The fan was off and the analyzer stayed on, unmoved, the whole
time (it had been on since about 90 minutes before the fan test), but a window
was open a crack, so the room may have cooled (Dec 31; no temperature was
measured). The size fits that: 0.021 dB is about a tenth of a cold start's
0.25 dB and about 1.4 times the fan's 0.015 dB, in the same direction as both.
If the warm-up is the case warming several degrees above the room (unmeasured),
a tenth of it is a few tenths of a degree to a degree. A thermometer on the
case and one in the room, logged with each check, would settle it.

## The synthesizer modes

(Since Dec 31 these four checks are the MODE signatures of
`scripts/thru_diagnose.py`, which names a wrong MODE from a thru check:
[`docs/thru_diagnosis.md`](../../docs/thru_diagnosis.md).)

- Four checks two minutes apart, MODE switched on the screen (CONFIG → EXPERT
  SETTINGS → MORE → MODE) between them, no SAVE CONFIG, left on ZEETK. The two
  ZEETK checks agree within 0.005 dB rms above 300 MHz (0.058 dB at 819 MHz).
- Each other mode against the mean of the two ZEETK checks, in the bands of
  the firmware's tables:

| Band | ZEETK's table | Si5351: table, then error | MS5351: table, then error |
| --- | --- | --- | --- |
| 300–400 MHz | multiplier 6, gain 5 | 6, gain 40: +0.002 dB mean | 8, gain 20: +0.011 mean, up to +0.021 at 396 MHz |
| 400–460 MHz | 6, gain 5 | 6, gain 40: +0.002 | 6, gain 20: +0.009 |
| 460–588 MHz | 6, gain 5 | 4, gain 40: −0.014 to −0.034 at most points from 468 to 540 MHz, +0.094 at 585 MHz | 6, gain 20: +0.009 |
| 588–676 MHz | 4, gain 5 | 4, gain 40–50: +0.017 | 4, gain 30: −0.003 |
| 676–900 MHz | 4, gain 5 | 4, gain 50: +0.015 (819 MHz left out) | 4, gain 30: −0.004 |

- The tables are from hugen79's NanoVNA-H source (the repository as of Dec 23,
  2026, not the 1.2.50 tag): the PLL multiplier the synthesizer uses in each
  band and the codec's gain setting. At `power: 0` the tables' drive column
  isn't used. The errors sit where a mode's table differs from ZEETK's, the
  table the calibration was made under, and they're largest where the
  multiplier differs: Si5351 from 460 to 588 MHz, MS5351 from 300 to 400 MHz.
  Where only the gain differs, 0.002–0.017 dB.
- Every one passed the thru check: the worst, +0.088 dB of gain at 585 MHz
  (`regrade`), is inside ±0.15. Band means hide it too: Si5351's 300–676 MHz
  mean moved +0.003 dB. A wrong MODE passes the flags, the fingerprint (MODE
  isn't in the calibration) and the thru check, and no USB command reads it.
  What would catch it: comparing each session's warm check point by point with
  the last one (0.094 dB at 585 MHz against about 0.003 dB of repeatability
  there). Until then, MODE stays on ZEETK.
- What it doesn't show: which chips are on the board. A calibration made under
  one table reads right under that table and off under the others on any
  board.
- GSG's claims, checked: its numbers were right (|S21| 0.9952 at 468 MHz,
  1.0101 at 585 MHz, 1.00196 at 396 MHz in MS5351). Wrong: that the sweeps
  "prove" the board is a v3.7 with an SJWCH5351 (see above); "overdrives" and
  "drive table" (at `power: 0` the drive is the one set, in every mode); and
  "your ±0.15 dB tolerance check catches localized band-table anomalies
  immediately" (it passed all four). Right that band means hide localized
  errors. And "cal_fingerprint intact" says nothing about the mode: the
  fingerprint can't change with it. What shows ZEETK came back is the last
  check matching the first.

## 819 MHz: the Dec 28 prediction had the wrong sign

- The firmware stores the transmission term inverted, Et = 1 / (thru −
  isolation), and corrects S21 by multiplying by it (DiSlord's NanoVNA-D
  source, July 2026, `eterm_calc_et`: "CAUTION: Et is inversed for
  efficiency"; `core/calibration.py`'s docstring says the same). Slot 1's
  stored term at 819 MHz is 0.070 dB below its neighbors' mean, so its thru
  read 0.070 dB high while it was calibrated, and later checks should read
  about 0.07 dB low there. The Dec 28 notes predicted "high", and Dec 29
  called the prediction failed.
- On slot 1 at 30 Hz, 33 checks from Dec 28 to Dec 30 read 819 MHz −0.073 dB
  off their neighbors' mean on average (sd 0.047, −0.138 to +0.004). The other
  calibrations follow their own terms the same way: slot 4's is +0.013 dB and
  its 34 checks at 100 Hz read +0.010 (4 at 30 Hz: +0.036); slot 2's is −0.005
  and its 8 checks read −0.004.
- So a jump frozen into the thru term while calibrating explains each slot's
  offset there. The scatter from sweep to sweep (sd 0.045–0.056 dB at 30, 100
  and 1000 Hz alike, so not ordinary noise) is what got frozen in, and it
  stays: one sweep at 819 MHz is good to about ±0.15 dB.
- A second, smaller noisy point: 144 MHz scatters by 0.007 dB (sd) from sweep
  to sweep against 0.001 dB for 126 MHz, and it's the worst graded point of
  several of tonight's checks (up to 0.017 dB).

## The budget's warm checks

`fan_before_0_221753` (92 minutes after the 20:45 cold check) is now slot 1's
second warm check in `config/uncertainty.toml`, in place of Dec 28's check
from 14:13, made minutes after calibrating: a calibration usually reads its
own thru near 0 then, so it said little about a later session (slot 4's Dec 25
vetting check, at 1000 Hz, is an exception: +0.142 dB from 700 to 900 MHz,
cause unknown). From 50 kHz to 676 MHz
U moved by at most 0.002 dB (0.053–0.058 dB corrected, TUR 1.7–1.9:1); at 819
MHz it fell from 0.43–0.46 to 0.25–0.32 dB.

## Not checked

- The LED (red or blue).
- What happened between 22:45 and 23:25.
- The fan's distance and airflow on the case; the room's temperature.

```powershell
python scripts/thru_trend.py data/2026-12-30 "*.csv"
python scripts/thru_trend.py data/2026-12-30 "fan_*.csv" --plot "$env:TEMP\fan_dec30.png"   # the fan test drawn; no hardware needed
python scripts/regrade.py thru data/2026-12-30 "*.csv"   # 29 PASS
python scripts/uncertainty_budget.py slot1
```
