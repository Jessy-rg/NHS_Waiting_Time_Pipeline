import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

DRY_RUN = False   # True = only print what would download. Change to False to really download.

BASE = "https://www.england.nhs.uk/statistics/statistical-work-areas/"

RTT_PAGES = [
    BASE + "rtt-waiting-times/rtt-data-2026-27/",
    BASE + "rtt-waiting-times/rtt-data-2025-26/",
    BASE + "rtt-waiting-times/rtt-data-2024-25/",
    BASE + "rtt-waiting-times/rtt-data-2023-24/",
]

AE_PAGES = [
    BASE + "ae-waiting-times-and-activity/ae-attendances-and-emergency-admissions-2026-27/",
    BASE + "ae-waiting-times-and-activity/ae-attendances-and-emergency-admissions-2025-26/",
    BASE + "ae-waiting-times-and-activity/ae-attendances-and-emergency-admissions-2024-25/",
    BASE + "ae-waiting-times-and-activity/ae-attendances-and-emergency-admissions-2023-24/",
]

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def year_month(text):
    """Turn text like 'Sep26' or 'September 2026' into '2026-09'."""
    m = re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*(\d{4}|\d{2})",
                  text, re.IGNORECASE)
    if not m:
        return None
    year = int(m.group(2))
    if year < 100:
        year += 2000
    return f"{year}-{MONTHS[m.group(1).lower()]:02d}"


def is_wanted(text, kind):
    """Check the link text to see if it's the file we want."""
    if kind == "rtt":
        return text.startswith("Full CSV data file")
    # The text includes the file size, e.g. "(CSV, 27KB)", so check for "(CSV" anywhere
    return text.startswith("Monthly A&E") and "(CSV" in text


def find_files(page_url, kind):
    """Return a list of (year-month, full file URL, link text) for one page."""
    page = requests.get(page_url, timeout=60)
    page.raise_for_status()
    soup = BeautifulSoup(page.text, "html.parser")

    found = []
    for link in soup.find_all("a", href=True):
        text = " ".join(link.get_text().split())
        if not is_wanted(text, kind):
            continue
        key = year_month(text)
        if key:
            found.append((key, urljoin(page_url, link["href"]), text))
    return found


def download_all(pages, kind, folder, ext):
    folder.mkdir(parents=True, exist_ok=True)
    seen = {}   # month -> (link text, URL) of the first match we kept

    for page_url in pages:
        print(f"\nChecking {page_url}")
        files = find_files(page_url, kind)
        print(f"  found {len(files)} files")

        for key, file_url, text in files:
            if key in seen:
                print(f"  DUPLICATE {key}")
                print(f"    kept:    {seen[key][0]}  {seen[key][1]}")
                print(f"    skipped: {text}  {file_url}")
                continue
            seen[key] = (text, file_url)

            dest = folder / f"{kind}_{key}{ext}"
            if dest.exists():
                print(f"  already have {dest.name}")
                continue
            if DRY_RUN:
                print(f"  would download {key} -> {dest}")
                continue

            response = requests.get(file_url, timeout=60)
            response.raise_for_status()
            dest.write_bytes(response.content)
            print(f"  saved {dest.name}")
            time.sleep(1)   # pause so we don't overload the NHS site


if __name__ == "__main__":
    download_all(RTT_PAGES, "rtt", Path("data/raw/rtt"), ".zip")
    download_all(AE_PAGES, "ae", Path("data/raw/ae"), ".csv")
    print("\nDone.")