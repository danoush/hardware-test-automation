# 2026-12-28: A cold-start warm-up log

The analyzer's error above 300 MHz that moved on Dec 26 and 27 is its warm-up.
From power-on it climbs with a time constant of about 6 minutes and holds after
about 20.

Thirteen thru checks on slot 4 (`bb6f9564d9b1`, the Dec 25 calibration at the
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
- The USB cable was in throughout, and the charge LED was on (red), so the
  battery was charging all hour.
- Every check passed the thru limits and recorded `if_bandwidth_index: 39` and
  `sweep_seconds` of 2.29–2.33 s. That's the bench check of `--ifbw`. Files
  record `04eebc9 with uncommitted changes`: the Dec 27 code, committed
  afterwards as `66614a8`.

Mean |S21| in dB, where 0 is right (`python scripts/thru_trend.py data/2026-12-28 "warmup_*.csv"`):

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
  calibration made after the warm-up would read near 0 here.
- Warm readings differ between days: from 702 to 900 MHz, Dec 25's checks read
  +0.142 and +0.138 dB, Dec 26's morning +0.081 and +0.123, and Dec 27's 07:10
  +0.086, against today's +0.060 to +0.077. How long the analyzer had been on
  before those wasn't noted.

## What it changes

- Turn the NanoVNA on at least 20 minutes (three time constants) before
  calibrating or measuring.
- Warm-up is shown; heat as its cause isn't, yet. The battery charged all hour,
  which changes both the temperature and the supply. A warm restart separates
  them: after the analyzer is warm, switch it off for a minute and back on. With
  a 6-minute time constant, a minute off cools it only about 15% of the way, so
  a thermal cause predicts a dip of at most about 0.04 dB from 702 to 900 MHz;
  an effect of switching on predicts today's full −0.18 dB start again.
- The analyzer's menu sets 30 Hz as index 131 (30.30 Hz): after choosing 30 Hz
  on the screen, `bandwidth` printed "bandwidth 131 (30Hz)". So the Dec 26 and
  27 runs at 30 Hz, set on the screen, were at index 131, and since Dec 28
  `--ifbw 30` sets 131 too.
- To calibrate at 30 Hz, choose 30 Hz before measuring the standards: DiSlord's
  source measures them at the set bandwidth if it's narrower than 100 Hz, and at
  100 Hz otherwise (unverified on 1.2.50).

## Commands

```powershell
python scripts/thru_trend.py data/2026-12-28 "warmup_*.csv"
python scripts/regrade.py thru data/2026-12-28 "warmup_*.csv"
```
