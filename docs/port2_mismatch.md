# Port-2 mismatch on the NanoVNA: model against measurement (Dec 24–28, 2026)

A model of the NanoVNA's uncorrected port-2 mismatch, built from the error terms saved with the calibration and port 2's reflection from the thru checks, predicts the shape of the small pads' errors below 676 MHz (correlation 0.82–0.93 for the 1, 2 and 3 dB pads). Removing it offline roughly halves the 1 and 2 dB pads' error spread. It doesn't explain a second error: above 676 MHz the pads read light by an amount that grows with their attenuation, up to about 0.5 dB for the 20 dB pad, where the model predicts less than 0.1 dB. A Dec 25 bench test showed that second error depends on the drive level: calibrated and measured at the lowest drive, the 10 and 20 dB pads lose it, at the cost of 2.5–5 times more scatter above 300 MHz. Data: the Nov 19 sweeps on slot 2 ([`../data/2026-11-19/NOTES.md`](../data/2026-11-19/NOTES.md)) and the Dec 25 sweeps on slots 2 and 4 ([`../data/2026-12-25/NOTES.md`](../data/2026-12-25/NOTES.md)).

## What the firmware corrects

Read in DiSlord's NanoVNA-D source (main.c, the July 2026 version; not checked against the 1.2.50 tag):

- **S11:** full one-port correction with directivity, source match and reflection tracking.
- **S21:** response plus isolation only, S21a = (S21m − Ex) / (S21m_thru − Ex) (`apply_CH1_error_term`, `eterm_calc_et`). Nothing describes port 2's own reflection.
- **Enhanced response:** an option (CAL menu) that also multiplies S21 by (1 − Es·S11a). Its flag is bit 10 of the calibration status, and the `cal` command prints only bits 0 to 8, so the bench script can't see it. The screen shows it as an E in the calibration column.

Our slot 2 calibration has enhanced response off, and its screen shows no E. The firmware works out its transmission term from the thru without that factor, so with the option on, a thru would read |1 − Es·EL| instead of 1: up to 0.175 dB off at 648 MHz on this calibration (simulated in the tests), a FAIL against the ±0.15 dB thru limit. Our thru checks show no such pattern: their correlation with it is −0.24 to +0.04 across ten checks from Nov 19 to Dec 23 (`tests/test_mismatch.py` checks the seven committed by Dec 22).

## The model

Port 1's source match Es is one of the five terms in every calibration record. Port 2's reflection EL is what port 1 sees with the thru connected, so it's a thru check's S11. The one-path flow graph then gives a matched, reciprocal part as

S21a = S21 (1 − Es·EL) / (1 − Es·EL·S21²)

No error on the thru, the most on a large attenuation: a bounce between the two ports that the thru calibration absorbed only for the thru. Multiplying by (1 − Es·S11a), as enhanced response does, and dividing by (1 − Es·EL) leaves S21 / (1 − EL·S22), only the part's own output match against port 2 (`analytics/mismatch.py`). Here |Es| is 0.12–0.23 and |EL| reaches 0.10 (−19.9 dB) at 603 MHz.

## Below 676 MHz: the model follows the small pads

Run 1 of each pad, errors as measured loss minus nominal (run 2 agrees: correlations within 0.05, spreads within 0.03 dB):

| Pad | Model vs error (r) | Spread, as measured → corrected (dB) | Worst point, as measured → corrected (dB) |
| --- | --- | --- | --- |
| 1 dB | +0.92 | 0.200 → 0.108 | −0.208 → −0.152 |
| 2 dB | +0.93 | 0.193 → 0.111 | −0.235 → −0.175 |
| 3 dB | +0.83 | 0.182 → 0.164 | −0.359 → −0.342 |
| 6 dB | +0.61 | 0.210 → 0.237 | −0.396 → −0.441 |
| 10 dB | +0.57 | 0.226 → 0.279 | −0.224 → −0.288 |
| 20 dB | +0.47 | 0.269 → 0.326 | −0.266 → −0.369 |

The model predicts ±0.12–0.17 dB of ripple for every pad. For the 1 and 2 dB pads that's most of the error's shape, and removing it halves the spread. For the larger pads, removing it exposes the second error near 666–675 MHz, so their worst points get worse.

## Above 676 MHz: a second error the model doesn't explain

From 700 to 900 MHz (run 1; the 50 kHz error is the pad's own, since the bounce is negligible there):

| Pad | Error at 50 kHz (dB) | Mean error, 700–900 MHz (dB) | Difference (dB) | Model predicts (dB) |
| --- | --- | --- | --- | --- |
| 1 dB | −0.122 | −0.163 | −0.04 | −0.058 to +0.113 |
| 2 dB | −0.141 | −0.263 | −0.12 | −0.056 to +0.101 |
| 3 dB | −0.259 | −0.444 | −0.19 | −0.054 to +0.092 |
| 6 dB | −0.277 | −0.576 | −0.30 | −0.056 to +0.079 |
| 10 dB | −0.097 | −0.475 | −0.38 | −0.070 to +0.076 |
| 20 dB | −0.093 | −0.573 | −0.48 | −0.088 to +0.075 |

The extra error grows with attenuation and the mismatch model can't produce it: with |EL| at most 0.09 from 700 to 900 MHz, the part's own match would have to be over 0.6 for 1/(1 − EL·S22) to reach 0.5 dB. Padding port 2 shrank this drop on Nov 19 (README, Bench results), but padding also lowered the receiver's signal by 10 dB. That pointed to a level-dependent receiver error: the thru calibrates at the highest level, and a weaker signal reads light if the receiver compresses at the top. The Dec 25 test confirmed the level dependence (next section). The mechanism is still an inference: above 300 MHz the NanoVNA measures on its source's 3rd harmonic while the fundamental, about 11 dB stronger (Dec 9 tinySA session), also reaches the receiver.

## Dec 25: the second error depends on the drive level

Slot 4 was calibrated at the lowest drive (`power: 0`, P2 on the screen), and the 10 and 20 dB pads were measured twice on it and twice on slot 2 at auto drive the same night (table and commands in [`../data/2026-12-25/NOTES.md`](../data/2026-12-25/NOTES.md)):

- At auto drive the 700–900 MHz drop came back as on Nov 19: −0.36 and −0.38 dB for the 10 dB pad, −0.48 and −0.53 dB for the 20 dB pad (Nov 19: −0.38 and −0.48), relative to each pad's 50 kHz error.
- At the lowest drive it was −0.015 and −0.006 dB, and −0.057 and +0.005 dB. The 50 kHz error itself fell from 0.07–0.08 dB light to 0.01–0.02 dB, so part of the pads' low-frequency "lightness" was the station.
- Slot 4 was also a newer calibration, but calibration age doesn't explain the drop: on Nov 19 it appeared within an hour of calibrating, and the 5-week-old slot 2 still passes its thru checks.
- The price is noise: the 20 dB pad's run-to-run scatter was 0.085 dB rms from 300 to 676 MHz and 0.29 dB from 700 to 900 MHz at the lowest drive, against 0.033 and 0.053 dB at auto.
- With the level-dependent error gone, the mismatch model fits the 10 dB pad better below 676 MHz (r = +0.73 and +0.82, against +0.59 and +0.58 at auto).

## Dec 26: all six pads at the lowest drive, 100 Hz and 30 Hz

On slot 4, the six pads were measured twice at 100 Hz IF bandwidth in the morning and twice at 30 Hz in the evening (tables and commands in [`../data/2026-12-26/NOTES.md`](../data/2026-12-26/NOTES.md)):

- With both the level error and the noise gone, the model fits every pad below 676 MHz, the 10 and 20 dB pads included: r = +0.78 to +0.92. Removing the bounce offline cuts the spread by 24–43%. Corrected, the 10 dB pad stays within 0.08 dB of nominal (30 Hz) and the 20 dB pad within 0.11 dB.
- At 30 Hz the run-to-run noise is under 0.02 dB below 676 MHz on every pad (the 20 dB pad's 700–900 MHz scatter fell from 0.29 dB at 1000 Hz to 0.044 dB), so noise no longer limits the station there.
- At 50 kHz, where the bounce is under 0.013 dB, the 1 and 2 dB pads read 0.11 dB light, the 3 and 6 dB pads 0.21–0.22 dB light, and the 10 and 20 dB pads within 0.02 dB, the same within about 0.01 dB in both sessions. That's the pads themselves: a station error would show on the large pads too. It accounts for most of the 3 and 6 dB pads' 0.26–0.28 dB at 50 kHz on Nov 19.
- What's left below 676 MHz is an error of the station's that moves: up to 0.08 dB from morning to evening. Dec 27 caught it moving between two runs: reconnecting the 10 dB pad five times repeats within about 0.02 dB per point, while the thru check before and after differed by 0.07 dB from 300 to 676 MHz and 0.26 dB from 700 to 900 MHz ([`../data/2026-12-27/NOTES.md`](../data/2026-12-27/NOTES.md)). Every thru check since Dec 25 is that same change in a different amount, and its shape follows the analyzer's frequency plan: a small step at 300 MHz, where harmonic mode starts, and a climb from about 600 MHz, where the synthesizer's output passes its rated 200 MHz. So it's in the analyzer, not the cables. The thru limit, which stops at 676 MHz, doesn't see most of it. Corrected, the 10 dB pad reads within about 0.1 dB of nominal before and after the change. Dec 28's two cold-start logs showed it's the analyzer warming up: from power-on the error climbs with a time constant of 6–8 minutes and is within 0.01 dB of its final level after 20–26 minutes, with the same shape and the same step at 300 MHz, with nothing reconnected. A warm restart (a minute off) brought back only a fifth of it, which fits heat and rules out an effect of switching on ([`../data/2026-12-28/NOTES.md`](../data/2026-12-28/NOTES.md)).

## What it means

- Below 676 MHz, the uncorrected bounce is a large part of the station's error, and the saved calibration records are enough to model and remove it.
- The drive level is a trade: at auto drive the receiver's level dependence costs up to about 0.5 dB on a 20 dB pad above 676 MHz (and about 0.07 dB even at 50 kHz); at the lowest drive that's gone, and a narrow IF bandwidth wins back the noise at the cost of time. So the station to budget is the lowest drive at 30 Hz, warmed up for at least 30 minutes, with the bounce removed offline. Below 676 MHz its terms, largest first, are the corrected residual ripple, reconnection (a pad's own repeats within about 0.02 dB; slot 4's thru checks since Dec 25 have spread over about 0.04 dB, from connection to connection and day to day) and noise (under 0.02 dB). Above 676 MHz the warm level from day to day dominates: warm thru checks have read +0.06 to +0.14 dB from 702 to 900 MHz on different days. Normalizing each session's pads to that session's warm thru check would remove most of it. One point needs its own term: 819 MHz jumps a median 0.046 dB off its neighbors from sweep to sweep at every IF bandwidth, about 7 times a typical point there, so a single sweep's 819 MHz point is good to only about ±0.15 dB (on slot 1 it also reads about 0.07 dB low on average, a jump frozen into its thru term while calibrating; the firmware stores that term inverted, which is why it reads low, not high; [Dec 30](../data/2026-12-30/NOTES.md)).
- The fingerprint covers the error terms, not the enhanced-response flag, which changes how S21 is corrected. A thru check would catch the flag being on (it would fail by about 0.17 dB).

## Bench tests

1. Done Dec 25: slot 2 shows no E in the calibration column.
2. Done Dec 25: the lowest-drive calibration (above).
3. Done Dec 26: all six pads at the lowest drive at 100 Hz and 30 Hz (above). The 3 and 6 dB pads' 50 kHz error is theirs.
4. Done Dec 27: the 10 dB pad reconnected five times, with a thru check before and after. Reconnection repeats within about 0.02 dB, and the analyzer's error above 300 MHz moved between two of the runs.
5. Done Dec 28: two warm-up logs from cold, six hours apart. The error climbs for 20–26 minutes and holds; warm, slot 4 reads +0.06 to +0.08 dB from 702 to 900 MHz. The two agree within 0.023 dB.
6. Done Dec 28: a warm restart (off for a minute) and a calibration made warm at 30 Hz, in slot 1, vetted by a thru check. The restart came back 0.055 dB low and recovered with a 1.4-minute time constant: heat, with a fast part. Done Dec 29: warm, slot 1 read its thru within 0.01 dB in every band the next day; cold, −0.257 dB from 702 to 900 MHz; a second restart dipped 0.046 dB ([`../data/2026-12-29/NOTES.md`](../data/2026-12-29/NOTES.md)).
7. Later, if it's the synthesizer: a calibration with the harmonic threshold lowered to 200 MHz, which keeps the synthesizer inside its rated range up to 900 MHz (600–900 MHz then measures on the 5th harmonic, with less signal). The threshold is an analyzer-wide setting that a slot doesn't store and the fingerprint doesn't cover, so the bench script would first need to refuse a slot used at another threshold.
8. Optional: a fresh calibration at auto drive in the same session, to rule out calibration age without leaning on Nov 19.
9. Optional: the pad DC resistance check, an independent measure of the pads' low-frequency attenuation.

## Reproduce

```powershell
python scripts/mismatch_check.py pad_1db data/2026-11-19 "pad_1db_run*.csv" --thru "thru_1[23]*.csv" --calibration data/calibrations/nanovna_0ae4dddd085c.csv
python scripts/mismatch_check.py pad_20db data/2026-11-19 "pad_20db_run*.csv" --thru "thru_1[23]*.csv" --calibration data/calibrations/nanovna_0ae4dddd085c.csv --band 700e6 900e6
```

The thru pattern picks the four passing checks between 12:05 and 13:03 (the disconnected 12:03 run fails the thru limits and is skipped). The Nov 19 files predate fingerprints, so the script matches them to the calibration by slot, and says so. Limits of the analysis: the pads' output match S22 wasn't measured, EL assumes the zero-length thru we use, and the 50 kHz value assumes each pad's own error doesn't change with frequency.
