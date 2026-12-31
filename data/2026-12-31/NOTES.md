# Dec 31: the MODE diagnosis on a second night, and re-correction on the bench

Two short bench tests of the Dec 31 code (`scripts/thru_diagnose.py` and
`thru_trend.py --recorrect`), each with a prediction written down before the
run (Dec 31 reply). Both held.

- **The MODE signatures repeat on another night.** Measured on Dec 30, they named
  the Dec 31 Si5351 and MS5351 checks (amplitudes 0.77 and 0.85) and nothing in
  the ZEETK checks. The Si5351 amplitude came out under 1 mostly because of one
  point, 585 MHz.
- **Re-correction works on the bench.** A slot 4 check corrected with slot 1's
  terms read within 0.005 dB of slot 1's own check 7.6 minutes later, in every
  band. Slot 4's warm offset (+0.066 dB from 700 to 900 MHz as saved) is in its
  error terms.

All six checks are thru checks at the lowest drive (`power: 0`) and 30 Hz IF
bandwidth, and all PASS. The analyzer had been on since the Dec 30 evening
session (about seven hours) with the thru connected as then. The battery read
4182 to 4189 mV. Every file records code_version "efe24d9 with uncommitted
changes": the Dec 31 code before it was committed as b7c8e00.

## The MODE run (02:43 to 02:51, slot 1)

The synthesizer MODE was set on the screen (CONFIG > EXPERT SETTINGS > MORE >
MODE) before each check, in the Dec 30 order: ZEETK, Si5351, MS5351, ZEETK.
Each check is diagnosed against the warm reference the config lists for slot 1
(Dec 30, 22:17) and against the night's own first ZEETK check:

| Check | Si5351 ± error | MS5351 ± error | Says |
|---|---|---|---|
| `mode2_zeetk_before_024315`, against Dec 30 22:17 | +0.01 ± 0.03 | −0.01 ± 0.06 | No known cause |
| `mode2_si5351_024639`, against Dec 30 22:17 | +0.77 ± 0.04 | −0.18 ± 0.08 | Si5351 |
| `mode2_si5351_024639`, against 02:43 | +0.76 ± 0.03 | −0.16 ± 0.07 | Si5351 |
| `mode2_ms5351_024724`, against Dec 30 22:17 | −0.05 ± 0.03 | +0.85 ± 0.06 | MS5351 |
| `mode2_ms5351_024724`, against 02:43 | −0.06 ± 0.03 | +0.86 ± 0.06 | MS5351 |
| `mode2_zeetk_after_025104`, against Dec 30 22:17 | −0.03 ± 0.03 | −0.04 ± 0.06 | No known cause |
| `mode2_zeetk_after_025104`, against 02:43 | −0.03 ± 0.03 | −0.03 ± 0.07 | No known cause |

The prediction was that both other MODEs would be named, at amplitudes between
about 0.7 and 1.3, and that ZEETK-after would show no known cause. Every
leftover was 0.0034 to 0.0045 dB rms.

**Why Si5351 read 0.77.** The change repeats band by band. Si5351 minus the
night's ZEETK mean, against Dec 30's (mdB):

| Band | Dec 30 | Dec 31 |
|---|---|---|
| 300–459 MHz | +1.5 | +4.8 |
| 460–560 MHz | −17.8 | −15.6 |
| 561–588 MHz (three points) | +39.1 | +29.7 |
| 588–676 MHz | +16.7 | +19.9 |
| 677–900 MHz | +14.5 | +18.4 |

The exception is one point. At 585.018 MHz Dec 30 read +93.6 mdB and Dec 31
+62.4, and that point carries much of the signature's weight. Left out, the
Dec 31 change is 1.06 times Dec 30's. With it in, and nothing else fitted, it
is 0.91 times; the full fit, with the warm-up and the other MODE beside it,
gives 0.77. Above 300 MHz the two nights' changes correlate at r = 0.93
(Si5351) and 0.90 (MS5351). MS5351's band means repeat within 0.3 mdB below
588 MHz: +11.0 and +11.2 from 300 to 400 MHz, +8.8 and +9.0 from 401 to
588 MHz. So a signature averaged over both nights, or one that weights
585 MHz less, would be steadier (not done).

**The night's warm level.** Against the Dec 30 22:17 reference, every check that
night has a warm-up amplitude of +0.08 to +0.12. Its ZEETK checks read −0.004
and −0.005 dB from 700 to 900 MHz, against +0.023 at 22:17. That's like the Dec 30
23:25 check (0.10) and consistent with a cooler room overnight. No temperature
was measured. It's well under the 0.3 cold threshold.

## Re-correction on the bench (02:55 slot 4, 03:02 slot 1)

| Check | 50 kHz | <300 MHz | 300–676 MHz | 700–900 MHz |
|---|---|---|---|---|
| `recorrect_slot4_025507`, as saved (slot 4's terms) | −0.002 | +0.015 | +0.027 | +0.066 |
| the same sweep, corrected with slot 1's terms | −0.008 | −0.003 | −0.008 | −0.003 |
| `recorrect_slot1_030241`, as saved (slot 1's terms) | −0.009 | −0.003 | −0.010 | +0.002 |

Mean |S21| in dB, from `thru_trend.py`. Once on the same terms, the two checks
agree within 0.001, 0.000, 0.002 and 0.005 dB, band by band. The prediction was
within about 0.01 dB in every band, and slot 4 as saved at +0.06 to +0.14 dB
from 700 to 900 MHz. Dec 28 showed the same with checks 2.3 hours apart; this
pair is 7.6 minutes apart.

So slot 4's warm offset is in its error terms, not in the analyzer at the time
of measuring. Why its terms differ from slot 1's is still open. In a scratch
analysis (Dec 31), the difference between the two calibrations' own thru
readings is ragged, grows with frequency, and is only weakly shaped like the
warm-up (r = 0.52 above 300 MHz).

## Not checked

The temperatures of the case and the room. The MODE is back on ZEETK: the last
check reads like the first, with 0.0040 dB rms left after the fit.

## Commands

```powershell
python scripts/thru_diagnose.py data/2026-12-31/mode2_si5351_024639.csv
python scripts/thru_diagnose.py data/2026-12-31/mode2_si5351_024639.csv --reference data/2026-12-31/mode2_zeetk_before_024315.csv
python scripts/thru_trend.py data/2026-12-31 "recorrect_*.csv" --recorrect data/calibrations/nanovna_3e90090552e7.csv
python scripts/thru_trend.py data/2026-12-31 "mode2_*.csv"
```
