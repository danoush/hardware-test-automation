# 2026-12-26: All six pads at the lowest drive, at 100 Hz and 30 Hz IF bandwidth

Everything ran on slot 4 (`bb6f9564d9b1`, the Dec 25 calibration at the lowest
drive, `power: 0`), with the usual thru setup. The IF bandwidth was set on the
analyzer, 100 Hz in the morning and 30 Hz in the evening (the menu's 30 Hz is
index 131, 30.30 Hz, checked Dec 28). It isn't stored with a
calibration slot, so `recall 4` left it as set (in DiSlord's firmware source it's
an analyzer-wide setting), and every header records it. Morning files record
code `bb44bdd`. Evening files say `bb44bdd with uncommitted changes`: a fixed
25 s serial timeout, since replaced by one that follows the IF bandwidth.

| Time | Files | IF bandwidth | What |
| --- | --- | --- | --- |
| 08:18:41 | `thru_check_081841` | 100 Hz | PASS (worst −0.053 dB at 675 MHz up to 676 MHz) |
| 08:20–09:03 | `pad_<N>db_100hz_run1`, `run2` for each pad | 100 Hz | Every pad FAIL; each pad unscrewed and screwed back on between its two runs |
| 09:47:53 | `thru_timeout_test_094753` | 30 Hz | PASS (worst −0.091 dB at 675 MHz); a 30 Hz sweep finished inside the old 10 s timeout |
| 19:37:54 | `thru_timeout_test_193754` | 30 Hz | PASS (worst +0.038 dB at 621 MHz) |
| 19:55–21:21 | `pad_<N>db_30hz_run1`, `run2` for each pad | 30 Hz | Every pad FAIL; every pad but the 1 dB stayed connected between its two runs |

Errors below are measured loss minus nominal, in dB: negative means the pad
reads light (less loss than nominal).

- The morning files were saved as `pad_<N>db_run1` and `run2`. On Dec 26 they
  were renamed with `_100hz` (file name and label line) to match the evening's
  `_30hz`. `pad_1db_100hz_run2` had been saved as `pad_1b_run2` and fixed by
  hand that morning.
- `pad_6db_100hz_run1`: the pad was touched lightly near the end of the sweep.
  It agrees with run 2 as closely as the other pairs do (worst 0.048 dB at
  900 MHz; the 2, 3 and 10 dB pairs differ by 0.040–0.085 dB at worst), so it
  stays.
- Nothing recorded how long the sweeps took. Since Dec 26, every sweep records
  `sweep_seconds`.

## Noise falls with the bandwidth

Run-to-run differences (rms of run 1 minus run 2, in dB):

| Pad | Setting | Below 300 MHz | 300–676 MHz | 700–900 MHz |
| --- | --- | --- | --- | --- |
| 20 dB | 1000 Hz (Dec 25, reconnected) | 0.014 | 0.085 | 0.290 |
| 20 dB | 100 Hz (reconnected) | 0.004 | 0.043 | 0.129 |
| 20 dB | 30 Hz (left connected) | 0.001 | 0.019 | 0.044 |
| 10 dB | 1000 Hz (Dec 25, reconnected) | 0.018 | 0.037 | 0.067 |
| 10 dB | 100 Hz (reconnected) | 0.005 | 0.016 | 0.029 |
| 10 dB | 30 Hz (left connected) | 0.001 | 0.006 | 0.017 |
| 1–6 dB | 100 Hz (reconnected) | 0.003–0.022 | 0.006–0.034 | 0.018–0.052 |
| 1–6 dB | 30 Hz (the 1 dB pad reconnected) | 0.001–0.005 | 0.003–0.013 | 0.005–0.026 |

The Dec 25 and 100 Hz pairs were reconnected between runs; at 30 Hz only the
1 dB pad was. Reconnection adds little: below 676 MHz the reconnected 100 Hz
pairs of the 2, 3, 6 and 10 dB pads agree within 0.003–0.016 dB rms, and the
1 dB pad's within 0.034. Dec 27's five reconnections of the 10 dB pad agree
within about 0.02 dB per point ([notes](../2026-12-27/NOTES.md)). At 30 Hz,
noise is under 0.02 dB below 676 MHz on every pad, so it's no longer what limits
the station there.

## The pads' own attenuation

Error at 50 kHz. Port 2 reflects at −40 dB there, so the source–load bounce is
under 0.013 dB, and the thru reads +0.002 to +0.014 dB:

| Pad | 100 Hz, runs 1 and 2 | 30 Hz, runs 1 and 2 |
| --- | --- | --- |
| 1 dB | −0.105, −0.107 | −0.116, −0.114 |
| 2 dB | −0.108, −0.108 | −0.114, −0.114 |
| 3 dB | −0.216, −0.217 | −0.222, −0.221 |
| 6 dB | −0.214, −0.214 | −0.215, −0.216 |
| 10 dB | −0.019, −0.019 | −0.022, −0.021 |
| 20 dB | −0.006, −0.005 | −0.018, −0.018 |

- The 1 and 2 dB pads read about 0.11 dB light and the 3 and 6 dB pads
  0.21–0.22 dB light. The 10 and 20 dB pads read within 0.02 dB. Each value
  holds to about 0.01 dB across both sessions, both bandwidths and the
  reconnection in between.
- This is almost certainly the pads themselves. A station error that made the
  small pads read light would show on the 10 and 20 dB pads too, and they read
  right. (Receiver compression, the error seen at auto drive, does the opposite:
  it leaves small pads alone and makes large ones read light.) So the 1, 2, 3
  and 6 dB pads are outside their ±0.1 dB spec at low frequency, the 1 and 2 dB
  pads only just. The DC resistance check would confirm this independently.
- This accounts for most of Nov 19's 0.09–0.28 dB at 50 kHz. The rest is the
  level error at auto drive (about 0.07 dB on the 10 and 20 dB pads on Dec 25).

## Below 676 MHz: the bounce, and removing it

From `scripts/mismatch_check.py`, run 1 of each pad at 30 Hz, using the evening
thru check for port 2's reflection:

| Pad | As measured: mean, spread | Corrected: mean, worst, spread | Model fit r |
| --- | --- | --- | --- |
| 1 dB | −0.103, 0.162 | −0.097, −0.159 at 675 MHz, 0.103 | +0.91 |
| 2 dB | −0.098, 0.173 | −0.092, −0.166 at 675 MHz, 0.110 | +0.92 |
| 3 dB | −0.148, 0.158 | −0.145, −0.223 at 675 MHz, 0.118 | +0.79 |
| 6 dB | −0.172, 0.189 | −0.173, −0.227 at 675 MHz, 0.107 | +0.90 |
| 10 dB | +0.034, 0.204 | +0.031, +0.069 at 549 MHz, 0.121 | +0.91 |
| 20 dB | +0.032, 0.265 | +0.030, +0.103 at 378 MHz, 0.201 | +0.89 |

- The mismatch model now fits every pad, including the 10 and 20 dB pads. It
  gives r = +0.79 to +0.92 at 30 Hz and +0.78 to +0.92 at 100 Hz. Before, the
  level error and the noise blurred the fit on the large pads.
- Removing the bounce offline cuts the spread by 24–43%.
  Corrected, the 10 dB pad stays within 0.08 dB of nominal across the band in
  both runs (within 0.10 dB at 100 Hz), and the 20 dB pad within 0.11 dB.
- After correction, the small pads' worst points sit at the top of the band.

## Morning against evening

The NanoVNA was moved and set back up between the sessions, and each pad was
reconnected. At 50 kHz the two sessions agree within 0.013 dB. Higher up they
move apart, the evening reading more loss:

- From 300 to 676 MHz the evening reads 0.02–0.08 dB heavier (all but the 1 dB
  pad), while the thru check there moved by only 0.01–0.04 dB.
- From 700 to 900 MHz the pads read 0.04–0.13 dB heavier, and the thru check
  0.16–0.20 dB heavier too. That points at the station.
- Below 300 MHz the sessions agree within about 0.02 dB, except the 3 dB pad (0.05 dB).
- Correcting each session with its own thru check's port-2 reflection doesn't
  close the gap. That reflection moved by at most 0.012 (linear), so it isn't
  the bounce.

It isn't the reconnections, which move a pad by about 0.01 dB (above). It's an
error in the analyzer that moves, which Dec 27 caught moving between two runs. Below
676 MHz this is now the largest term, up to about 0.08 dB, against under 0.02 dB
of noise and about 0.01 dB of reconnection.

## Above 676 MHz, the calibration doesn't reproduce its own thru

The thru limit stops at 676 MHz. From 700 to 900 MHz the five thru checks on
slot 4 read (mean |S21|, where 0 dB is right):

| Check | IF bandwidth | 700–900 MHz | Worst point |
| --- | --- | --- | --- |
| Dec 25 23:01 (minutes after calibrating) | 1000 Hz | +0.142 | +0.228 |
| Dec 25 23:13 | 1000 Hz | +0.138 | +0.287 |
| Dec 26 08:18 | 100 Hz | +0.081 | +0.161 |
| Dec 26 09:47 | 30 Hz | +0.123 | +0.177 |
| Dec 26 19:37 | 30 Hz | −0.079 | −0.153 |

Below 676 MHz the same five checks agree within 0.04 dB on average. So above
676 MHz the station's reading of its own thru moves by up to about 0.2 dB, and
the thru limit doesn't see it. Dec 27 showed how: each of these checks is the same
error pattern in a different amount, its shape follows the analyzer's frequency
plan, and it can hold still for minutes (back-to-back checks agree within
0.013 dB; [notes](../2026-12-27/NOTES.md)). Dec 28 showed it's the analyzer
warming up: from power-on it climbs for about 20 minutes, then holds
([notes](../2026-12-28/NOTES.md)). Any pad reading above 676 MHz on slot 4
carries this uncertainty unless the analyzer was warm or the amount is known. The 0.4–0.5 dB
drop at auto drive (Dec 25) is still well outside it.

## Commands

```powershell
python scripts/mismatch_check.py pad_10db data/2026-12-26 "pad_10db_100hz_*.csv" --thru "thru_check_*.csv"
python scripts/mismatch_check.py pad_10db data/2026-12-26 "pad_10db_30hz_*.csv" --thru "thru_timeout_test_19*.csv"
python scripts/regrade.py thru data/2026-12-26 "thru_*.csv"
```

Put any pad in place of `pad_10db`. Add `--band 700e6 900e6` to look above
676 MHz.
