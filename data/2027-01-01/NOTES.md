# Jan 1: the µSMU's first bench runs

The first runs of `scripts/bench_usmu.py` on the Undalogic µSMU (COM9), the
day its driver was written (commit 14b9f6c). Three things were checked: an open
output, a shorted output, and the driver stopping a run when a reading goes
over its own current cap. All five files record code_version "764450a with
uncommitted changes": the µSMU code before it was committed.

- **Open output:** the readback sits 6 to 9 mV below the set voltage from 0.1
  to 1 V, and the current stays within 36 nA of zero.
- **Shorted output:** with the hardware limit set to 1 mA, the current held at
  +1.369 to +1.371 mA from 0.1 to 1 V, and at −1.259 or −1.293 mA at 0 V set,
  as in the Dec 31 capture. So the limit holds about 37% above its setting, a
  backstop, which is why the driver checks every reading against its own cap.
- **The driver's cap:** with the cap set to 1.2 mA in a test config, the run
  stopped at its first step (−1.293 mA at 0 V), switched the output off and
  saved no steps, with the reason in the file.
- **The two readings at 0 V are explained** by the firmware's range switching
  (below): the first reading after the current jumps from nanoamps to
  milliamps averages in samples taken on the wrong range.

The clips were apart for the first run and clipped together for the rest.

## The runs

| Time | File | Clips | Steps | What it shows |
|---|---|---|---|---|
| 01:59 | `open_iv_015951` | apart | 0 to 1 V by 0.1 V | readback −2 mV at 0 V, then 6–9 mV low; current −36 to +3 nA |
| 02:01 | `short_iv_fine_020114` | together | 0 to 1 V by 0.1 V | −1.2588 mA at 0 V; +1.3687 mA at 0.1 V, rising to +1.3712 by 0.7 V, then flat |
| 02:01 | `short_iv_020120` | together | 0, 0.5, 1 V | −1.2933, +1.3710, +1.3712 mA |
| 02:06 | `short_iv_020602` | together | 0, 0.5, 1 V | −1.2933, +1.3706, +1.3708 mA |
| 02:11 | `short_iv_stop_021152` | together | 0, 0.5, 1 V | stopped at 0 V: −1.293 mA over a 1.2 mA cap; no steps saved |

Every run used `--limit-ma 1`, the µSMU's own current limit. The first four
ran on the repo's config (cap 5 mA, 0 to 2.5 V); the last on a test config in
`Claude outputs/usmu_strict.toml` with the cap at 1.2 mA. `short_iv_fine` was
recorded under the label `open_iv` (the open run's command, run again with the
clips together) and relabeled the same day, file name and label line; its data
rows are untouched.

With the clips together the readback stays at 3 to 4 mV: the limit holds the
current and the output can't reach the set voltage. At 0 V set, the output's
small negative offset (the open run read −2 mV there, Dec 31 −9 mV)
presumably drives current the other way, into the negative limit.

## Why 0 V reads −1.259 mA in one run and −1.293 mA in the next

Each `CH1:MEA:VOL` answer is the average of 25 samples (`num_oversamples` in
the firmware, "For HW version 10", commit 3fdb824). The firmware picks the
current amplifier's gain from each sample, for the next sample: 176 below
10 µA, 64 from 0.1 to 1 mA, 8 from 1 to 10 mA. After an open run the gain is
176, whose full scale is only 0.466 mA (32767 × 0.125 mV / 49.9 Ω / 176). So
on a short, the first sample clips at 0.466 mA, which sets gain 64 (full scale
1.283 mA); the second clips there and sets gain 8; the other 23 read −1.2933
mA. Their average is −1.2598 mA, against −1.2588 measured today and −1.2592 on
Dec 31, each the first shorted reading after an open run: within 0.1%, so this
model of the firmware fits, though nothing on the bench isolates it. Runs that start with
the gain already at 8 read −1.2933 mA to the last digit (both today's later
runs, and the stop run).

So a reading right after the current jumps across a range is biased toward the
old range. In a gradual sweep, such as a laser diode's, the current rarely
jumps past a range's full scale, so the effect is small; where it matters, a
second reading at the same voltage would be clean. Not yet handled in the
driver.

## Reproduce

```
python -c "from pathlib import Path; from core.iv_file import load_iv; [print(f.name, r) for f in sorted(Path('data/2027-01-01').glob('*.csv')) for r in load_iv(f)[0]]"
```
