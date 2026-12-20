import re
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw/ae")
CLEAN_DIR = Path("data/clean/ae")
SUMMARY_PATH = CLEAN_DIR / "ae_run_summary.csv"

ID_COLS = ["Period", "Org Code", "Parent Org", "Org name"]
TOTAL_CODE = "Total"

EXPECTED_MEASURES = [
    "A&E attendances Type 1",
    "A&E attendances Type 2",
    "A&E attendances Other A&E Department",
    "A&E attendances Booked Appointments Type 1",
    "A&E attendances Booked Appointments Type 2",
    "A&E attendances Booked Appointments Other Department",
    "Attendances over 4hrs Type 1",
    "Attendances over 4hrs Type 2",
    "Attendances over 4hrs Other Department",
    "Attendances over 4hrs Booked Appointments Type 1",
    "Attendances over 4hrs Booked Appointments Type 2",
    "Attendances over 4hrs Booked Appointments Other Department",
    "Patients who have waited 4-12 hs from DTA to admission",
    "Patients who have waited 12+ hrs from DTA to admission",
    "Emergency admissions via A&E - Type 1",
    "Emergency admissions via A&E - Type 2",
    "Emergency admissions via A&E - Other A&E department",
    "Other emergency admissions",
]

# (attendances, attendances over 4 hours) - over 4 hours can't exceed attendances
OVER4_PAIRS = [
    ("A&E attendances Type 1", "Attendances over 4hrs Type 1"),
    ("A&E attendances Type 2", "Attendances over 4hrs Type 2"),
    ("A&E attendances Other A&E Department", "Attendances over 4hrs Other Department"),
]

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def year_month(text):
    """Turn text like 'Sep26', 'September 2026' or 'MSitAE-SEPTEMBER-2024' into '2024-09'."""
    m = re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[^a-z0-9]*(\d{4}|\d{2})",
                  text, re.IGNORECASE)
    if not m:
        return None
    year = int(m.group(2))
    if year < 100:
        year += 2000
    return f"{year}-{MONTHS[m.group(1).lower()]:02d}"


def period_key(text):
    """Turn a Period value into 'YYYY-MM'."""
    m = re.search(r"(\d{4})-(\d{2})", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return year_month(text)


def clean_month(csv_path, out_path, month):
    """Clean one month of A&E data, save it to Parquet and return the run numbers."""
    stats = {"file": csv_path.name}

    df = pd.read_csv(csv_path, dtype=str)
    stats["rows_in"] = len(df)

    # Check the expected columns are present, then set aside any others
    missing = [c for c in ID_COLS + EXPECTED_MEASURES if c not in df.columns]
    if missing:
        raise ValueError(f"missing expected columns {missing}")
    dropped = [c for c in df.columns if c not in ID_COLS + EXPECTED_MEASURES]
    stats["dropped_columns"] = "; ".join(str(c) for c in dropped)
    stats["dropped_nonblank_cells"] = int(df[dropped].notna().sum().sum()) if dropped else 0
    stats["measure_cols"] = len(EXPECTED_MEASURES)

    # Separate the Total control row from the organisation rows
    is_total = df["Org Code"].str.strip().str.lower() == TOTAL_CODE.lower()
    if int(is_total.sum()) != 1:
        raise ValueError(f"expected 1 Total row, found {int(is_total.sum())}")
    total = df.loc[is_total, EXPECTED_MEASURES].apply(pd.to_numeric, errors="coerce").iloc[0]
    orgs = df.loc[~is_total, ID_COLS + EXPECTED_MEASURES].copy()
    stats["org_rows"] = len(orgs)

    # Check that every organisation row has the month in its filename
    keys = {period_key(str(p)) for p in orgs["Period"].dropna().unique()}
    if None in keys or keys != {month}:
        found = sorted(str(k) for k in keys)
        raise ValueError(f"Period values {found} do not match file month {month}")

    orgs[EXPECTED_MEASURES] = orgs[EXPECTED_MEASURES].apply(pd.to_numeric, errors="coerce")
    stats["blank_cells"] = int(orgs[EXPECTED_MEASURES].isna().sum().sum())
    stats["blank_total_cells"] = int(total.isna().sum())

    # Control-total check: organisations add up to the Total row, blanks counted as zero
    sums = orgs[EXPECTED_MEASURES].fillna(0).sum()
    checked = [m for m in EXPECTED_MEASURES if pd.notna(total[m])]
    mismatched = [m for m in checked if sums[m] != total[m]]
    stats["measures_checked"] = len(checked)
    stats["measures_mismatched"] = len(mismatched)
    stats["mismatch_detail"] = "; ".join(
        f"{m}: orgs {sums[m]:g} vs total {total[m]:g}" for m in mismatched)

    # Consistency: over-4-hour counts can't exceed attendances
    stats["over4_exceeds_attendances"] = sum(
        int((orgs[over4] > orgs[att]).sum()) for att, over4 in OVER4_PAIRS)

    # Reshape to one row per organisation per measure (blanks kept as missing)
    long = orgs.melt(id_vars=ID_COLS, value_vars=EXPECTED_MEASURES,
                     var_name="measure", value_name="value")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    long.to_parquet(out_path, index=False)
    stats["rows_out"] = len(long)
    return stats


def status_for(stats):
    """Return OK or CHECK, with the reasons for anything that needs a look."""
    reasons = []
    if stats["measures_mismatched"] > 0:
        reasons.append(f"{stats['measures_mismatched']} measures don't reconcile to the Total row")
    if stats["over4_exceeds_attendances"] > 0:
        reasons.append(f"{stats['over4_exceeds_attendances']} cases where over 4 hours exceeds attendances")
    if stats["dropped_nonblank_cells"] > 0:
        reasons.append(f"{stats['dropped_nonblank_cells']} values in dropped columns "
                       f"({stats['dropped_columns']})")
    if reasons:
        return "CHECK", "; ".join(reasons)
    return "OK", ""


def main():
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for csv_path in sorted(RAW_DIR.glob("ae_*.csv")):
        month = csv_path.stem[len("ae_"):]
        out_path = CLEAN_DIR / f"ae_{month}.parquet"
        if out_path.exists():
            out_path.unlink()
        try:
            stats = clean_month(csv_path, out_path, month)
            stats["status"], stats["notes"] = status_for(stats)
        except Exception as e:
            stats = {"file": csv_path.name, "status": "ERROR", "notes": str(e)}
        stats["month"] = month
        results.append(stats)
        print(f"{month}  {stats['status']:<5}  org_rows={stats.get('org_rows')}  "
              f"blank={stats.get('blank_cells')}  "
              f"mismatched={stats.get('measures_mismatched')}  "
              f"over4_errors={stats.get('over4_exceeds_attendances')}  "
              f"dropped={len(stats.get('dropped_columns', '').split('; ')) if stats.get('dropped_columns') else 0}")
        if stats["notes"]:
            print(f"         {stats['notes']}")
        if stats.get("mismatch_detail"):
            print(f"         {stats['mismatch_detail']}")

    summary = pd.DataFrame(results)
    summary.to_csv(SUMMARY_PATH, index=False)
    print(f"\n{len(results)} files processed. Summary saved to {SUMMARY_PATH}")
    print(summary["status"].value_counts().to_string())


if __name__ == "__main__":
    main()