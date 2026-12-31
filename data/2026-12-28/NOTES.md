# 2026-12-28: Two warm-up logs, a warm restart and a warm calibration

The analyzer's error above 300 MHz that moved on Dec 26 and 27 is its warm-up.
From power-on it climbs with a time constant of 6–8 minutes and is within
0.01 dB of where it ends up after 20–26 minutes; two cold starts six hours
apart agree within 0.023 dB. A minute off brings back only about a fifth of
it, which fits heat and rules out an effect of switching on. The day ended
with a calibration made warm, in slot 1.

In the morning, thirteen thru checks on slot 4 (`bb6f9564d9b1`, the Dec 25 calibration at the
lowest drive, `power: 0`) at 100 Hz IF bandwidth, one every 5 minutes for an
hour, from a PowerShell loop:

```powershell
for ($i = 0; $i -le 12; $i++) {
    python scripts/bench_nanovna.py ("warmup_{0:D2}" -f $i) 4 thru --ifbw 100
    if ($i -lt 12) { Start-Sleep -Seconds 300 }
}
```

- The NanoVNA was turned on moments before the first check, at 04:47. The thru
  (cable 2's male end on the barrel on cable 1) stayed connected for the whole
  hour, with nothing reconnected.
- The case was touched lightly once, to feel how warm it was, probably between
  checks 2 and 3. Nothing in the data shows it: S11 changed no more between those
  two checks than between any others.
- The USB cable was in throughout, and the charge LED was on (red) at the start
  and at the end, the only times it was checked, so the battery was most likely
  charging all hour.
- Every check passed the thru limits and recorded `if_bandwidth_index: 39` and
  `sweep_seconds` of 2.29–2.33 s. That's the bench check of `--ifbw`. Files
  record `04eebc9 with uncommitted changes`: the Dec 27 code, committed
  afterwards as `66614a8`.

Mean |S21| in dB, where 0 is right (`python scripts/thru_trend.py data/2026-12-28 "warmup_*_0[45]????.csv"`):

| Minutes | 50 kHz | 9–297 MHz | 306–675 MHz | 702–900 MHz |
| --- | --- | --- | --- | --- |
| 0 | +0.012 | +0.016 | −0.025 | −0.177 |
| 5 | +0.009 | +0.015 | +0.004 | −0.047 |
| 10 | +0.009 | +0.015 | +0.016 | +0.016 |
| 15 | +0.008 | +0.016 | +0.027 | +0.056 |
| 20 | +0.008 | +0.016 | +0.031 | +0.076 |
| 26–36 | +0.006 to +0.007 | +0.014 to +0.015 | +0.029 to +0.031 | +0.075 to +0.077 |
| 41–61 | +0.005 to +0.007 | +0.013 to +0.015 | +0.025 to +0.031 | +0.060 to +0.068 |

## The warm-up curve

- From 702 to 900 MHz the mean climbs from −0.18 dB to a final +0.07 dB with a
  time constant of 6.3 minutes. An exponential fits all 13 checks to within
  0.008 dB rms. It's within 0.02 dB of its final value from 15 minutes on.
- From 306 to 675 MHz the same time constant fits, from −0.025 to +0.030 dB.
- From 9 to 297 MHz nothing moves (+0.013 to +0.016 dB all hour). At 50 kHz the
  reading drifts down by 0.005 dB.
- From 20 minutes on, each point repeats within 0.008 dB (median standard
  deviation) from 702 to 900 MHz, 0.004 dB from 306 to 675 MHz and 0.001 dB
  below. The only step bigger than 0.01 dB after that is a 0.017 dB dip at
  41 minutes; from then on it read +0.060 to +0.068 dB, about 0.01 dB below the
  checks before the dip.

## Its shape is the Dec 27 change

Warm (the mean of checks 4 to 12) minus cold (check 0), point by point:

| Frequency | Change |
| --- | --- |
| 50 kHz | −0.005 dB |
| 9–261 MHz | under 0.005 dB |
| 270–297 MHz | climbs to +0.011 |
| 306 MHz | +0.024, a step of 0.009 dB at the 300 MHz switch to harmonic mode |
| 306–594 MHz | +0.02 to +0.07 |
| 603–900 MHz | climbs to +0.39 |

- Above 300 MHz this has the same shape as the Dec 27 change, r = +0.995.
- The step at 300 MHz is 0.009 dB, against under 0.003 dB of scatter around a
  line on each side. Nothing was reconnected during the hour, so it can't be a
  cable or a joint: the change is in the analyzer's measurement.
- Below 300 MHz the warm-up changes nothing. So the +0.015 dB that Dec 27's
  change showed there came from something else, most likely reconnecting the
  thru between the before- and after-checks. Across slot 4's thru checks since
  Dec 25, that band has read from −0.027 dB (Dec 25) to +0.016 dB (today).

## It explains Dec 26 and 27

- Dec 27's 06:36 check read −0.176 dB from 702 to 900 MHz, the same as today's
  first check (−0.177), so it reads like a check taken right after power-on.
  The 01:55 and 01:56 checks (−0.159 and −0.152) read like the first minute or
  two after power-on too.
- Dec 27's run 1 carried about 0.35 of the change from the 06:36 to the 07:10
  check. If 06:36 came about a minute after power-on, today's curve puts run 1
  (two minutes later) at about 0.3 of that change.
- Dec 26's evening check (19:37, −0.079 dB) reads like one about 3 minutes
  after power-on.

## Warm isn't zero

- Warm, slot 4 reads +0.06 to +0.08 dB from 702 to 900 MHz and about +0.03 dB
  from 306 to 675 MHz. So it wasn't calibrated at this warm level. A
  calibration made after the warm-up would read near 0 here (slot 1, below,
  tests that).
- Warm readings differ between days: from 702 to 900 MHz, Dec 25's checks read
  +0.142 and +0.138 dB, Dec 26's morning +0.081 and +0.123, and Dec 27's 07:10
  +0.086, against today's +0.060 to +0.077. How long the analyzer had been on
  before those wasn't noted.

## What it changes

- Turn the NanoVNA on at least 30 minutes before calibrating or measuring: the
  afternoon's cold start (below) was still 0.010 dB short of its final level
  at 26 minutes.
- Warm-up is shown; heat as its cause isn't, yet. The battery charged all hour,
  which changes both the temperature and the supply. A warm restart separates
  them: after the analyzer is warm, switch it off for a minute and back on. With
  a 6-minute time constant, a minute off cools it only about 15% of the way, so
  a thermal cause predicts a dip of at most about 0.04 dB from 702 to 900 MHz;
  an effect of switching on predicts today's full −0.18 dB start again. Done
  that afternoon: the dip was 0.055 dB, bigger than predicted but nothing like
  a fresh start (below).
- The analyzer's menu sets 30 Hz as index 131 (30.30 Hz): after choosing 30 Hz
  on the screen, `bandwidth` printed "bandwidth 131 (30Hz)". So the Dec 26 and
  27 runs at 30 Hz, set on the screen, were at index 131, and since Dec 28
  `--ifbw 30` sets 131 too.
- To calibrate at 30 Hz, choose 30 Hz before measuring the standards: DiSlord's
  source measures them at the set bandwidth if it's narrower than 100 Hz, and at
  100 Hz otherwise (unverified on 1.2.50).

## Afternoon: a second cold start (10:40)

- Before it, the NanoVNA was switched on by accident for 2–5 minutes, plugged
  in, then off for 1 h 20 min, so it started cold. Before the morning's run the
  USB cable was probably in for at least 10 minutes with the analyzer off.
- The same loop, as `warmup_00` to `warmup_11` (10:40–11:36); the restart
  below came before the 13th check. Every check passed and recorded `c1448f0`,
  `if_bandwidth_index: 39` and `sweep_seconds` of 2.32–2.34 s.
- The red LED lights only while the NanoVNA is both plugged in and switched on.
  This time it was off by 11:08 (found during the run), presumably because the
  battery was full. In the morning it was on at the start and at the end, the
  only times it was checked.

Mean |S21| in dB (`python scripts/thru_trend.py data/2026-12-28 "warmup_*_1[01]????.csv"`):

| Minutes | 50 kHz | 9–297 MHz | 306–675 MHz | 702–900 MHz |
| --- | --- | --- | --- | --- |
| 0 | +0.009 | +0.017 | −0.024 | −0.175 |
| 5 | +0.009 | +0.019 | +0.013 | −0.041 |
| 10 | +0.007 | +0.016 | +0.018 | −0.001 |
| 15 | +0.007 | +0.017 | +0.024 | +0.033 |
| 21 | +0.006 | +0.016 | +0.028 | +0.054 |
| 26 | +0.007 | +0.017 | +0.031 | +0.069 |
| 31–36 | +0.005 to +0.006 | +0.015 to +0.016 | +0.031 to +0.032 | +0.071 to +0.073 |
| 41–56 | +0.005 to +0.006 | +0.016 to +0.017 | +0.033 to +0.035 | +0.079 to +0.082 |

- From 702 to 900 MHz the mean climbs from −0.170 to a final +0.079 dB with a
  time constant of 8.4 minutes, fitting all 12 checks within 0.006 dB rms; from
  306 to 675 MHz, 6.6 minutes. Fit the same way, the morning gives 6.4 and
  6.5 minutes.
- The two cold starts agree within 0.023 dB at every matching check from 702 to
  900 MHz, and within 0.010 dB from 306 to 675 MHz. The afternoon's climb lags
  by 0.017–0.023 dB at 10–20 minutes and ends 0.013–0.020 dB higher at 41–56
  minutes. It's within 0.01 dB of its final level from about 26 minutes; the
  morning's was from 20.
- Below 300 MHz nothing moves again (+0.015 to +0.019 dB), and 50 kHz drifts
  down 0.004 dB.
- With the LED off from 11:08 or earlier, the warm level held at +0.069 to
  +0.082 dB from 11:05 to 11:36, a little above the morning's, which most
  likely charged all hour. So the battery charging isn't what holds it there.

## The warm restart (11:42–11:53)

A few minutes after `warmup_11` (11:36:27), the NanoVNA was switched off with
its slide switch for 60 s, timed, and back on, with thru checks right away and
then about 1, 2, 3.5, 5.5 and 10.5 minutes later (`restart_00` to
`restart_05`). How soon after switching on the first check ran wasn't noted,
nor whether the LED came back on.

Mean |S21| in dB, minutes from `restart_00` (`python scripts/thru_trend.py data/2026-12-28 "*_1[01]????.csv"` shows them after the afternoon's log):

| Minutes | 50 kHz | 9–297 MHz | 306–675 MHz | 702–900 MHz |
| --- | --- | --- | --- | --- |
| warm, before (`warmup_11`) | +0.005 | +0.016 | +0.033 | +0.080 |
| 0 | +0.013 | +0.022 | +0.024 | +0.025 |
| 1.1 | +0.010 | +0.021 | +0.030 | +0.051 |
| 2.2 | +0.009 | +0.019 | +0.032 | +0.060 |
| 3.4 | +0.008 | +0.018 | +0.032 | +0.067 |
| 5.5 | +0.007 | +0.017 | +0.033 | +0.072 |
| 10.6 | +0.006 | +0.017 | +0.034 | +0.069 |

- It came back on 0.055 dB low from 702 to 900 MHz (0.010 dB from 306 to
  675): about a fifth (22%) of the 0.255 dB climb from cold. Both cold starts
  began at −0.17 to −0.18 dB. So switching on doesn't start the warm-up over:
  the analyzer kept most of its warmth through a minute off, as heat would. An
  effect of switching on (a setting the firmware makes at power-on, say) would
  have started it from the bottom again.
- The morning's prediction, a dip of at most about 0.04 dB, was short, because
  it assumed one time constant. The recovery shows a second, faster one: back
  to the warm level with a time constant of 1.4 minutes (1.1 minutes from 306
  to 675 MHz), fitting all six checks within 0.0014 dB rms, against 6–8
  minutes from cold. If each part cools as fast as it heats, a minute off cools
  a 1.4-minute part about half way and a 6–8-minute part about an eighth, and a
  0.055 dB dip makes the fast part a fifth to a quarter of the whole climb.
  Checks 5 minutes apart can't show it from cold: it's over by the second
  check. Which parts heat that fast and that slowly isn't known (a guess: a
  chip itself, then the board and the case around it). And since the first
  check came some seconds after switching on, the dip at switch-on was at least
  0.055 dB.
- It settled at +0.069 to +0.072 dB, 0.008–0.011 dB below the checks before the
  restart. The warm level wanders by about that much within a session: the
  morning's dropped 0.017 dB at 41 minutes and stayed there.
- Below 300 MHz the restart did something small the cold starts didn't: 9–297
  MHz read +0.022 dB at first, 0.005 above its warm level, and settled within
  about 5 minutes (the cold starts read within 0.003 dB of their warm level
  from the first check). At 50 kHz every switch-on reads 0.003–0.008 dB high at
  first, cold or warm, and drifts down over the first few minutes. Cause
  unknown; both are a few thousandths of a dB.

## Slot 1: a calibration made warm (14:00–14:13)

- With the lowest drive (P2, `power: 0`) and 30 Hz chosen on the screen first,
  SOLT plus isolation at the cable ends into slot 1, in place of its old
  calibration with another barrel. Whether the analyzer stayed on from the
  restart to the calibration wasn't noted; if it did, it had been on for over
  two hours. The record, `data/calibrations/nanovna_3e90090552e7.csv`, shows
  `power: 0` and `if_bandwidth_index: 131`.
- The first save skipped DONE, and the bench script refused the slot before
  sweeping, saying to press DONE, then save: the Dec 25 advice on a real
  mistake.
- `thru_check 1 thru --ifbw 30` at 14:11:29 ran with the LOAD still on from
  calibrating, not the thru: FAIL, worst error +120.324 dB at 144.042 MHz. Its
  S21 is the isolation floor, −61 to −120 dB (band means −95.4, −101.4, −74.1
  and −66.8 dB). Like Dec 23's checks with a pad left on, the check caught the
  setup; the file stays here, and a thru-check chart must leave it out by name.
  The script then said to recalibrate; since this session it says to check the
  setup first (`vetting_advice` in `scripts/bench_nanovna.py`).
- With the thru connected, at 14:13:00: PASS (worst error −0.007 dB at 486
  MHz), `cal_check: new`, fingerprint `3e90090552e7`, and the entry it printed
  is now in `config/calibrations.toml`. Every band reads within 0.002 dB of 0
  (−0.001, −0.002, +0.000 and −0.001 dB). Port 2's reflection is as before:
  −40.4 dB at 50 kHz, −20.1 dB at its worst, at 621 MHz.
- One point is off: 819 MHz reads −0.131 dB, while every other point from 702
  to 900 MHz reads −0.005 to +0.021. That point is rogue in every thru check:
  across the 49 passing thru checks from Dec 15 to Dec 28 it sits a median 0.046 dB off
  its neighbors' mean, either way, against 0.006 dB for a typical point in that
  band, and narrowing the IF bandwidth doesn't help (0.051 dB at 1000 Hz, 0.038
  at 100 Hz, 0.050 at 30 Hz). So it's something at that frequency, not noise
  (a spur close to the IF would act like this; unverified). And slot 1 caught
  it while calibrating: its transmission term at 819 MHz is 0.070 dB below its
  neighbors' mean, against 0.005–0.013 dB in the other three calibrations. The
  firmware stores that term inverted, so later thru checks on slot 1 should
  read about 0.07 dB low there on average (corrected Dec 30: this said "high";
  they do read about 0.07 dB low, see [the Dec 30 notes](../2026-12-30/NOTES.md)).
  By contrast 315 MHz, the noisy point on Nov 19, sits 0.040 dB off its
  neighbors at 1000 Hz in these checks and is quiet at 100 and 30 Hz
  (0.002–0.004 dB).
- Reading 0 right after calibrating is what a calibration usually does, warm or
  not: its own thru was measured minutes before. (Corrected Dec 31: not every
  one. Slot 4's vetting check on Dec 25, at 1000 Hz, read +0.142 dB from 700 to
  900 MHz minutes after calibrating; cause unknown.) The test comes in a later session:
  warm, slot 1 should read near 0 from 702 to 900 MHz if the warm level repeats
  from day to day. Slot 4's warm checks have read +0.06 to +0.14 dB there on
  different days, so slot 1's warm readings across sessions measure that
  day-to-day spread directly.

## Commands

```powershell
python scripts/thru_trend.py data/2026-12-28 "warmup_*_0[45]????.csv"   # the morning
python scripts/thru_trend.py data/2026-12-28 "*_1[01]????.csv" --plot docs/warmup_dec28.png   # the afternoon and the restart
python scripts/thru_trend.py data/2026-12-28 "thru_check_14*.csv"   # slot 1's two checks
python scripts/regrade.py thru data/2026-12-28 "*.csv"   # 32 PASS, 1 FAIL (the LOAD left on)
```

File names end in the time saved (HHMMSS), and the four `?` make a pattern
match the hour: `"*_1[01]*.csv"` would also take the morning's checks numbered
10 and 11.
