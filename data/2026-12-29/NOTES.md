# 2026-12-29: Slot 1 a day later, and the synthesizer mode

Slot 1 was calibrated warm on Dec 28. The next day, once warm, it read its thru
within 0.01 dB of 0 in every band, so calibrating warm removes the warm offset
above 700 MHz (one day so far). The cold start and the warm restart repeat
Dec 28's. The analyzer's synthesizer mode is ZEETK, which says which board and
band plan this unit has.

Three thru checks on slot 1 (`3e90090552e7`) at 30 Hz (index 131) and the
lowest drive (`power: 0`), code `e53f7ce`, the thru connected throughout, all
`cal_check: expected` and all PASS. The analyzer had been off overnight.

Mean |S21| in dB (`python scripts/thru_trend.py data/2026-12-29 "*.csv"`):

| Check | Time | 50 kHz | 9–297 MHz | 306–675 MHz | 702–900 MHz |
| --- | --- | --- | --- | --- | --- |
| cold, about 15 s after switching on | 10:57:20 | +0.001 | +0.003 | −0.048 | −0.257 |
| warm, 35 minutes on | 11:32:35 | −0.003 | −0.000 | −0.005 | −0.008 |
| after a minute off, 72 minutes in | 12:09:16 | −0.001 | −0.000 | −0.017 | −0.054 |

## Calibrating warm works (one day so far)

- Warm, slot 1 reads −0.008 dB from 702 to 900 MHz and within 0.005 dB of 0
  in the other bands; its points from 702 to 900 MHz span −0.016 to +0.010 dB.
  Slot 4, calibrated partway through a warm-up, reads +0.06 to +0.14 dB there
  when warm. So the Dec 29 warm level matched the one slot 1 was calibrated
  at on Dec 28 within 0.01 dB. Whether it does on other days needs more
  sessions: slot 4's warm readings varied by day, and room temperature, which
  nothing records, is the likely variable.
- Cold, it reads −0.257 dB from 702 to 900 MHz (−0.393 dB at 900 MHz): the
  warm-up seen from the warm end. Cold to warm is +0.249 dB from 702 to 900
  MHz (Dec 28 on slot 4: +0.249 and +0.255) and +0.043 from 306 to 675, with
  the same shape as Dec 28's second cold start (r = +0.993 above 300 MHz,
  0.019 dB rms apart). So the warm-up is the analyzer's: the same size on two
  days and two calibrations.
- The cold check still passed, because the thru limits stop at 676 MHz: worst
  error +0.095 dB at 675 MHz against ±0.15 dB, while 900 MHz read −0.39 dB.

## The warm restart again

- Off for a minute after 72 minutes on, then checked straight away: −0.054 dB
  from 702 to 900 MHz against −0.008 warm, a dip of 0.046 dB, 18% of the
  cold-to-warm change (Dec 28: 0.055 dB, 22%); 0.012 dB from 306 to 675 MHz
  (Dec 28: 0.010). The fast part shows again, a little smaller, and the
  prediction of at most 0.04 dB was low both times. How soon after switching
  on the check ran wasn't noted.
- The thru sat very slightly differently. Below 300 MHz it reads the same as
  warm (−0.000), so the move didn't show; 50 kHz read 0.002 dB above the warm
  check (Dec 28's switch-ons: 0.003–0.008).

## 819 MHz: the Dec 28 prediction had the wrong sign (corrected Dec 30)

- The Dec 28 notes said slot 1's checks should read about 0.07 dB high at
  819 MHz, because its transmission term there is 0.070 dB below its
  neighbors' mean. The firmware stores that term inverted, as
  1 / (thru − isolation), so a term 0.070 dB low means the thru read 0.070 dB
  high while calibrating, and later checks read about 0.07 dB low. Its four
  checks so far read 819 MHz −0.133 (Dec 28 14:13), −0.132 (cold), +0.004
  (warm) and −0.030 dB (restart) off their neighbors' mean: a mean of −0.073.
  These notes first called that a failed prediction; the prediction's sign was
  wrong, not the explanation ([Dec 30](../2026-12-30/NOTES.md)).
- Across all 52 passing thru checks from Dec 15 to Dec 29 the mean offset there
  follows each calibration's term: slot 4's is +0.013 dB off and its checks
  read +0.010 dB over 34 at 100 Hz (+0.036 over 4 at 30 Hz); slot 2's is
  −0.005 and its checks read −0.004 over 8 at 1000 Hz. Single sweeps jump by
  up to ±0.13 dB, so 819 MHz is good to only about ±0.15 dB in any one sweep,
  on any slot.

## The synthesizer mode is ZEETK

- CONFIG → EXPERT SETTINGS → MORE → MODE shows ZEETK. Pressing it steps to
  Si5351, then MS5351, then back to ZEETK, where it was left. No sweep ran in
  another mode.
- From hugen79's NanoVNA-H firmware source (the repository as of Dec 23, 2026,
  not the 1.2.50 tag): the menu's three names are Si5351, MS5351 and ZEETK, and
  ZEETK selects the band table "for board v3.7, the ZeeTK NE602A was used as
  the mixer and the SJWCH5351 as the signal generator". A ZEETK build starts in
  that mode and uses a harmonic threshold of 300,000,110 Hz (the Si5351 and
  MS5351 builds use 290,000,110), which is what this unit reports. So this
  NanoVNA-H is most likely a board v3.7 with an SJWCH5351 synthesizer and
  ZeeTK NE602A mixers; the chip markings weren't checked.
- Each press switches the band table at once: the band edges, the PLL
  multiplier in each band, the codec gains and, at automatic power only, the
  drive strengths (at `power: 0` the set drive applies everywhere). In the
  ZEETK table the fundamental runs to the 300 MHz threshold, the 3rd harmonic
  covers 300–900 MHz with a band edge at 588 MHz (the multiplier steps from 6
  to 4), and the 5th harmonic starts above 900 MHz. The warm-up's climb starts
  near 600 MHz, where both that band edge and the synthesizer's output passing
  200 MHz sit, so this data can't say which matters.
- The mode isn't stored in a calibration slot, and no USB command reads it
  (none in the source; none in this unit's `help`), so the bench script can't
  record it. A calibration used in another mode would pass the flag and
  fingerprint checks; only the thru check could catch it, if the change is big
  enough. Untested. (Tested Dec 30: the other two modes added up to 0.09 dB
  below 676 MHz and still passed the thru check; see
  [the Dec 30 notes](../2026-12-30/NOTES.md).)
- GSG's claims, checked against the source: ZeeTK is the mixer's maker, not a
  clock-generator clone (the generator is the SJWCH5351); the menu swaps band
  tables, not "PLL reset/register-latch sequences" (any chip-specific code is
  chosen when the firmware is built); and Python wouldn't error in another
  mode, right, since the commands are the same.

## Not checked

The LED (red or blue) wasn't checked today.

## What it changes

- The session-start thru check stops at 676 MHz, so it passes a cold
  analyzer. With slot 1 calibrated warm, a thru check to 900 MHz at ±0.15 dB
  would have failed the cold check (−0.39 dB at 900 MHz) and passed the warm
  one (worst −0.016 dB) and the restart (worst −0.087 dB, at 819 MHz).
  Proposed, not done. Later Dec 29: ±0.15 dB leaves little room at 819 MHz,
  which read −0.131 dB in slot 1's warm vetting check on Dec 28, 0.02 dB
  inside it. About ±0.25 dB from 676 to 900 MHz would still fail a cold
  start, but only in its first 3–4 minutes (the cold check's worst point,
  −0.40 dB at 819 MHz, decays with a 6–8 minute time constant), so the
  30-minute rule stays a procedure.
- 819 MHz: leave it out of anything graded tightly, or allow ±0.15 dB there.

## Commands

```powershell
python scripts/thru_trend.py data/2026-12-29 "*.csv"
python scripts/regrade.py thru data/2026-12-29 "*.csv"   # 3 PASS
```
