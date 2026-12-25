# 2026-12-23: The port search and the unverified factory calibration on the bench

Code: commit `c15e54c`, which adds the port search (`shell_ports()` and
`find_port()` in `core/serial_shell.py`; both bench scripts search when no port
is given) and marks slot 0's factory calibration `verified = false` in
`config/calibrations.toml`. Every file here records `code_version: c15e54c`,
with no uncommitted changes. Setup: the usual thru, cable 2's male end on the
barrel at the end of cable 1. The tinySA's input was left open, so its two
scans hold only its own noise (peaks of -91.4 and -92.3 dBm, 8.5 and 7.5 dB
above the window's median): they record which port the script found, not a
measurement.

## 1. The NanoVNA alone (13:12:58)

`python scripts/bench_nanovna.py thru_check 2 thru`, with no `--port`, found the
NanoVNA-H on COM3 and passed (`thru_check_131258.csv`, `cal_check: expected`,
fingerprint `0ae4dddd085c`). Worst point from 50 kHz to 676 MHz: -0.087 dB at
486.023 MHz; up to 900 MHz: -0.115 dB at 900 MHz.

## 2. The tinySA plugged in first (COM3), the NanoVNA second (COM6)

- `thru_check 2 thru` found the NanoVNA-H on COM6 and passed
  (`thru_check_131838.csv`, 13:18:38). Worst point from 50 kHz to 676 MHz:
  -0.046 dB at 504.022 MHz; up to 900 MHz: +0.057 dB at 891 MHz.
- `pad_check 0 pad_3db` was refused before sweeping, and nothing was saved:

```
Port COM6 is open, closing it now
Found the NanoVNA-H on COM6
1.2.50
Calibration fingerprint: 7b0741b17163
Port COM6 is open, closing it now
Refusing to measure: slot 0 holds its listed calibration 7b0741b17163 (factory calibration, loads at power-on), but config/calibrations.toml marks it verified = false, so only the thru may be measured on it
```

  The first line is the search closing its probe of COM6 before the script
  opens the port again for the run. Its probe of COM3 (the tinySA) printed
  nothing: the driver closes the port without a message when the identity
  check fails. Under the Dec 22 config, which listed the factory calibration
  as slot 0's expected one, this command would have measured the pad.
- `python scripts/bench_tinysa.py port_check 200 --lna off --harmonics 1`, with
  no port, found the tinySA Ultra on COM3 (`port_check_132107/`, 13:21:08,
  calibration fingerprint `bbe0eba5e603`, scan 0.42 s).

## 3. The NanoVNA plugged in first (COM3), the tinySA second (COM8)

- `thru_check 2 thru` found the NanoVNA-H on COM3 and passed
  (`thru_check_132909.csv`, 13:29:09; the sweep took 0.471 s). Worst point from
  50 kHz to 676 MHz: -0.032 dB at 243.036 MHz, which the script prints as
  `PASS: worst error +0.032 dB at 243.036 MHz` (the grade is measured loss
  minus nominal); up to 900 MHz: +0.090 dB at 873 MHz.
- The tinySA got COM8, the number Dec 15 found for the lower socket, and
  `port_check` found it there (`port_check_132932/`, 13:29:33, fingerprint
  `bbe0eba5e603`, scan 0.41 s).

Neither tinySA scan stalled. Both stalls so far (Dec 16 and 17) were a
session's first run; this session's first scan ran normally.

## 4. Three runs with a 10 dB pad left on

At 13:16:27 (COM3), 13:17:40 (COM6) and 13:28:06 (COM3) the thru check ran with
a 10 dB pad still screwed onto cable 2's end: `thru_check_131627.csv`,
`thru_check_131740.csv` and `thru_check_132806.csv`. All three read about
-9.9 dB and failed, as they should: catching a setup mistake like this is what
the session-start thru check is for. Their headers say `part: thru`, which is
wrong; they stay in the record, like the Nov 19 slot 3 mix-up, and a chart of
thru checks has to leave them out by name. As a side result, the pad read
-9.910, -9.912 and -9.912 dB at 50 kHz and -9.351, -9.347 and -9.270 dB at
900 MHz; it was off for the 13:18 thru and back on for the third run.

## Against earlier sessions

The three thru runs fall inside the Nov 19 range (within 0.09 dB up to 676 MHz
and 0.12 dB up to 900 MHz; [`../2026-11-19/NOTES.md`](../2026-11-19/NOTES.md)).
Their S11, which with the thru connected is port 2's own reflection, is -40.7
to -40.9 dB at 50 kHz and peaks at -19.4 to -20.7 dB between 585 and 603 MHz,
as on Dec 22 (-40.9 dB at 50 kHz, -19.7 dB at 603 to 630 MHz). COM3 went to
whichever instrument was plugged in first, and the second got its socket's
number, as found on Dec 15.
