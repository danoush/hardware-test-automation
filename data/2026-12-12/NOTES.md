# 2026-12-12: where the NanoVNA-H's radiated harmonics come from (manual session)

Follow-up to section 5 of [`../2026-12-09/NOTES.md`](../2026-12-09/NOTES.md),
where the NanoVNA's harmonics came in over the air about 33 dB stronger on
Dec 10 than on Dec 9. Every reading below is a tinySA marker value read from
the screen photos in [`photos/`](photos/), one photo per row, numbered in the
order they were taken; [`markers.csv`](markers.csv) has the same numbers.
Times are the tinySA's clock: its date isn't set (it shows 2000-03-29), but
the times of day match the session.

## Setup

- Source: NanoVNA-H, firmware 1.2.50, CW 110 MHz on port 1. Cable 1 is on
  port 1 with the kit barrel on its far end; cable 2 is on port 2.
- Analyzer: tinySA Ultra+ ZS406, firmware tinySA4_v1.4-217-gc5dd31f,
  telescopic antenna on the RF input. 1150 to 1600 MHz, RBW 300 kHz,
  VBW 300 kHz, attenuation 0 dB, LNA on, spur removal auto, scan time 2.61 s.
  Noise floor about -105 to -110 dBm. Markers in tracking mode, each
  following a peak.
- Lines tracked: the 11th to 14th harmonics of 110 MHz, at 1210.1, 1320.2,
  1430.1 and 1540.0 MHz (the readouts vary by up to 0.2 MHz between photos).

## 1. What's on the end of cable 1 (00:39 to 00:47)

Cable 1's end taped 15 cm from the antenna's tip. Only the part on the
barrel changed between photos. Levels in dBm.

| Photo | Time | Cable 1's end | 1210.1 MHz | 1320.2 MHz | 1430.1 MHz | 1540.0 MHz |
|---|---|---|---|---|---|---|
| 01 | 00:39 | barrel open | -74.0 | -88.7 | -74.4 | -96.4 |
| 02 | 00:43 | 50 Ω LOAD | -84.0 | -94.6 | -75.9 | -94.7 |
| 03 | 00:46 | VLF-120+, its far end open | -81.2 | -91.8 | -74.8 | -98.2 |
| 04 | 00:47 | barrel open | -82.7 | -88.8 | -74.8 | -95.4 |

- The two open readings agree within 1 dB at 1320, 1430 and 1540 MHz. At
  1210 MHz they differ by 8.7 dB, so something physical changed after the
  first photo (a hand, the phone, or the barrel's joint to the cable), and
  the first 1210 MHz reading can't be compared with the others. The last
  three agree within 3 dB.
- The load and the filter changed 1430 MHz by 1.5 dB at most and 1540 MHz,
  near the noise floor, by less than 3 dB. They lowered 1320 MHz by 3 to
  6 dB.
- So cable 1's open end isn't the main radiator, even though it was the part
  of the setup closest to the antenna. A filter on that end can't account
  for the 33 dB.

## 2. Antenna held near the NanoVNA and the cables (03:19 to 03:57)

The antenna held by hand a few centimeters from each spot, one photo per
spot. "Above" means held above the table; "flat" means lying on the table.
The NanoVNA's sides: west has the SMA ports, north the USB port, east faces
the laptop, and the top is the screen. Levels in dBm.

| Photo | Time | Spot | 1210.1 MHz | 1320.2 MHz | 1430.1 MHz | 1540.0 MHz |
|---|---|---|---|---|---|---|
| 05 | 03:19 | NanoVNA west (ports) | -59.4 | -63.1 | -59.8 | -63.3 |
| 06 | 03:20 | NanoVNA east | -60.9 | -80.3 | -67.8 | -81.6 |
| 07 | 03:22 | NanoVNA north (USB) | -67.4 | -92.3 | -68.8 | -87.6 |
| 08 | 03:23 | NanoVNA south | -54.4 | -76.3 | -63.8 | -79.3 |
| 09 | 03:25 | NanoVNA top (screen) | -58.2 | -65.6 | -53.8 | -76.1 |
| 10 | 03:40 | cable 1, middle, above | -53.4 | -65.3 | -67.8 | -69.4 |
| 11 | 03:40 | between cables 1 and 2, flat | -52.9 | -71.1 | -61.8 | -69.9 |
| 12 | 03:41 | cable 1, beside the barrel, flat | -63.4 | -73.8 | -70.8 | -79.4 |
| 13 | 03:42 | cable 1, middle, above, closer | -49.9 | -61.8 | -59.3 | -64.8 |
| 14 | 03:43 | cable 1, middle, flat | -64.4 | -74.3 | -69.3 | -71.8 |
| 15 | 03:57 | cable 1, antenna tip pointing at the barrel, not touching | -71.4 | -79.3 | -75.3 | -88.9 |

For comparison, section 1's taped position read -74.0 to -84.0, -88.7 to
-94.6, -74.4 to -75.9 and -94.7 to -98.2 dBm.

- Hand-held readings swing with small moves: the two passes above cable 1's
  middle differ by 3.5 to 8.5 dB, so smaller differences between spots don't
  mean much.
- The loudest spots are close above the middle of cable 1 and the
  NanoVNA's port side and top. Which one leads depends on the harmonic:
  cable 1's middle at 1210 and 1320 MHz, the top at 1430 MHz, the port side
  at 1540 MHz.
- The barrel isn't a hot spot. Lying flat beside it, the antenna read about
  the same as lying flat beside the cable's middle (within 1.5 dB at three
  harmonics, 7.6 dB lower at 1540 MHz), and 12 to 17 dB below the loudest
  spot at each harmonic. Pointed at the barrel, it read lower still, but a
  whip antenna is least sensitive straight off its tip, so that reading says
  more about the antenna's angle than about the barrel.
- The NanoVNA's north (USB) and east sides are its quietest faces at every
  harmonic.

## Conclusions

- The NanoVNA's harmonics leak out through its case and along cable 1's
  outer shield (common-mode current), not from the cable's open end.
  Section 1 shows it directly (changing what's on the end did almost
  nothing), and section 2 finds no hot spot at the end.
- Dec 10's -37.8 dBm at 1210.1 MHz is 12 dB above the loudest reading here
  (-49.9 dBm, close above cable 1's middle) and 36 to 46 dB above the taped
  position. It fits the antenna having been right against the NanoVNA or
  cable 1 that day; its position wasn't recorded. Dec 10 also had the LNA
  off, which can't explain a higher reading: switching an amplifier off can
  only lower an uncorrected one.

## Open questions

- Weaker lines between the harmonics (for example 1270.2, 1352.1 and
  1370.1 MHz) come from the setup too: like the harmonics, they're strongest
  close to the NanoVNA and cable 1. Origin not followed up.
- A spacer on the antenna and several sweeps per spot would firm up section
  2. Once there's a tinySA driver, a script can record each scan instead of a
  phone held near the antenna.
