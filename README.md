Full name: Mrunal Jadhav

Email: mrunaljadhav303@gmail.com

Video: https://drive.google.com/file/d/1--SYyFibqdkkAFLIdzrMdjImQZHchDqj/view?usp=sharing

Run: `python checker.py /path/to/unpacked_data_pack`

# Weather Network Data Quality Audit

A compact, explainable checker for the Aeron AI Research Engineer Intern assignment. It audits the station CSVs, compares station behaviour with the network, reads maintenance notes, validates timestamps against NMEA GPS time, and writes `flags.csv` to the current working directory.

## Run it

Requirements: Python 3.10+ and the packages in `requirements.txt`.

```bash
python -m pip install -r requirements.txt
python checker.py /path/to/unpacked_data_pack
```

The checker writes `flags.csv` into the directory from which you run the command (or use `--output /path/to/flags.csv`). The data pack itself is read-only. Human maintenance-note times are assumed to be in `America/Denver`; override this when needed:

```bash
python checker.py /path/to/unpacked_data_pack --maintenance-tz America/Denver
```

## Test the checker without the private data pack

```bash
python -m unittest discover -s tests -v
```


## What the checks do

- **Time integrity:** compares `$GPRMC` UTC time/date with the logger timestamp. A clock correction is suggested only when a stable GPS offset and one source-order rollback jointly support a repair.
- **Sequence integrity:** detects repeated timestamps, exact duplicate payloads, and missing 10-minute intervals. Identical duplicate rows are safe to deduplicate; conflicting payloads are not silently resolved.
- **Sensor behaviour:** checks impossible/sentinel-like temperature readings, prolonged temperature flatlines, sustained humidity saturation, and unusually large rain-gauge bursts.
- **Maintenance-linked checks:** compares pressure and wind channels with the rest of the network around a logged instrument change. It also checks for a sunlight-specific temperature residual after the logged repaint.
- **Decision output:** each row includes the station, channel, time interval, issue, recommended action (`exclude`, `correct`, or `keep`), and one-sentence evidence.



## What is not automated

- No sensor value is corrected from a neighbouring station alone. Pressure and wind changes without calibration are excluded rather than rescaled.
- Missing data are not interpolated.
- Low-confidence patterns are retained with a review note rather than automatically rejected.
- The checker does not claim field calibration or ground truth. The pack README says the weather values are ERA5-based while station hardware and volunteer notes are fictional; the output is therefore an evidence-led audit of the supplied assessment scenario.
