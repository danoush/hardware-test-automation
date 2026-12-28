# 2026-12-27: Five reconnections of the 10 dB pad, and an analyzer error that moves

Everything ran on slot 4 (`bb6f9564d9b1`, the Dec 25 calibration at the lowest
drive, `power: 0`). Files record `bb44bdd with uncommitted changes`: that's the
Dec 26 code, committed later as `da59785`, so every sweep has `sweep_seconds`.

| Time | Files | IF bandwidth | What |
| --- | --- | --- | --- |
| 01:55:44, 01:56:23 | `thru_check` (two) | 100 Hz | PASS (worst −0.063 and −0.065 dB at 621 MHz); back to back, nothing touched |
| 06:36:58 | `thru_check_before` | 30 Hz | PASS (worst −0.075 dB at 612 MHz) |
| 06:39–07:08 | `pad_10db_30hz_run1` to `run5` | 30 Hz | The 10 dB pad, fully unscrewed and screwed back on (by hand) before each run: FAIL each |
| 07:10:31 | `thru_check_after` | 30 Hz | PASS (worst +0.068 dB at 675 MHz) |

Thru readings are |S21| in dB, where 0 is right. Pad errors are measured loss
minus nominal, so negative means light. Run 2 came 22 minutes after run 1; the
others came 2–3 minutes apart.

## Sweep times

The sweeps took 2.33 and 2.34 s at 100 Hz and 6.97–7.04 s at 30 Hz. The
timeout's estimate is 2.32 and 7.04 s (`sweep_timeout_s()` in
`core/nanovna.py`), so about 3 ms of settling per point fits all three
bandwidths used so far. The analyzer shows bandwidths rounded down, so indexes
129 to 132 all show "30 Hz". Today's 30 Hz, chosen on the screen, was the menu's:
index 131, 30.30 Hz (checked Dec 28). Headers didn't record the index until
Dec 27's code.

## The pad's own reconnection repeats within about 0.02 dB

Runs 2 to 5 (run 1 comes next):

| | Below 300 MHz | 300–676 MHz | 700–900 MHz |
| --- | --- | --- | --- |
| Per point, standard deviation of the 4 runs (median, worst) | 0.015, 0.021 dB | 0.016, 0.023 dB | 0.019, 0.036 dB |
| Band means, lowest to highest | −0.001 to +0.030 | −0.011 to +0.023 | +0.029 to +0.072 |

At 50 kHz all five runs read −0.018 to −0.026 dB. The 100 Hz pairs on Dec 26
were reconnected between runs too, and they agree as closely: about 0.01 dB rms
below 676 MHz, or 0.03 dB for the 1 dB pad. (The 20 dB pad's 0.043 dB from 300
to 676 MHz is mostly noise at 100 Hz.)

## The station changed between run 1 and run 2

Two thru checks back to back (01:55 and 01:56) agree within 0.001 dB rms below
300 MHz, 0.005 dB from 300 to 676 MHz and 0.013 dB above. The checks before and
after the five runs differ by far more:

| After minus before | 50 kHz | Below 300 MHz | 300–676 MHz | 700–900 MHz |
| --- | --- | --- | --- | --- |
| Thru check (mean) | −0.006 | +0.015 | +0.066 | +0.262 |
| Run 1 minus runs 2–5 (the pad's extra loss) | −0.007 | +0.006 | +0.047 | +0.176 |

- Run 1's extra loss has the shape of the thru's change, r = +0.99 from 300 to
  900 MHz, but only 0.65 of its size: fitted point by point, run 1 sits 0.65
  of the change short of runs 2–5, which agree with each other within ±0.03 of
  it. So with the before-check at 0 and the after-check at 1, run 1 (06:39,
  two minutes after the before-check) was already at about 0.35, and runs 2–5
  (07:01–07:08) at 1. It moved over minutes, then held.
- Port 2's reflection didn't change: −40 dB at 50 kHz and −20 dB at 621 MHz,
  before and after.
- The change grows with frequency, from nothing at 50 kHz to 0.39 dB at
  900 MHz (0.26 dB on average from 700 to 900 MHz).

## Every thru check since Dec 25 is the same change in a different amount

Taking the 06:36 check as the reference and today's change (after minus before)
as the pattern, every slot 4 thru check from 300 to 900 MHz equals the
reference plus some amount of the pattern (0 is the 06:36 check, 1 the 07:10
check), to within 0.006–0.016 dB rms (0.025–0.027 dB for Dec 25's, at
1000 Hz):

| Check | IF bandwidth | Amount | 700–900 MHz mean |
| --- | --- | --- | --- |
| Dec 25 23:01, 23:13 | 1000 Hz | 1.35, 1.47 | +0.142, +0.138 dB |
| Dec 26 08:18, 09:47 | 100, 30 Hz | 1.10, 1.15 | +0.081, +0.123 |
| Dec 26 19:37 | 30 Hz | 0.32 | −0.079 |
| Dec 27 01:55, 01:56 | 100 Hz | 0.08, 0.11 | −0.159, −0.152 |
| Dec 27 06:36 | 30 Hz | 0 (the reference) | −0.176 |
| Dec 27 07:10 | 30 Hz | 1.00 | +0.086 |

- One error with one shape, in amounts so far between 0 and about 1.5. It isn't
  the calibration: every run recorded the same fingerprint, and a calibration
  that was simply off would read the same way every time.
- From 300 to 676 MHz it moves the reading by up to about 0.07 dB, below
  300 MHz by under 0.02 dB, and at 50 kHz by under 0.01 dB.
- S11 doesn't carry it. With the thru connected, S11 differs between any two
  checks by up to −36 to −42 dB (as a vector), whether their amounts differ or
  not, with no common shape: that's each thru connection.
- The Dec 26 morning-to-evening change in the pads (0.02–0.08 dB from 300 to
  676 MHz) is this error too: amounts 1.10–1.15 in the morning, 0.32 in the
  evening. The NanoVNA was moved between those sessions; nothing was moved
  during today's test.

## Its shape follows the analyzer's frequency plan

Today's change point by point (the back-to-back pair differs by under 0.003 dB
below 300 MHz and under 0.03 dB above):

| Frequency | Change | What the firmware does there |
| --- | --- | --- |
| 50 kHz | −0.006 dB | |
| 9–255 MHz | +0.013 to +0.016, flat | The synthesizer puts out the measured frequency itself. The firmware's Si5351 table changes bands at 100, 130 and 180 MHz (its MS5351 table at 120 MHz), with no step in the change |
| 261–297 MHz | climbs to +0.029 | The synthesizer runs past 250 MHz |
| 306 MHz | +0.043, a step of about 0.01 dB | Harmonic mode starts (threshold 300 MHz): the synthesizer puts out a third of the measured frequency |
| 306–594 MHz | +0.043 to +0.068 | Its output is 100–200 MHz |
| 603–900 MHz | climbs steadily to +0.385 | Its output passes 200 MHz, the top of the Si5351's rated range (2.5 kHz to 200 MHz, per its datasheet) |

The step at 300 MHz shows in every narrow-bandwidth comparison between a high
and a low amount (+0.007 to +0.016 dB, against 0.001–0.004 dB of scatter around
the fit on each side) and in none between two checks of similar amount
(−0.005 to +0.004 dB). Dec 25's 1000 Hz checks are too noisy above 300 MHz to
show it.

A change in a cable or a joint changes the signal smoothly with frequency, and
the correction passes it through as a smooth change: only the analyzer knows
where it switches to harmonic mode. So the change is in the analyzer's
measurement, and it grows where the synthesizer runs fastest. (The band tables
are in `si5351.c` of DiSlord's NanoVNA-D source; the firmware also has tables
for the compatible MS5351 and SWC5351 chips, with the harmonic switch at the same
300 MHz.
Which chip this unit has and which table it uses are unverified.)

Candidates for what varies it, most likely first:

1. Temperature: the analyzer warming up or cooling. It fits a change that runs
   over minutes and then holds. The low amounts would then come soon after
   power-on (when the NanoVNA was turned on before these checks wasn't noted).
2. The supply: the battery charging or not.
3. A joint or a cable: unlikely now, since neither can make the step at
   300 MHz.

**Dec 28:** a cold-start log confirmed the first: from power-on the error climbs
with a time constant of about 6 minutes and holds after about 20, with the same
shape ([notes](../2026-12-28/NOTES.md)). The log also shows the warm-up changes
nothing below 300 MHz, so the flat +0.013 to +0.016 dB there in the table above
most likely came from reconnecting the thru, not from the analyzer.

## What it leaves standing

- **At 50 kHz it doesn't matter** (under 0.01 dB). So the Dec 26 finding that
  the 1–6 dB pads read 0.1–0.2 dB light there stands.
- **Corrected, the 10 dB pad reads within about 0.1 dB of nominal before and
  after the change.** Runs 2–5, using the after-check's port-2 reflection, are
  worst at −0.08 to −0.10 dB, all at 675 MHz; run 1, using the before-check's,
  at +0.08 dB.
- **Above 676 MHz, readings are good to about ±0.15 dB** unless the amount is
  known. A thru check right before a set of runs shows it, as long as it holds
  still: today it held from 07:01 to 07:10, after moving some time between
  06:37 and 07:01.
- **The 0.4–0.5 dB drop at auto drive (Dec 25) is still well outside this.**

## Commands

```powershell
python scripts/regrade.py thru data/2026-12-27 "thru_*.csv"
python scripts/mismatch_check.py pad_10db data/2026-12-27 "pad_10db_30hz_run[2-5]_*.csv" --thru "thru_check_after_*.csv"
python scripts/mismatch_check.py pad_10db data/2026-12-27 "pad_10db_30hz_run1_*.csv" --thru "thru_check_before_*.csv"
```
