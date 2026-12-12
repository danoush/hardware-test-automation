# 2026-12-09 and 12-10: NanoVNA-H output spectrum on a tinySA Ultra+ (manual session)

Manual bench characterization: readings were recorded directly from the tinySA Ultra+ markers across cabled and radiated setups.

## Setup

- Source: NanoVNA-H, firmware 1.2.50. Port 1, then cable 1 with its barrel,
  then the Nooelec 10 dB pad, then the tinySA's short SMA cable, then the
  tinySA's RF input. Cable 2 stayed on port 2, so slot 2's calibration is
  untouched.
- Analyzer: tinySA Ultra+ ZS406, HW V0.4.6, firmware tinySA4_v1.4-217-gc5dd31f
  (built Dec 17, 2025). Self-test: 14 of 14 passed. Ultra mode on. LNA off for
  every cabled measurement.
- Sweep 100 MHz to 1.5 GHz. Levels are as displayed: the 10 dB pad is not
  added back.

## 1. NanoVNA on CW 600 MHz vs. CW 200 MHz (tinySA attenuation AUTO)

| Peak (MHz)    | CW 600 MHz | CW 200 MHz                     |
| ------------- | ---------- | ------------------------------ |
| 199.8         | -10.9 dBm  | -10.9 dBm                      |
| 399.2 / 399.3 | -46.0 dBm  | -46.5 dBm (wandered -45.0 to -48.1) |
| 599.1 / 599.2 | -21.9 dBm  | -21.9 dBm                      |
| 800.0         | -46.4 dBm  | -46.9 dBm (wandered)           |
| 1000.7        | -29.2 dBm  | -29.2 dBm                      |
| 1200.07       | -53.7 dBm  | -53.5 dBm (wandered)           |

Set to 600 MHz, the NanoVNA makes a 200 MHz square wave and measures on its
3rd harmonic, so both settings give the same spectrum. Only the even harmonics
wandered.

## 2. Attenuation check (NanoVNA on CW 200 MHz; from photos)

| Harmonic | Peak (MHz) | 0 dB atten, RBW 850 kHz | 10 dB atten, RBW 100 kHz |
| -------- | ---------- | ----------------------- | ------------------------ |
| 1st      | 199.7      | -11.9 dBm               | -12.3 dBm                |
| 2nd      | 399.4      | -47.6 dBm               | -46.9 dBm                |
| 3rd      | 599.1      | -22.9 dBm               | -21.3 dBm                |
| 4th      | 799.9      | -47.5 dBm               | -45.2 dBm                |
| 5th      | 1000.8     | -29.2 dBm               | -29.1 dBm                |
| 6th      | 1200.0     | about -53 dBm           | about -53 dBm            |
| 7th      | 1400.1     | -36.2 dBm               | -36.5 dBm                |

No peak dropped when 10 dB of the tinySA's internal attenuation went in, so the
peaks come from the NanoVNA, not from overload inside the tinySA. RBW changed
at the same time; a CW line's level doesn't depend on RBW, but the noise floor
does.

## 3. Ghost check above 900 MHz (NanoVNA from CW 600 to CW 603 MHz; RBW 300 kHz; from photos)

| Harmonic | CW 600 MHz | CW 603 MHz | Moved    | Expected |
| -------- | ---------- | ---------- | -------- | -------- |
| 1st      | 199.7      | 199.9      | +0.2 MHz | +1 MHz   |
| 2nd      | 399.4      | 402.4      | +3.0 MHz | +2 MHz   |
| 3rd      | 599.1      | 602.2      | +3.1 MHz | +3 MHz   |
| 4th      | 799.9      | 804.5      | +4.6 MHz | +4 MHz   |
| 5th      | 1000.8     | 1004.4     | +3.6 MHz | +5 MHz   |
| 7th      | 1400.1     | 1406.6     | +6.5 MHz | +7 MHz   |

The peaks moved roughly in proportion to harmonic number, so they're real, not
Ultra-mode ghosts. At this span the marker frequencies are only good to about
2 MHz either way; a narrow span around one harmonic would measure the shift
properly.

## 4. VLF-120+ low-pass filter inline (10 dB pad removed; tinySA atten 10 dB; from photos)

- NanoVNA on CW 200 MHz: 199.7 MHz at -3.8 dBm, 598.9 MHz at -51.8 dBm,
  1.0 and 1.4 GHz below the noise floor (about -80 dBm).
- NanoVNA on CW 100 MHz (START 50 MHz): 100.0 MHz at -2.9 dBm, 199.6 MHz at
  -34.3 dBm, 298.6 MHz at -59.8 dBm, 499.0 MHz at -60.7 dBm.

Compared with the Nov 19 VNA sweeps of the same filter
(data/2026-11-19/vlf120_*): loss 2.85 dB at 199.7 MHz (S11 -12.8 dB) and
37.6 to 37.9 dB at 598.9 MHz (S11 -0.7 dB). Tonight's implied losses (about
1.5 dB and 40.5 dB, using section 2's unfiltered levels plus 10 dB for the
removed pad) differ by 1.4 and 2.7 dB, at the frequencies where the filter
reflects the most and with no pad to absorb the reflections. No 100 MHz
baseline was taken, so tonight gives no loss figure there (the VNA says 0.55 dB).
Next: repeat with the 10 dB pad between the NanoVNA and the filter.

## 5. Antenna, LNA on, 1150 to 1600 MHz, RBW 300 kHz (from photos)

Noise floor about -110 dBm, and no GPS L5 or L1 lines, as expected: GNSS
signals arrive below the noise floor. Spikes at 1200.1, 1300.0, 1400.2 and
1500.1 MHz (-88.4, -71.3, -87.0 and -84.8 dBm) vanished when the antenna came
off, so they came in over the air. Their 100 MHz spacing, with the odd
harmonics (1.3 and 1.5 GHz) strongest, matches a 100 MHz square wave, and the
NanoVNA was last set to CW 100 MHz.

Dec 10 (from a photo; LNA off, attenuation 0 dB, RBW 300 kHz): with the
NanoVNA moved to CW 110 MHz, the spikes moved to 1210.1 MHz (-37.8 dBm) and
about 1320, 1430 and 1540 MHz (about -58, -42 and -58 dBm), odd multiples
strongest. Confirmed: they are the NanoVNA's own harmonics, radiated across
the bench. They were about 33 dB stronger than on Dec 9; what changed in the
setup between the two days wasn't recorded.

Dec 12 follow-up ([`../2026-12-12/NOTES.md`](../2026-12-12/NOTES.md)): the
open end of the NanoVNA's cable isn't the source, and the Dec 10 level fits
the antenna having been right next to the NanoVNA or its cable.

## Open questions

- Why the even harmonics wander by about 1.5 dB either way while the odd ones
  hold steady. Best guess: small changes in the square wave's duty cycle,
  since even harmonics exist only because the duty cycle isn't exactly 50%.
- Bumps about 6.5 MHz below the 200 and 600 MHz lines that were still there
  at RBW 100 kHz, so they aren't filter skirts. Origin unknown.
