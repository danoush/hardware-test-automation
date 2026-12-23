# 2026-12-22: The calibration and identity checks on the bench

Code: commit `49a2724`, which adds `config/calibrations.toml` (the calibration
each slot should hold) and moves the NanoVNA driver onto the shared serial
shell with an identity check. Both sweep files record `code_version: 49a2724`,
with no uncommitted changes. Setup: the usual thru, cable 2's male end on the
barrel at the end of cable 1.

## 1. Slot 2 on COM3 (07:34:41)

`python scripts/bench_nanovna.py thru_check 2 thru` printed
`Slot 2 holds its expected calibration: SOLT at the cable ends, 50 kHz to 900 MHz, Nov 19`
and passed (`thru_check_073441.csv`, `cal_check: expected`, fingerprint
`0ae4dddd085c`). Worst point from 50 kHz to 676 MHz: -0.051 dB at
486.023 MHz; up to 900 MHz: -0.102 dB at 846.003 MHz.

## 2. Slot 3 refused before measuring

`python scripts/bench_nanovna.py pad_check 3 pad_3db`:

```
1.2.50
Calibration fingerprint: 5f2e78168fb8
Port COM3 is open, closing it now
Refusing to measure: slot 3 holds calibration 5f2e78168fb8, but slot 3 has no entry in config/calibrations.toml. If you recalibrated it, check the thru first: python scripts/bench_nanovna.py thru_check 3 thru
```

- Nothing was swept or saved. `5f2e78168fb8` is slot 3's calibration (the one
  made with a 10 dB pad on the end of cable 2), seen here for the first time.
  Its error terms weren't saved: the script saves a calibration's record only
  after sweeping on it.
- The port closes before the refusal prints because Python prints a
  `SystemExit` message as the script exits, after the `with` block has sent
  `resume` and closed the port.
- To use slot 3 again: set up its thru (the 10 dB pad on cable 2's end) and run
  `thru_check 3 thru`. On a PASS the script prints the entry to add.

## 3. A tinySA on COM3 (07:38:30)

The tinySA was plugged in first and the NanoVNA second, so the tinySA got COM3
and the NanoVNA COM6, as found on Dec 15.

- `thru_check 2 thru` stopped with
  `ConnectionError: COM3 isn't a NanoVNA-H: 'info' starts with 'tinySA ULTRA+ ZS406'`.
  The driver sends only an empty line and `info` before refusing, and neither
  changes anything. The old driver's first command, `recall 2`, would have
  loaded the tinySA's settings preset 2.
- `thru_check 2 thru --port COM6` passed (`thru_check_073830.csv`,
  `cal_check: expected`, fingerprint `0ae4dddd085c`). Worst point from 50 kHz
  to 676 MHz: -0.041 dB at 513.021 MHz; up to 900 MHz: -0.054 dB at
  846.003 MHz.
- COM3 again gave the same refusal.

## Against earlier sessions

Both thru runs fall inside the Nov 19 range (within 0.09 dB up to 676 MHz and
0.12 dB up to 900 MHz; [`../2026-11-19/NOTES.md`](../2026-11-19/NOTES.md)).
Their S11, which with the thru connected is port 2's own reflection, is
-40.9 dB at 50 kHz and peaks at -19.7 dB at 603 to 630 MHz, as in the Dec 5
analysis (-40 dB at 50 kHz, about -20 dB near 600 MHz).
