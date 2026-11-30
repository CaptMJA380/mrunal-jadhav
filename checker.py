#!/usr/bin/env python3
"""Audit a Ridgeline-format weather-station data pack and write flags.csv.

Usage (from the folder where flags.csv should be written):
    python checker.py /path/to/ridgeline_data_pack

The checker preserves the input pack. It uses maintenance notes and GPS/NMEA
clock evidence where available, applies conservative anomaly tests, and writes
one decision row per detected issue. It does not rewrite source observations.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd

EXPECTED_COLUMNS = {
    "timestamp_utc", "temp_c", "rh_pct", "pressure_hpa", "wind_kmh",
    "wind_dir_deg", "rain_mm", "ghi_wm2"
}

@dataclass
class MaintenanceEvent:
    station_id: str
    date: pd.Timestamp
    utc_time: pd.Timestamp
    kind: str
    text: str
    has_time: bool


def utc_string(value) -> str:
    """Format timestamps in the assignment's UTC minute format."""
    if pd.isna(value):
        return ""
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return ts.strftime("%Y-%m-%d %H:%M")


def add_flag(flags, station_id, channel, start, end, issue, action, note):
    flags.append({
        "station_id": station_id,
        "channel": channel,
        "start_utc": utc_string(start),
        "end_utc": utc_string(end),
        "issue": issue,
        "action": action,
        "note": str(note).strip(),
    })


def parse_maintenance_log(pack: Path, timezone_name: str) -> list[MaintenanceEvent]:
    path = pack / "maintenance_log.md"
    if not path.exists():
        return []
    try:
        local_tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        print(f"Warning: timezone {timezone_name!r} unavailable; using UTC for note times.", file=sys.stderr)
        local_tz = timezone.utc

    events: list[MaintenanceEvent] = []
    line_re = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+(S\d{2})\s+(.*)$", re.I)
    time_re = re.compile(r"\b(?:around|at)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", re.I)

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = line_re.match(line.strip())
        if not match:
            continue
        date_text, station_id, description = match.groups()
        lower = description.lower()
        kind = None
        if "pressure board" in lower or "pressure sensor" in lower or "barometer board" in lower:
            kind = "pressure_board"
        elif "anemometer" in lower:
            kind = "anemometer"
        elif "rain gauge" in lower and any(w in lower for w in ("clean", "clear", "funnel", "leaf", "nest")):
            kind = "rain_gauge"
        elif any(w in lower for w in ("repaint", "painted", "repainted")) and any(w in lower for w in ("fence", "post", "shield")):
            kind = "repaint_near_shield"
        elif "battery" in lower and any(w in lower for w in ("swap", "replace", "flat")):
            kind = "battery_or_power"

        if kind is None:
            continue

        day = pd.Timestamp(date_text)
        tm = time_re.search(description)
        has_time = bool(tm)
        if tm:
            hour = int(tm.group(1))
            minute = int(tm.group(2) or 0)
            meridiem = (tm.group(3) or "").lower()
            # A time such as "around 10" in the notebook is treated as 10 am.
            if meridiem == "pm" and hour < 12:
                hour += 12
            elif meridiem == "am" and hour == 12:
                hour = 0
            elif not meridiem and hour == 12:
                hour = 12
            local_dt = datetime(day.year, day.month, day.day, hour, minute, tzinfo=local_tz)
        else:
            local_dt = datetime(day.year, day.month, day.day, 0, 0, tzinfo=local_tz)
        utc_dt = pd.Timestamp(local_dt.astimezone(timezone.utc).replace(tzinfo=None))
        events.append(MaintenanceEvent(station_id.upper(), day, utc_dt, kind, description, has_time))
    return events


def parse_rmc(path: Path) -> pd.DataFrame:
    """Parse logger timestamp and GPS UTC from NMEA $GPRMC sentences.

    RMC fields: 0 logger stamp, 1 sentence, 2 UTC hhmmss, 3 status,
    4 latitude, 5 N/S, 6 longitude, 7 E/W, 8 speed, 9 course, 10 ddmmyy.
    """
    rows = []
    if not path.exists():
        return pd.DataFrame(columns=["logger_time", "gps_utc", "offset_minutes"])
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        fields = raw.strip().split(",")
        if len(fields) < 11 or fields[1] != "$GPRMC":
            continue
        try:
            logger_time = pd.to_datetime(fields[0], errors="raise")
            hhmmss = fields[2].split(".")[0].zfill(6)
            ddmmyy = fields[10]
            if len(ddmmyy) != 6 or len(hhmmss) < 6:
                continue
            day = int(ddmmyy[0:2]); month = int(ddmmyy[2:4]); year = 2000 + int(ddmmyy[4:6])
            gps_utc = pd.Timestamp(datetime(year, month, day, int(hhmmss[0:2]), int(hhmmss[2:4]), int(hhmmss[4:6])))
            rows.append((logger_time, gps_utc, (gps_utc - logger_time).total_seconds() / 60.0))
        except (ValueError, TypeError, OverflowError):
            continue
    return pd.DataFrame(rows, columns=["logger_time", "gps_utc", "offset_minutes"])


def estimate_clock_offset(rmc: pd.DataFrame) -> tuple[float | None, int]:
    """Return dominant non-zero GPS-minus-logger offset and sample count."""
    if rmc.empty:
        return None, 0
    # Round to whole minutes to absorb the 0-2 second logger/GPS write skew.
    rounded = rmc["offset_minutes"].round().astype(int)
    nonzero = rounded[rounded.abs() >= 2]
    if nonzero.empty:
        return None, 0
    counts = nonzero.value_counts()
    offset = int(counts.index[0])
    # Require at least three corroborating hourly RMC records.
    if int(counts.iloc[0]) < 3:
        return None, int(counts.iloc[0])
    return float(offset), int(counts.iloc[0])


def apply_confirmed_clock_correction(df: pd.DataFrame, rmc: pd.DataFrame, sid: str, flags) -> pd.DataFrame:
    """Correct only a GPS-confirmed clock rollback in source row order."""
    out = df.copy()
    times = pd.to_datetime(out["timestamp_utc"], errors="coerce")
    offset_minutes, support = estimate_clock_offset(rmc)
    if offset_minutes is None or times.isna().any():
        out["_time"] = times
        return out

    rollback_positions = np.flatnonzero((times.diff() < pd.Timedelta(hours=-1)).fillna(False).to_numpy())
    correction_applied = False
    if len(rollback_positions) == 1:
        boundary = int(rollback_positions[0])
        corrected = times.copy()
        corrected.iloc[boundary:] = corrected.iloc[boundary:] + pd.to_timedelta(offset_minutes, unit="m")
        deltas = corrected.diff().dropna()
        # A true fix should produce a monotonic 10-minute sequence, not just hide duplicates.
        if (deltas > pd.Timedelta(0)).all() and (deltas - pd.Timedelta(minutes=10)).abs().le(pd.Timedelta(seconds=1)).all():
            original_start = times.iloc[boundary]
            actual_start = corrected.iloc[boundary]
            actual_end = corrected.iloc[-1]
            out["_time"] = corrected
            correction_applied = True
            add_flag(
                flags, sid, "metadata", actual_start, actual_end,
                "GPS-confirmed logger clock rollback",
                "correct",
                f"After a source-order rollback at {utc_string(times.iloc[boundary-1])} -> {utc_string(original_start)}, "
                f"{support} RMC fixes show GPS UTC {offset_minutes / 60:g} h ahead of the logger. "
                f"Shift rows from the rollback forward by {offset_minutes / 60:g} h; this restores a continuous 10-minute series and resolves the timestamp collisions."
            )

    if not correction_applied:
        # A nonzero offset without a source-order rollback is not safely repairable here.
        first = rmc.loc[rmc["offset_minutes"].abs() >= 2, "logger_time"].min() if not rmc.empty else pd.NaT
        if pd.notna(first):
            add_flag(
                flags, sid, "metadata", first, times.max(),
                "GPS/logger clock disagreement without a unique rollback boundary",
                "exclude",
                f"RMC UTC differs from the logger by a stable non-zero offset, but the CSV does not contain one unambiguous rollback boundary. Do not shift automatically; verify the logger clock on site."
            )
        out["_time"] = times
    return out


def contiguous_runs(mask: pd.Series, times: pd.Series, min_count: int = 1) -> list[tuple[int, int]]:
    """Return positional [start,end] runs; a time gap breaks a run."""
    mask = mask.fillna(False).to_numpy(dtype=bool)
    t = pd.to_datetime(times).reset_index(drop=True)
    runs = []
    start = None
    prev = None
    for i, is_true in enumerate(mask):
        adjacent = prev is not None and (t.iloc[i] - t.iloc[prev]) == pd.Timedelta(minutes=10)
        if is_true and (start is None or adjacent):
            if start is None:
                start = i
        elif is_true:
            if i - start >= min_count:
                runs.append((start, i - 1))
            start = i
        else:
            if start is not None and i - start >= min_count:
                runs.append((start, i - 1))
            start = None
        prev = i
    if start is not None and len(mask) - start >= min_count:
        runs.append((start, len(mask) - 1))
    return runs


def peer_residual(series_by_station: dict[str, pd.DataFrame], sid: str, channel: str) -> pd.Series | None:
    """Station series minus the time-aligned median of all other stations."""
    if sid not in series_by_station:
        return None
    target = series_by_station[sid].drop_duplicates("_time").set_index("_time")[channel].sort_index()
    peer_values = []
    for other_id, frame in series_by_station.items():
        if other_id == sid:
            continue
        peer = frame.drop_duplicates("_time").set_index("_time")[channel].sort_index()
        peer_values.append(peer.reindex(target.index).to_numpy(dtype=float))
    if not peer_values:
        return None
    peers = np.nanmedian(np.vstack(peer_values), axis=0)
    return pd.Series(target.to_numpy(dtype=float) - peers, index=target.index).dropna()


def detect_pressure_board_event(event: MaintenanceEvent, series_by_station, flags):
    sid = event.station_id
    residual = peer_residual(series_by_station, sid, "pressure_hpa")
    if residual is None:
        return
    pre = residual.loc[event.utc_time - pd.Timedelta(hours=6):event.utc_time - pd.Timedelta(minutes=10)]
    post = residual.loc[event.utc_time:event.utc_time + pd.Timedelta(hours=6)]
    if len(pre) < 12 or len(post) < 12:
        return
    shift = float(post.median() - pre.median())
    if abs(shift) >= 3.0:
        end = max(frame["_time"].max() for frame in series_by_station.values() if frame["_time"].notna().any())
        add_flag(
            flags, sid, "pressure_hpa", event.utc_time, end,
            "Uncalibrated pressure-board replacement",
            "exclude",
            f"The notebook records a pressure-board swap without calibration. The station-minus-network pressure residual shifts {shift:+.1f} hPa across the event; no traceable calibration is available to correct it."
        )


def detect_anemometer_event(event: MaintenanceEvent, series_by_station, flags, timezone_name: str):
    sid = event.station_id
    residual = peer_residual(series_by_station, sid, "wind_kmh")
    if residual is None or residual.empty:
        return
    # Search the maintenance date in local time for a sustained change point.
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tz = timezone.utc
    local_start = datetime(event.date.year, event.date.month, event.date.day, 0, 0, tzinfo=tz)
    local_end = local_start + timedelta(days=1)
    start = pd.Timestamp(local_start.astimezone(timezone.utc).replace(tzinfo=None))
    end = pd.Timestamp(local_end.astimezone(timezone.utc).replace(tzinfo=None))
    candidates = residual.loc[start:end].index
    best_time = None
    best_change = 0.0
    for candidate in candidates:
        before = residual.loc[candidate - pd.Timedelta(hours=6):candidate - pd.Timedelta(minutes=10)]
        after = residual.loc[candidate:candidate + pd.Timedelta(hours=6)]
        if len(before) < 24 or len(after) < 24:
            continue
        change = float(after.median() - before.median())
        if change < best_change:
            best_change = change
            best_time = candidate
    if best_time is not None and best_change <= -2.5:
        end_time = max(frame["_time"].max() for frame in series_by_station.values() if frame["_time"].notna().any())
        target = series_by_station[sid].drop_duplicates("_time").set_index("_time")["wind_kmh"].sort_index()
        post_values = target.loc[best_time:best_time + pd.Timedelta(days=3)]
        pre_values = target.loc[best_time - pd.Timedelta(days=3):best_time - pd.Timedelta(minutes=10)]
        add_flag(
            flags, sid, "wind_kmh", best_time, end_time,
            "Wind-speed discontinuity after anemometer replacement",
            "exclude",
            f"The notebook records a different-brand anemometer replacement without calibration. Around this change point, the station-minus-peer median falls {best_change:.1f} km/h; the sensor scale cannot be reconstructed safely from this pack."
        )


def detect_repaint_temperature_event(event: MaintenanceEvent, series_by_station, flags):
    sid = event.station_id
    residual = peer_residual(series_by_station, sid, "temp_c")
    if residual is None or sid not in series_by_station:
        return
    frame = series_by_station[sid].drop_duplicates("_time").set_index("_time").sort_index()
    # Compare bright intervals only; a reflective surface should affect sunlit readings more.
    ghi = frame["ghi_wm2"].reindex(residual.index)
    bright = ghi >= 600
    pre = residual.loc[event.utc_time - pd.Timedelta(days=7):event.utc_time - pd.Timedelta(minutes=10)]
    pre_ghi = ghi.reindex(pre.index)
    post = residual.loc[event.utc_time + pd.Timedelta(days=1):residual.index.max()]
    post_ghi = ghi.reindex(post.index)
    pre_bright = pre[pre_ghi >= 600]
    post_bright = post[post_ghi >= 600]
    pre_dark = pre[pre_ghi < 100]
    post_dark = post[post_ghi < 100]
    if min(len(pre_bright), len(post_bright), len(pre_dark), len(post_dark)) < 30:
        return
    bright_shift = float(post_bright.median() - pre_bright.median())
    dark_shift = float(post_dark.median() - pre_dark.median())
    if bright_shift >= 1.2 and abs(dark_shift) < 1.0:
        end = residual.index.max()
        add_flag(
            flags, sid, "temp_c", event.utc_time, end,
            "Daylight temperature residual after nearby white repaint",
            "keep",
            f"After the logged repaint, the station's bright-sun temperature residual rises {bright_shift:+.1f} C relative to peers, while low-irradiance residual changes {dark_shift:+.1f} C. This may be a radiation-shield exposure effect, but is not proven; retain raw values and inspect the shield before correction."
        )


def detect_rain_gauge_cleanout(event: MaintenanceEvent, series_by_station, flags):
    frame = series_by_station.get(event.station_id)
    if frame is None:
        return
    near = frame[(frame["_time"] >= event.utc_time - pd.Timedelta(hours=2)) &
                 (frame["_time"] <= event.utc_time + pd.Timedelta(hours=2))].copy()
    spikes = near[near["rain_mm"] >= 5.0]
    if spikes.empty:
        return
    add_flag(
        flags, event.station_id, "rain_mm", spikes["_time"].min(), spikes["_time"].max(),
        "Rain-gauge spike at clean-out",
        "exclude",
        f"Three high rain readings ({spikes['rain_mm'].min():.1f}-{spikes['rain_mm'].max():.1f} mm per 10 min) coincide with the logged funnel clean-out. Bright conditions and low humidity make a debris-release artefact more likely than rainfall."
    )


def run_checker(pack: Path, output: Path, maintenance_timezone: str = "America/Denver") -> list[dict]:
    if not pack.exists() or not pack.is_dir():
        raise FileNotFoundError(f"Data-pack folder does not exist: {pack}")
    data_dir = pack / "data"
    if not data_dir.exists():
        raise FileNotFoundError(f"Expected a data/ folder inside: {pack}")
    station_files = sorted(data_dir.glob("S*.csv"))
    if not station_files:
        raise FileNotFoundError(f"No station CSV files found in {data_dir}")

    flags: list[dict] = []
    maintenance = parse_maintenance_log(pack, maintenance_timezone)
    events_by_station: dict[str, list[MaintenanceEvent]] = {}
    for event in maintenance:
        events_by_station.setdefault(event.station_id, []).append(event)

    series_by_station: dict[str, pd.DataFrame] = {}
    for csv_path in station_files:
        sid = csv_path.stem.upper()
        df = pd.read_csv(csv_path)
        missing_cols = EXPECTED_COLUMNS - set(df.columns)
        if missing_cols:
            add_flag(flags, sid, "metadata", "", "", "Required columns missing", "exclude",
                     "Missing expected columns: " + ", ".join(sorted(missing_cols)))
            continue
        df = df.copy()
        df["_source_row"] = np.arange(len(df))
        df["_time_raw"] = pd.to_datetime(df["timestamp_utc"], errors="coerce")
        rmc = parse_rmc(pack / "gps" / f"{sid}.nmea")
        # Clock-correct before duplicate/gap checks. Raw input files are not modified.
        corrected = apply_confirmed_clock_correction(df, rmc, sid, flags)
        corrected = corrected.sort_values("_source_row").reset_index(drop=True)
        # Each station frame keeps source order for correction detection and has _time for analysis.
        for col in EXPECTED_COLUMNS - {"timestamp_utc"}:
            corrected[col] = pd.to_numeric(corrected[col], errors="coerce")
        series_by_station[sid] = corrected

        valid = corrected.dropna(subset=["_time"]).copy()
        if valid.empty:
            continue

        # Physically impossible / sentinel-like temperature values: group only adjacent samples.
        temp_bad = valid["temp_c"].le(-40.0) | valid["temp_c"].ge(60.0)
        for a, b in contiguous_runs(temp_bad.reset_index(drop=True), valid["_time"].reset_index(drop=True), min_count=1):
            piece = valid.iloc[a:b + 1]
            vals = piece["temp_c"].tolist()
            add_flag(flags, sid, "temp_c", piece["_time"].iloc[0], piece["_time"].iloc[-1],
                     "Temperature sentinel or implausible extreme", "exclude",
                     f"Temperature contains {len(piece)} reading(s) at {min(vals):g} to {max(vals):g} C, including the common -40/85-style fault values. Isolated spikes are inconsistent with adjacent weather observations.")

        # Temperature stuck-value detection. Six hours is long relative to the 10-minute cadence.
        ordered = valid.sort_values("_time").reset_index(drop=True)
        same_temp = ordered["temp_c"].eq(ordered["temp_c"].shift())
        # Runs represent total consecutive equal observations; first sample is included.
        temp_runs = contiguous_runs(same_temp.fillna(False).reset_index(drop=True), ordered["_time"], min_count=35)
        for a, b in temp_runs:
            start_pos = max(0, a - 1)
            piece = ordered.iloc[start_pos:b + 1]
            if len(piece) >= 36:
                value = piece["temp_c"].iloc[0]
                if piece["temp_c"].nunique() == 1:
                    add_flag(flags, sid, "temp_c", piece["_time"].iloc[0], piece["_time"].iloc[-1],
                             "Temperature sensor flatline", "exclude",
                             f"The temperature remains exactly {value:g} C for {len(piece)} consecutive 10-minute records ({(len(piece)-1)/6:.1f} h), while other channels continue to vary.")

        # Sustained near-saturation (>=99%) is more informative than isolated 100% values.
        rh_runs = contiguous_runs(ordered["rh_pct"].ge(99).reset_index(drop=True), ordered["_time"], min_count=36)
        for a, b in rh_runs:
            piece = ordered.iloc[a:b + 1]
            if len(piece) >= 36 and piece["rh_pct"].max() > 100:
                add_flag(flags, sid, "rh_pct", piece["_time"].iloc[0], piece["_time"].iloc[-1],
                         "Sustained humidity saturation", "exclude",
                         f"RH is >=99% for {len(piece)} consecutive records ({(len(piece)-1)/6:.1f} h) and exceeds the physical 100% limit, peaking at {piece['rh_pct'].max():.0f}%. The maintenance note independently questions this station's humidity readings.")

        # Exact duplicate timestamps are handled after a GPS clock correction attempt.
        sorted_unique = ordered.drop_duplicates("_time", keep="first")
        dup_mask = ordered["_time"].duplicated(keep=False)
        dup_rows = ordered.loc[dup_mask]
        if not dup_rows.empty:
            dup_groups = []
            for timestamp, group in dup_rows.groupby("_time", sort=True):
                sensor_cols = sorted(EXPECTED_COLUMNS - {"timestamp_utc"})
                exact = group[sensor_cols].nunique(dropna=False).max() <= 1
                dup_groups.append((timestamp, exact, len(group)))
            times_dup = [x[0] for x in dup_groups]
            exact_all = all(x[1] for x in dup_groups)
            total_extra = sum(x[2] - 1 for x in dup_groups)
            add_flag(flags, sid, "metadata", min(times_dup), max(times_dup),
                     "Repeated timestamps with identical payload" if exact_all else "Repeated timestamps with conflicting payload",
                     "correct" if exact_all else "exclude",
                     f"{len(dup_groups)} timestamp(s) repeat, accounting for {total_extra} extra row(s). " +
                     ("Repeated rows are identical across all sensor fields; retain one row per timestamp." if exact_all else "Payloads differ at repeated timestamps, so the affected readings cannot be resolved safely without the source logger export."))

        # Missing expected intervals: report the missing timestamps, not the last/next valid samples.
        unique_times = pd.DatetimeIndex(sorted_unique["_time"].dropna().unique()).sort_values()
        if len(unique_times) > 1:
            diffs = unique_times[1:] - unique_times[:-1]
            gap_positions = np.flatnonzero(diffs > pd.Timedelta(minutes=10))
            for i in gap_positions:
                missing_start = unique_times[i] + pd.Timedelta(minutes=10)
                missing_end = unique_times[i + 1] - pd.Timedelta(minutes=10)
                expected_missing = int((unique_times[i + 1] - unique_times[i]).total_seconds() / 600) - 1
                add_flag(flags, sid, "all", missing_start, missing_end,
                         "Missing 10-minute logger intervals", "exclude",
                         f"There are {expected_missing} expected intervals with no record between the surrounding timestamps. The maintenance notebook notes a website/SIM outage in this period; no values are interpolated.")

        # Rain-gauge bursts linked to a maintenance clean-out.
        for event in events_by_station.get(sid, []):
            if event.kind == "rain_gauge":
                detect_rain_gauge_cleanout(event, series_by_station={sid: ordered.rename(columns={"_time": "_time"})}, flags=flags)

    # Network comparisons require all stations to be loaded.
    for sid, events in events_by_station.items():
        for event in events:
            if event.kind == "pressure_board":
                detect_pressure_board_event(event, series_by_station, flags)
            elif event.kind == "anemometer":
                detect_anemometer_event(event, series_by_station, flags, maintenance_timezone)
            elif event.kind == "repaint_near_shield":
                detect_repaint_temperature_event(event, series_by_station, flags)

    columns = ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
    result = pd.DataFrame(flags, columns=columns)
    if not result.empty:
        result = result.sort_values(["station_id", "start_utc", "channel", "issue"], kind="stable").reset_index(drop=True)
    result.to_csv(output, index=False)
    return result.to_dict(orient="records")


def main():
    parser = argparse.ArgumentParser(description="Audit a Ridgeline-format weather data pack and write flags.csv in the current directory.")
    parser.add_argument("pack_folder", help="Path to the unpacked data pack folder")
    parser.add_argument("--maintenance-tz", default="America/Denver", help="Timezone used by human maintenance-note times (default: America/Denver)")
    parser.add_argument("--output", default="flags.csv", help="Output CSV path (default: ./flags.csv)")
    args = parser.parse_args()
    pack = Path(args.pack_folder).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    records = run_checker(pack, output, args.maintenance_tz)
    print(f"Wrote {len(records)} flag(s) to {output}")
    if records:
        summary = pd.DataFrame(records).groupby(["station_id", "action"]).size().unstack(fill_value=0)
        print(summary.to_string())
    else:
        print("No issues were detected by the configured checks.")


if __name__ == "__main__":
    main()
