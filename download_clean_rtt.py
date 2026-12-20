import re
import zipfile
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw/rtt")
CLEAN_DIR = Path("data/clean/rtt")
SUMMARY_PATH = CLEAN_DIR / "rtt_run_summary.csv"

ID_COLS = [
    "Period",
    "Provider Parent Org Code", "Provider Parent Name",
    "Provider Org Code", "Provider Org Name",
    "Commissioner Parent Org Code", "Commissioner Parent Name",
    "Commissioner Org Code", "Commissioner Org Name",
    "RTT Part Type", "RTT Part Description",
    "Treatment Function Code", "Treatment Function Name",
]
TOTAL_COL = "Total All"
UNKNOWN_COL = "Patients with unknown clock start date"
PART3 = "Part_3"
TOTAL_ONLY_LABEL = "Total only (new RTT periods)"
WEEK_LABEL = r"Gt (\d+)(?: To (\d+))? Weeks SUM 1"
MEASURE_WAIT = "Waiting by week"
MEASURE_UNKNOWN = "Waiting, unknown clock start"
MEASURE_NEW = "New RTT periods"

# The check method found for September 2026, the reference month
BASELINE_CHECK = "incl unknown"

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def year_month(text):
    """Turn text like 'Sep26', 'September 2026' or 'RTT-September-2026' into '2026-09'."""
    m = re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[^a-z0-9]*(\d{4}|\d{2})",
                  text, re.IGNORECASE)
    if not m:
        return None
    year = int(m.group(2))
    if year < 100:
        year += 2000
    return f"{year}-{MONTHS[m.group(1).lower()]:02d}"


def period_key(text):
    """Turn a Period value into 'YYYY-MM', whether it's '2026-09', 'Sep 2026' or similar."""
    m = re.search(r"(\d{4})-(\d{2})", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return year_month(text)


def clean_month(zip_path, out_path, month):
    """Clean one month of RTT data, save it to Parquet and return the run numbers."""
    stats = {"file": zip_path.name}

    # Step 1: load the CSV from the ZIP
    with zipfile.ZipFile(zip_path) as z:
        csv_name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(csv_name) as f:
            df = pd.read_csv(f, dtype=str)
    stats["rows_in"] = len(df)

    week_cols = [c for c in df.columns if re.fullmatch(WEEK_LABEL, c)]
    count_cols = week_cols + [UNKNOWN_COL]
    stats["week_cols"] = len(week_cols)
    missing = [c for c in ID_COLS + [TOTAL_COL, UNKNOWN_COL] if c not in df.columns]
    if missing or len(week_cols) != 105:
        raise ValueError(f"missing columns {missing}; week columns {len(week_cols)}")

    # Check that the Period values match the month in the filename
    keys = {period_key(str(p)) for p in df["Period"].dropna().unique()}
    if None in keys or keys != {month}:
        found = sorted(str(k) for k in keys)
        raise ValueError(f"Period values {found} do not match file month {month}")
    stats["period_values"] = "; ".join(sorted(keys))

    # Step 2: remove Total rows
    is_total = df["Treatment Function Name"].str.strip() == "Total"
    stats["total_rows_removed"] = int(is_total.sum())
    df = df[~is_total].reset_index(drop=True)
    df["row_id"] = df.index
    df[TOTAL_COL] = pd.to_numeric(df[TOTAL_COL], errors="coerce")

    is_p3 = df["RTT Part Type"].str.strip() == PART3
    p3_ids = df.loc[is_p3, "row_id"].tolist()

    # Step 5 (part 1): count blanks, then convert counts to numbers
    stats["blank_cells"] = int(df[count_cols].isna().sum().sum())
    stats["part3_weekly_cells"] = int(df.loc[is_p3, count_cols].notna().sum().sum())
    df[count_cols] = df[count_cols].apply(lambda s: pd.to_numeric(s, errors="coerce"))

    # Steps 5, 3 and 4: keep only non-zero cells while wide, then reshape them
    zeros = 0
    pieces = []
    for col in count_cols:
        s = df[col]
        zeros += int((s == 0).sum())
        keep_rows = s.notna() & (s > 0) & ~is_p3
        if keep_rows.any():
            pieces.append(pd.DataFrame({
                "row_id": df.loc[keep_rows, "row_id"],
                "measure": MEASURE_UNKNOWN if col == UNKNOWN_COL else MEASURE_WAIT,
                "week_label": col,
                "count": s[keep_rows],
            }))
    stats["zero_cells_removed"] = zeros

    p3_rows = df.loc[is_p3 & df[TOTAL_COL].notna(), ["row_id", TOTAL_COL]]
    stats["part3_rows"] = len(p3_rows)
    pieces.append(pd.DataFrame({
        "row_id": p3_rows["row_id"],
        "measure": MEASURE_NEW,
        "week_label": TOTAL_ONLY_LABEL,
        "count": p3_rows[TOTAL_COL],
    }))
    long = pd.concat(pieces, ignore_index=True)

    # Step 6: week number from the label, using the upper bound
    ext = long["week_label"].str.extract(WEEK_LABEL)
    long["week"] = pd.to_numeric(ext[1].fillna(ext[0]), errors="coerce").astype("Int64")

    # Step 7: check each non-Part_3 row against Total All, with and without unknown-start
    totals = df.set_index("row_id")[TOTAL_COL]
    stats["blank_total_all"] = int(totals.isna().sum())
    t = totals[totals.notna()].drop(p3_ids, errors="ignore")
    stats["rows_checked"] = len(t)

    weekly = long[long["week_label"] != TOTAL_ONLY_LABEL]
    sum_all = weekly.groupby("row_id")["count"].sum().reindex(t.index, fill_value=0)
    sum_weeks = (weekly[weekly["week_label"] != UNKNOWN_COL]
                 .groupby("row_id")["count"].sum()
                 .reindex(t.index, fill_value=0))
    stats["match_incl_unknown"] = int((sum_all == t).sum())
    stats["match_weeks_only"] = int((sum_weeks == t).sum())
    use_unknown = stats["match_incl_unknown"] >= stats["match_weeks_only"]
    stats["check_uses"] = "incl unknown" if use_unknown else "weeks only"
    chosen = sum_all if use_unknown else sum_weeks
    stats["rows_failing"] = int((chosen != t).sum())

    # Step 8: join identifying columns back and save to Parquet
    ids = df[["row_id"] + ID_COLS]
    out = long.merge(ids, on="row_id", how="left")
    out = out[["row_id"] + ID_COLS + ["measure", "week_label", "week", "count"]]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(out_path, index=False)

    # Step 9: record the numbers
    stats["rows_out"] = len(out)
    stats["rows_waiting"] = int((out["measure"] != MEASURE_NEW).sum())
    stats["rows_new_periods"] = int((out["measure"] == MEASURE_NEW).sum())
    return stats


def status_for(stats):
    """Return OK or CHECK, with the reasons for anything that needs a look."""
    reasons = []
    if stats["rows_failing"] > 0:
        reasons.append(f"{stats['rows_failing']} rows fail the check")
    if stats["check_uses"] != BASELINE_CHECK:
        reasons.append(f"check method is '{stats['check_uses']}', "
                       f"September 2026 used '{BASELINE_CHECK}'")
    if reasons:
        return "CHECK", "; ".join(reasons)
    return "OK", ""


def main():
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for zip_path in sorted(RAW_DIR.glob("rtt_*.zip")):
        month = zip_path.stem[len("rtt_"):]
        out_path = CLEAN_DIR / f"rtt_{month}.parquet"
        if out_path.exists():
            out_path.unlink()          # remove the previous run's output for this month
        try:
            stats = clean_month(zip_path, out_path, month)
            stats["status"], stats["notes"] = status_for(stats)
        except Exception as e:
            stats = {"file": zip_path.name, "status": "ERROR", "notes": str(e)}
        stats["month"] = month
        results.append(stats)
        print(f"{month}  {stats['status']:<5}  check={str(stats.get('check_uses')):<17} "
              f"week_cols={stats.get('week_cols')}  rows_out={stats.get('rows_out')}  "
              f"failing={stats.get('rows_failing')}")
        if stats["notes"]:
            print(f"         {stats['notes']}")

    summary = pd.DataFrame(results)
    summary.to_csv(SUMMARY_PATH, index=False)
    print(f"\n{len(results)} files processed. Summary saved to {SUMMARY_PATH}")
    print(summary["status"].value_counts().to_string())


if __name__ == "__main__":
    main()