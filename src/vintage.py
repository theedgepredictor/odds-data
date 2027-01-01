"""Archive observed odds and replay source quotes at a pregame cutoff."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd


CAPTURE_COLUMNS = [
    "provider", "observed_at", "kickoff", "is_live", "market_id", "outcome_id",
    "option_type_id", "event_status",
]
SNAPSHOT_KEYS = ["market_kind", "provider", "season", "event_id", "book_id"]
MARKET_KINDS = ("game_lines", "player_props")


def utc_time(value):
    """Accept only timestamps with an explicit timezone."""
    try:
        stamp = pd.Timestamp(value)
        return stamp.tz_convert("UTC") if stamp.tzinfo is not None else pd.NaT
    except (TypeError, ValueError, OverflowError):
        return pd.NaT


def utc_column(rows, name):
    if name not in rows:
        return pd.Series(pd.NaT, index=rows.index, dtype="datetime64[ns, UTC]")
    values = rows[name]
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        return values.dt.tz_convert("UTC")
    return pd.to_datetime(values.map(utc_time), utc=True)


def attach_capture(lines, games, observed_at):
    """Attach the Action Network schedule seen by this fetch, keyed by event."""
    schedule = games.reindex(columns=["id", "start_time"]).dropna(subset=["id"]).copy()
    schedule["start_time"] = utc_column(schedule, "start_time")
    schedule = schedule.drop_duplicates().drop_duplicates("id", keep=False)
    out = lines.copy()
    out["provider"] = "action_network"
    out["observed_at"] = observed_at
    start_by_event = schedule.set_index("id")["start_time"]
    out["kickoff"] = pd.to_datetime(out["event_id"].map(start_by_event), utc=True)
    statuses = games.reindex(columns=["id", "status"]).dropna().drop_duplicates()
    status_by_event = statuses.drop_duplicates("id", keep=False).set_index("id")["status"]
    out["event_status"] = out["event_id"].map(status_by_event)
    return out


def classify(rows):
    """Compare each capture to the kickoff recorded with it, keeping unknowns."""
    observed = utc_column(rows, "observed_at")
    kickoff = utc_column(rows, "kickoff")
    live = rows.get("is_live", pd.Series(False, index=rows.index))
    live = live.astype("string").str.lower().isin(["true", "1", "1.0"])
    inferred = rows.get("open_inferred", pd.Series(False, index=rows.index)).eq(True)
    status = pd.Series("unknown", index=rows.index)
    status.loc[observed.lt(kickoff) & ~inferred] = "pregame"
    event_status = rows.get("event_status", pd.Series(index=rows.index, dtype="string"))
    completed = event_status.eq("complete").fillna(False)
    status.loc[observed.ge(kickoff) | live | completed] = "at_or_after_kickoff"
    return status


def write_capture(lines, week_path):
    """Save this pull beside the legacy weekly parquet before deduping or inferring odds."""
    directory = Path(week_path).parent / "observations"
    directory.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as handle:
        pending = Path(handle.name)
    try:
        lines.drop_duplicates().to_parquet(pending, index=False)
        pending.rename(pending.with_suffix(".parquet"))
    finally:
        pending.unlink(missing_ok=True)


def replay(rows, cutoff):
    """Select each book's latest eligible capture, preserving all quotes in it."""
    cutoff = utc_time(cutoff)
    if pd.isna(cutoff):
        raise ValueError("cutoff must include a timezone")
    observed = utc_column(rows, "observed_at")
    available = rows.loc[observed.le(cutoff) & classify(rows).eq("pregame")].copy()
    if available.empty:
        return available
    available = available.dropna(subset=SNAPSHOT_KEYS)
    available["observed_at"] = observed
    latest = available.groupby(SNAPSHOT_KEYS)["observed_at"].transform("max")
    return available.loc[available["observed_at"].eq(latest)].drop_duplicates()


def read_rows(root, season):
    frames = []
    for kind in MARKET_KINDS:
        pattern = str(season) if season else "*"
        processed = root / "processed" / "football" / "nfl" / kind
        raw = root / "raw" / "football" / "nfl" / kind
        for path in sorted(processed.glob(f"{pattern}.parquet")):
            legacy = pd.read_parquet(path, columns=["season", "event_id"])
            frames.append(legacy.assign(market_kind=kind, history="legacy"))
        for path in sorted(raw.glob(f"{pattern}/*/observations/*.parquet")):
            frames.append(pd.read_parquet(path).assign(market_kind=kind, history="captured"))
    if not frames:
        return pd.DataFrame(columns=[*SNAPSHOT_KEYS, "history"])
    return pd.concat(frames, ignore_index=True)


def coverage(rows):
    """Count rows and distinct observed events by market, season, and vintage."""
    groups = ["season", "market_kind", "history"]
    summary = rows.assign(vintage=classify(rows)).groupby(
        [*groups, "vintage"], dropna=False
    )["event_id"].agg(rows="size", events="nunique")
    totals = rows.groupby(groups, dropna=False)["event_id"].nunique()
    return summary.join(totals.rename("total_events"), on=groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--season", type=int)
    parser.add_argument("--cutoff", help="ISO timestamp including a UTC offset")
    parser.add_argument("--output", type=Path, help="new Parquet file for the replay")
    args = parser.parse_args()
    if bool(args.cutoff) != bool(args.output):
        parser.error("--cutoff and --output are required together")
    rows = read_rows(args.data, args.season)
    print(coverage(rows).to_string())
    if args.output:
        try:
            selected = replay(rows, args.cutoff)
        except ValueError as error:
            parser.error(str(error))
        with args.output.open("xb") as destination:
            selected.to_parquet(destination, index=False)


if __name__ == "__main__":
    main()
