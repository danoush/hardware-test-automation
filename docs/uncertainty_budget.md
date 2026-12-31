# Uncertainty budget: a pad's attenuation on the NanoVNA (Dec 30)

This is the measurement uncertainty of one reading: a pad's loss in dB, as the
station measures it today. That means slot 1 (SOLT at the cable ends,
calibrated warm on Dec 28), the lowest drive (power setting 0, P2 on the
screen), 30 Hz IF bandwidth, 30 or more minutes after power-on, and pads
connected by hand. `scripts/uncertainty_budget.py` works it out, with no
hardware, from the saved sweeps listed in `config/uncertainty.toml`. Every
number below is that script's output, and listing more evidence there changes
them.

```powershell
python scripts/uncertainty_budget.py slot1                    # every pad, both bands
python scripts/uncertainty_budget.py slot1 --part pad_10db    # one pad's terms
python scripts/uncertainty_budget.py slot4 --grade data/2026-12-26 "pad_*_30hz_*.csv"   # verdicts with guard bands
```

## The result

From 50 kHz to 676 MHz, the band the pads are graded in, against their
±0.1 dB tolerance:

| Pad | Corrected: U (k), worst point | TUR | Accept within | As graded today: bounce + U | TUR |
|---|---|---|---|---|---|
| 1 dB | 0.053 dB (3.31) at 279 MHz | 1.9:1 | ±0.047 dB | 0.214 dB at 567 MHz | 0.47:1 |
| 2 dB | 0.057 dB (3.31) at 459 MHz | 1.7:1 | ±0.043 dB | 0.199 dB at 567 MHz | 0.5:1 |
| 3 dB | 0.057 dB (3.31) at 531 MHz | 1.7:1 | ±0.043 dB | 0.195 dB at 549 MHz | 0.51:1 |
| 6 dB | 0.058 dB (3.31) at 432 MHz | 1.7:1 | ±0.042 dB | 0.202 dB at 531 MHz | 0.49:1 |
| 10 dB | 0.057 dB (3.31) at 432 MHz | 1.7:1 | ±0.043 dB | 0.220 dB at 657 MHz | 0.45:1 |
| 20 dB | 0.054 dB (3.31) at 50 kHz | 1.9:1 | ±0.046 dB | 0.227 dB at 648 MHz | 0.44:1 |

- **Corrected** means port 2's bounce taken out offline: the correction
  `scripts/mismatch_check.py` makes. Its expanded uncertainty, U, is
  0.053–0.058 dB. That's a test uncertainty ratio (TUR) of 1.7–1.9:1: below
  the usual 4:1, but enough to accept a pad within about ±0.04 dB of nominal
  with confidence.
- **As graded today** means the raw reading `bench_nanovna.py` grades. It still
  holds the bounce, a known error of up to 0.13–0.17 dB, so a raw reading can
  be off by 0.2 dB. That's a TUR of about 0.5:1: the station's raw verdicts on
  a ±0.1 dB part mean little.

So the "about 1:1" this project has quoted since Nov 19, from eyeballing error
ranges, comes out as 0.5:1 for the raw reading and 1.8:1 once the bounce is
corrected.

Above 676 MHz, which isn't graded, one point dominates: 819 MHz, where U is
0.25–0.32 dB. On slot 1 that point reads about 0.07 dB low on average, a jump
frozen into its thru term when it was calibrated, and scatters by about
±0.1 dB from sweep to sweep on any slot
([Dec 30](../data/2026-12-30/NOTES.md)). Slot 1's two warm checks read −0.008
and −0.090 dB there, and with two checks k is 4.53 (3.31 for the 20 dB pad).

The evidence changed once: on Dec 30, slot 1's check made minutes after
calibrating (Dec 28 14:13) was swapped for that night's session-start check.
A calibration usually reads its own thru near 0 right after it's made, so that
check said little about a later session (slot 1's read within 0.002 dB in
every band; not every one does: slot 4's, checked at 1000 Hz on Dec 25, read
+0.142 dB from 700 to 900 MHz, cause unknown). Below 676 MHz the swap moved U
by at most 0.002 dB.

## The measurement model

The raw reading, in dB of loss, is the true loss plus independent errors, each
adding in dB, so every sensitivity coefficient is 1:

    L_raw = L_true + bounce + noise + reconnection + zero + warm-up + (Es × S11) + (EL × S22)

The offline correction, S21 (1 − Es S11a) / (1 − Es EL), equals the true
S21 / (1 − EL S22) ([write-up](port2_mismatch.md)). It removes the bounce and
the source-match term, and leaves only the pad's output match against port 2:

    L_corrected = L_true + noise + reconnection + zero + warm-up + (EL × S22)

Es is port 1's source match, from the calibration record. EL is port 2's
reflection: the mean S11 of the station's warm thru checks.

## The terms

At the 10 dB pad's worst corrected point (432 MHz) and worst raw point
(657 MHz):

| Term | Type | Distribution | u (dB) | Degrees of freedom | Evidence |
|---|---|---|---|---|---|
| Noise | A | normal | 0.0039 | 42 | The pad swept twice without reconnecting (Dec 26, 30 Hz): sqrt(mean(d²)/2) over the band's points |
| Reconnection | A | normal | 0.0162 | 3 | The 10 dB pad reconnected by hand between four runs (Dec 27, runs 2–5): each point's sample standard deviation, pooled, less the pad's noise |
| Zero | A | normal | 0.0037 at 432, 0.0047 at 657 | 2 | Slot 1's warm session-start thru checks (Dec 29 and 30): a thru should read 0 dB, so the root mean square of their readings about 0 |
| Warm-up left after 30 minutes | B | rectangular | 0.0005, 0.0014 | ∞ | The cold-to-warm climb (Dec 29) times exp(−30 / 8.4 min), the slower Dec 28 time constant |
| Port 2 × pad S22 | B | U-shaped | 0.0032, 0.0062 | ∞ | \|EL\| times the pad's worst \|S11\|, taken for S22 too |
| Source match × pad S11 (raw only) | B | U-shaped | 0.0135 | ∞ | \|Es\| times the pad's worst \|S11\| |

- **Combined:** u_c = 0.0173 dB (corrected) and 0.0228 dB (raw).
- **Expanded:** U = 0.057 dB (corrected, k = 3.31) and 0.065 dB (raw).
- **Bounce** (raw only), a known error: +0.155 dB at 657 MHz.

How each one was worked out:

- **Noise and reconnection are pooled over bands:** below 300 MHz, 300–676 MHz
  and above 676 MHz. Above 300 MHz the analyzer measures on a harmonic, with
  less signal against a higher floor. A reconnection shifts a whole smooth
  curve, not each point on its own, so its degrees of freedom are the runs less
  one, 3, not the points.
- **The 1 dB pad was reconnected between its two runs on Dec 26,** so its
  noise term also holds a reconnection, counted twice (conservative).
- **The pads' own match comes from Nov 19,** when port 2 was padded with the
  10 dB pad, so port 2's reflection barely reaches the reading. The worst
  |S11| was −35.7 to −41.3 dB below 676 MHz and −28.9 to −33.1 dB above. The
  10 dB pad was that padding, so its bound is from its unpadded runs, where
  port 2 reaches its S11 at under −40 dB. S22 was never measured; the pads are
  symmetric, so it's taken to be the same.
- **The bounce is worked out, not assumed:** analytics/mismatch.py's model,
  from slot 1's Es, the thru checks' EL and the pad's measured S21. On Dec 26
  the same model followed the pads' measured ripple with r = +0.88 to +0.93.
  A known error that isn't corrected isn't an uncertainty. The best practice is
  to correct it. Left in, the reading can be off by the bounce plus U, which is
  what the "as graded today" column is.

## Combining them

The combined standard uncertainty is the root sum of squares. The expanded
uncertainty is U = k u_c, with k the coverage factor for 95.45% at the
effective degrees of freedom: Welch–Satterthwaite's ν_eff = u_c⁴ / Σ(u_i⁴ / ν_i),
truncated, then GUM Table G.2. That's k = 2.00 with plenty of evidence and more
with little.

- **Below 676 MHz the reconnection term dominates,** and its 3 degrees of
  freedom make ν_eff about 3, so k = 3.31.
- **A Type B term raises ν_eff,** so the raw reading's own k would come out
  smaller than the corrected reading's: 2.25 against 2.87 at the 10 dB pad's
  worst raw point. The raw reading keeps the corrected reading's k, so adding a
  term never shrinks U.

## Verdicts with a guard band

The decision rule is the non-binary statement with a guard band of U,
described in ILAC-G8:09/2019 and reported by calibration labs such as NI and
Rohde & Schwarz. For a reading's distance from nominal:

| Distance from nominal | Verdict |
|---|---|
| Within the tolerance by at least U | PASS |
| Within the tolerance by less than U | CONDITIONAL PASS |
| Outside the tolerance by less than U | CONDITIONAL FAIL |
| Outside the tolerance by U or more | FAIL |

Where U is the tolerance or more, nothing can PASS. A sweep's verdict is its
worst point's.

Slot 1 hasn't measured a pad yet. Slot 4 has (Dec 26, 30 Hz), so with slot 4's
own budget (`slot4 --grade`), on the corrected readings:

| Pad | Verdict | Deciding point | U there | Bench script |
|---|---|---|---|---|
| 3 dB | FAIL | −0.221 and −0.220 dB at 50 kHz | 0.050 dB | FAIL |
| 6 dB | FAIL | −0.214 and −0.215 dB at 50 kHz | 0.050 dB | FAIL |
| 1 dB | CONDITIONAL FAIL | −0.115 and −0.113 dB at 50 kHz | 0.051 dB | FAIL |
| 2 dB | CONDITIONAL FAIL | −0.113 dB at 50 kHz, both runs | 0.050 dB | FAIL |
| 20 dB | CONDITIONAL FAIL | +0.101 dB at 378 MHz, +0.111 dB at 540 MHz | 0.074, 0.092 dB | FAIL |
| 10 dB | CONDITIONAL PASS | −0.056 and −0.061 dB at 675 MHz | 0.374 dB | FAIL |

- **The 3 and 6 dB pads fail their spec beyond any doubt this station leaves:**
  0.22 dB light at 50 kHz, where U is 0.05 dB. The DC resistance check would
  confirm it independently.
- **The 1, 2 and 20 dB pads are just outside the tolerance,** by less than U.
- **The 10 dB pad is inside it,** but can't PASS on slot 4 near 675 MHz. Slot
  4's warm thru checks read +0.091 and +0.068 dB there, because it was
  calibrated partway into the warm-up, which makes its zero term 0.08 dB and U
  0.37 dB at that point. Slot 1, calibrated warm, reads its warm thru checks
  within 0.01 dB from 300 to 676 MHz (0.014 dB at 144 MHz, a noisy point).

That's the warm calibration's value, in budget terms: it shrinks the zero term
there from 0.08 to under 0.01 dB.

## What it says to do next, ranked by what it buys

1. **Grade the corrected reading.** The bounce is the largest error the station
   leaves, and it's computable. Grading the corrected reading takes the TUR
   from 0.5:1 to 1.8:1. Today only `mismatch_check.py` and this script apply
   the correction.
2. **More reconnections, torqued.** The reconnection term is the largest
   random one, and its 4 runs set k.
   - With 10 runs and the same spread, ν_eff rises to about 11, k to 2.25 and
     U to about 0.039 dB: TUR 2.6:1.
   - If the torque wrench also halves the spread (unmeasured), U is about
     0.022 dB: TUR 4.5:1.
3. **One warm thru check per session** in `[stations.slot1]`. Each adds a
   degree of freedom to the zero term, which sets U above 676 MHz.
4. **Above 676 MHz, 819 MHz:** the budget can't be good there while that point
   scatters by about ±0.1 dB from sweep to sweep. Slot 1's frozen 0.07 dB
   there could be taken out by giving that point the mean of its neighbors'
   thru terms, which assumes the true term is smooth; not done.

## Considered and not budgeted

- **Es between calibrations:** |ΔEs| between slots 1 and 4 is at most 0.0054
  below 676 MHz (0.013 above). Through the correction that's at most about
  0.006 dB.
- **The calibration standards themselves:** the OSL standards are treated as
  ideal. Their real errors would bias Es and so the correction, by an amount
  this data can't see.
- **The drive level's error:** gone at the lowest drive within the noise
  (Dec 25). The budget covers that drive only.
- **Isolation and crosstalk:** inside the noise term.
- **The pad's temperature, and cable movement beyond what a reconnection
  includes:** not measured.

## Limits

- **Two sessions per station.** The zero term has two warm thru checks on
  each station, so its degrees of freedom are few. That's why U is large where
  it dominates.
- **The pads' match is from Nov 19's auto-drive sweeps on slot 3.** S11 doesn't
  depend on the drive, but that's an assumption, and S22 is unmeasured.
- **The measurand and the station's residual error can't be told apart in one
  sweep.** The budget says how far apart they can be.

## Sources

- [JCGM 100:2008 (GUM)](https://www.iso.org/sites/JCGM/GUM/JCGM100/C045315e-html/C045315e_FILES/MAIN_C045315e/03_e.html), the vocabulary and Welch–Satterthwaite (G.4), Table G.2
- [Phillips, Eberhardt and Parry, J. Res. NIST 102(5), 1997](https://nvlpubs.nist.gov/nistpubs/jres/102/5/j25phi.pdf): correct a known bias; an uncorrected one widens the interval
- [NI calibration services, guard band implementation](https://www.ni.com/en/shop/services/hardware/calibration-services/calibration-services-guard-band-implementation.html): conditional pass and fail, a guard band below a TUR of 4:1
- [Rohde & Schwarz USA, decision rule for statements of conformity](https://cdn.rohde-schwarz.com/am/us/downloads_1/common_library_1/brochures_and_datasheets_1/decision-rule-employed-at-rohde-schwarz-usa-statements-conformity_2326553.pdf): the four statements with a guard band w
