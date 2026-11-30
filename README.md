Full name: [YOUR FULL NAME]
Email: [YOUR EMAIL]
Video: [UNLISTED VIDEO LINK]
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

Do not copy the supplied data pack into this repository or publish it. The assignment says it is for this assessment only.

## Test the checker without the private data pack

```bash
python -m unittest discover -s tests -v
```

The smoke test builds a tiny synthetic pack with new station IDs and checks duplicate/gap handling.

## What the checks do

- **Time integrity:** compares `$GPRMC` UTC time/date with the logger timestamp. A clock correction is suggested only when a stable GPS offset and one source-order rollback jointly support a repair.
- **Sequence integrity:** detects repeated timestamps, exact duplicate payloads, and missing 10-minute intervals. Identical duplicate rows are safe to deduplicate; conflicting payloads are not silently resolved.
- **Sensor behaviour:** checks impossible/sentinel-like temperature readings, prolonged temperature flatlines, sustained humidity saturation, and unusually large rain-gauge bursts.
- **Maintenance-linked checks:** compares pressure and wind channels with the rest of the network around a logged instrument change. It also checks for a sunlight-specific temperature residual after the logged repaint.
- **Decision output:** each row includes the station, channel, time interval, issue, recommended action (`exclude`, `correct`, or `keep`), and one-sentence evidence.

Thresholds are conservative screening rules, not universal meteorological limits. See [approach.md](approach.md) for the rationale and alternatives considered.

## Supplied-pack result

The supplied pack produced 13 review rows: 10 `exclude`, 2 `correct`, and 1 `keep`. The highest-priority field visit is S06 because its logger clock shifts by six hours after the battery replacement; the GPS evidence makes the timestamp correction deterministic. The one-page coordinator brief is available as [report.html](report.html) and print-ready [report.pdf](report.pdf); the decision reflection draft is [DECISIONS.md](DECISIONS.md).

## What is not automated

- No sensor value is corrected from a neighbouring station alone. Pressure and wind changes without calibration are excluded rather than rescaled.
- Missing data are not interpolated.
- Low-confidence patterns are retained with a review note rather than automatically rejected.
- The checker does not claim field calibration or ground truth. The pack README says the weather values are ERA5-based while station hardware and volunteer notes are fictional; the output is therefore an evidence-led audit of the supplied assessment scenario.

## Before submission

1. Replace the first four placeholders with your details and unlisted recording link.
2. Rewrite `DECISIONS.md` in your own words and make sure you can defend every decision.
3. Add your complete AI conversation exports to `ai_logs/`. `ai_logs/session-notes.md` is only a process note, not a substitute for the required full export.
4. Record the 3-minute walkthrough described in `video_script.md`.
5. Upload this folder to a public GitHub repository named `firstname-lastname`. Do not upload the data pack.
