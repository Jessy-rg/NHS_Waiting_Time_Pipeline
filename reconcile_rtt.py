import zipfile
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw/rtt")
KEY_COLS = ["Provider Org Code", "Commissioner Org Code", "RTT Part Type"]
TOTAL_COL = "Total All"


def load(zip_path):
    with zipfile.ZipFile(zip_path) as z:
        csv_name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(csv_name) as f:
            return pd.read_csv(f, dtype=str)


def reconcile(df):
    """Compare each group's specialty rows with its Total row. Use the raw data, before Total rows are removed."""
    is_total = df["Treatment Function Name"].str.strip() == "Total"

    specialties = df.loc[~is_total, KEY_COLS + [TOTAL_COL]].copy()
    specialties["val"] = pd.to_numeric(specialties[TOTAL_COL], errors="coerce").fillna(0)
    totals = df.loc[is_total, KEY_COLS + [TOTAL_COL]].copy()
    totals["val"] = pd.to_numeric(totals[TOTAL_COL], errors="coerce")

    sums = specialties.groupby(KEY_COLS, dropna=False)["val"].sum().rename("specialty_sum")
    n_totals = totals.groupby(KEY_COLS, dropna=False)["val"].size().rename("total_rows")
    total_vals = totals.groupby(KEY_COLS, dropna=False)["val"].first().rename("total_value")

    g = pd.concat([sums, n_totals, total_vals], axis=1).reset_index()
    g["total_rows"] = g["total_rows"].fillna(0).astype(int)
    g["matches"] = (g["total_rows"] == 1) & (g["specialty_sum"] == g["total_value"])
    return g


def summarise(g):
    return {
        "groups": len(g),
        "groups_with_one_total": int((g["total_rows"] == 1).sum()),
        "no_total_row": int((g["total_rows"] == 0).sum()),
        "multiple_total_rows": int((g["total_rows"] > 1).sum()),
        "matched": int(g["matches"].sum()),
        "mismatched": int(((g["total_rows"] == 1) & ~g["matches"]).sum()),
    }


if __name__ == "__main__":
    for zip_path in sorted(RAW_DIR.glob("rtt_*.zip")):
        month = zip_path.stem.replace("rtt_", "")
        df = load(zip_path)
        g = reconcile(df)
        s = summarise(g)
        print(f"{month}  " + "  ".join(f"{k}={v}" for k, v in s.items()))
        bad = g[(g["total_rows"] != 1) | ~g["matches"]]
        if len(bad):
            print(bad.head(5).to_string())