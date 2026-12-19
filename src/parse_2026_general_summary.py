#!/usr/bin/env python3
"""Parse KY 2026 general Electionware "Summary Results Report" precinct PDFs.

Handles the layouts used by the counties that do not use the Adair-style
report (see parse_2026_general_precincts.py). Replaces the per-county
parse_<county>.py scripts, which hardcoded county="Clay" and failed to detect
the precinct (the precinct id is on the 5th line of each page, not the first).

Layouts (detected from the number of vote columns on candidate rows):
  5 cols: TOTAL, Mail In, EV Excused, EV Unexcused, Election Day
  6 cols: TOTAL, Election Day, Mail/Absentee, Walk-in Excuse / Early Excused,
          Walk-in Early / Early No Excuse, Provisional
  2 cols: TOTAL, Election Day

Usage: uv run python3 src/parse_2026_general_summary.py Knox Clay ...
"""
import csv
import re
import subprocess
import sys
from pathlib import Path

SRC = Path("/Users/dwillis/code/openelections-sources-ky/2026/general")
OUT = Path("/Users/dwillis/code/openelections-data-ky/2026/counties")
FIELDS = ["county", "precinct", "office", "district", "party", "candidate", "votes",
          "early_voting", "election_day", "absentee_mail", "absentee"]
PARTY = {"REP": "REP", "DEM": "DEM", "KYP": "KY", "KEN": "KY", "KY": "KY",
         "IND": "IND", "LBT": "LBT", "LIB": "LBT"}
PARTY_NAMES = {"republican party": "REP", "democratic party": "DEM",
               "kentucky party": "KY", "libertarian party": "LBT"}
SKIP = {"contest totals", "total votes cast", "write-in totals", "total votes"}


def norm_office(title):
    """Return (office, district)."""
    t = " ".join(title.split())
    u = t.upper()
    num = re.search(r"(\d+)", t)
    district = num.group(1) if num else ""
    if u.startswith(("UNITED STATES SENATOR", "U.S. SENATOR")):
        return "U.S. Senate", ""
    if u.startswith(("UNITED STATES REP", "U.S. REP")):
        return "U.S. House", district
    if u.startswith("STATE REPRESENTATIVE"):
        return "State Representative", district
    if u.startswith("STATE SENATOR"):
        return "State Senate", district
    # drop a trailing duplicated district label ("... - DISTRICT 1 District A")
    m = re.search(r"\s+District \S+$", t)
    if m and re.search(r"district", t[:m.start()], re.I):
        t = t[:m.start()]
    t = re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), t.title())
    return t, ""


def split_nums(toks):
    nums = []
    idx = len(toks)
    while idx > 0 and re.fullmatch(r"[\d,]+", toks[idx - 1]):
        nums.append(toks[idx - 1].replace(",", ""))
        idx -= 1
    return idx, nums[::-1]


def breakdown(nums):
    """Return (votes, early_voting, election_day, absentee_mail, absentee)."""
    if len(nums) == 5:
        total, mail, evx, evu, eday = nums
        return total, str(int(evx) + int(evu)), eday, mail, ""
    if len(nums) == 6:
        total, eday, mail, excused, early, _prov = nums
        return total, early, eday, mail, excused
    if len(nums) == 2:
        return nums[0], "", nums[1], "", ""
    return None


def parse(county):
    pdf = SRC / f"{county}.pdf"
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"],
                         capture_output=True, text=True, check=True).stdout
    rows = []
    precinct = None
    for page in txt.split("\f"):
        lines = [l.rstrip() for l in page.splitlines()]
        # precinct id: first nonblank line after the "<County> County" header line
        for k, l in enumerate(lines[:12]):
            if re.search(r"\bCounty(, Kentucky)?\s*$", l):
                for l2 in lines[k + 1:k + 4]:
                    if l2.strip():
                        precinct = l2.split()[0]
                        break
                break
        else:
            if not page.strip():
                continue
        if not precinct:
            continue
        ballots = None
        office = district = None
        for i, line in enumerate(lines):
            s = line.strip()
            m = re.match(r"Ballots Cast - Total\s+([\d,]+)", s)
            if m:
                ballots = m.group(1).replace(",", "")
                continue
            if s.startswith("Vote For"):
                j = i - 1
                while j >= 0 and not lines[j].strip():
                    j -= 1
                office, district = norm_office(lines[j].strip())
                continue
            if not office:
                continue
            idx, nums = split_nums(s.split())
            b = breakdown(nums)
            if not b or idx == 0:
                continue
            name = " ".join(s.split()[:idx])
            low = name.lower()
            if low in SKIP or low.startswith(("not assigned", "write-in:")):
                continue
            party = ""
            first = name.split()[0].upper()
            if first in PARTY and len(name.split()) > 1:
                party = PARTY[first]
                name = " ".join(name.split()[1:])
            elif low in PARTY_NAMES:
                party = PARTY_NAMES[low]
            rows.append(dict(zip(FIELDS, [county, precinct, office, district, party,
                                          name, *b])))
        if ballots:
            rows.append(dict(zip(FIELDS, [county, precinct, "Ballots Cast", "", "",
                                          "", ballots, "", "", "", ""])))
    return rows


def main():
    for county in sys.argv[1:]:
        rows = parse(county)
        out = OUT / f"20261103__ky__general__{county.lower()}__precinct.csv"
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\r\n")
            w.writeheader()
            w.writerows(rows)
        print(county, len(rows), "rows,", len({r["precinct"] for r in rows}), "precincts")


if __name__ == "__main__":
    main()
