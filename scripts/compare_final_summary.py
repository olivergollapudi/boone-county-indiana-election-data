#!/usr/bin/env python3
"""
compare_final_summary.py - compare the Clerk's FINAL countywide summary with our precinct data.

The Clerk sometimes posts a final (post-canvass) countywide summary before, or instead of, a
final precinct breakdown. This script reads that summary (a Word .docx, "Election Summary
Report") and compares every contest and candidate total with the sum of our precinct rows
in data/results_long_all.csv for the same election. It changes no existing data: it prints a
report and writes data/<election>_final_summary_check.csv (e.g. data/2026-general_final_summary_check.csv),
one row per candidate plus the countywide ballot counts, with both totals and the difference.

What it reports, per candidate:
  SAME      final total == our precinct sum
  DIFFERS   both have the candidate, totals differ (difference = final - ours)
  ONLY_FINAL / ONLY_OURS   the candidate or contest appears in one source only
plus the countywide ballot counts (public count; election day / mail / early in person) against
the sum of our precinct rows in data/turnout_long.csv.

Exits non-zero if any contest or candidate appears in only one of the two sources, so a
naming mismatch can never be mistaken for "no difference".

The .docx is read as XML with the standard library (zipfile + ElementTree); nothing in the
file is executed.

Run (from the repository root):
    python3 scripts/compare_final_summary.py source_pdfs/2026-general-summary-final.docx 2026-GENERAL
"""
import re, sys, zipfile
from xml.etree import ElementTree as ET

import pandas as pd

from paths import DATA_DIR

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PARTY = {"REP": "R", "DEM": "D"}          # township boards print (REP)/(DEM); everything else (R)/(D)/(L)...


def docx_rows(path):
    """Every paragraph and table row of the document, as a list of cell texts."""
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    text = lambda el: "".join(t.text or "" for t in el.iter(W + "t")).strip()
    for el in root.find(W + "body"):
        if el.tag == W + "p":
            if text(el):
                yield [text(el)]
        elif el.tag == W + "tbl":
            for tr in el.iter(W + "tr"):
                yield [text(tc) for tc in tr.findall(W + "tc")]


def parse_summary(path):
    """-> (contests DataFrame [office, party, candidate, total], header dict)."""
    header, rows, office = {}, [], None
    for cells in docx_rows(path):
        cells = [c for c in cells if c != ""]
        if not cells:
            continue
        joined = " | ".join(cells)
        # header block: "E- # OF Election Day | 11081 | ..." and "PUBLIC COUNT: | 29017 | ..."
        for key, pat in (("e", r"E- # OF Election Day"), ("a", r"A- # OF Paper Absentee"),
                         ("w", r"W- # OF Walk-In Absentee"), ("ballots", r"PUBLIC COUNT:"),
                         ("registered", r"REGISTERED VOTERS:")):
            if re.match(pat, cells[0]) and len(cells) > 1:
                header[key] = int(cells[1].replace(",", ""))
        if any(c.startswith("VOTES=") for c in cells):          # contest header row
            # some header rows put "VOTES= 14,866" and the office in the same cell; keep the office
            office = re.sub(r"^VOTES=\s*[\d,]+\s*", "", cells[-1]).strip()
            continue
        pct = next((i for i, c in enumerate(cells) if re.fullmatch(r"\d+(\.\d+)?%", c)), None)
        if office is None or pct is None or pct == 0 or pct == len(cells) - 1:
            continue                                            # not a candidate row
        total = int(cells[pct - 1].replace(",", ""))
        m = re.match(r"\((\w+)\)\s*(.*)", cells[-1])
        party, name = (PARTY.get(m.group(1), m.group(1)), m.group(2)) if m else ("", cells[-1])
        rows.append({"office": office, "party": party, "candidate": name.strip(), "total": total})
    return pd.DataFrame(rows), header


def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    path, election = sys.argv[1], sys.argv[2]
    final, header = parse_summary(path)

    ours = pd.read_csv(DATA_DIR / "results_long_all.csv", dtype=str, keep_default_na=False)
    ours = ours[ours["source_file_id"] == f"{election}-PRECINCT"].copy()
    ours["total"] = pd.to_numeric(ours["total"])
    ours = ours.groupby(["office", "party", "candidate"], as_index=False)["total"].sum()

    key = lambda df: df["office"].map(norm) + " || " + df["candidate"].map(norm)
    final["k"], ours["k"] = key(final), key(ours)
    m = final.merge(ours, on="k", how="outer", suffixes=("_final", "_ours"), indicator=True)
    m["office"] = m["office_final"].fillna(m["office_ours"])
    m["candidate"] = m["candidate_final"].fillna(m["candidate_ours"])
    m["party"] = m["party_final"].fillna(m["party_ours"])
    # _merge is a pandas Categorical; make it plain text so new labels can be written into it
    m["status"] = m["_merge"].astype(str).map({"left_only": "ONLY_FINAL", "right_only": "ONLY_OURS", "both": "?"})
    both = m["_merge"] == "both"
    m.loc[both, "status"] = (m.loc[both, "total_final"] == m.loc[both, "total_ours"]).map({True: "SAME", False: "DIFFERS"})
    m["difference"] = m["total_final"] - m["total_ours"]
    out = m[["office", "party", "candidate", "total_ours", "total_final", "difference", "status"]].copy()

    # countywide ballot counts: the summary's header vs the sum of our precinct turnout rows
    t = pd.read_csv(DATA_DIR / "turnout_long.csv", dtype=str, keep_default_na=False)
    t = t[(t["source_file_id"] == f"{election}-PRECINCT") & (t["granularity"] == "precinct")]
    num = lambda c: int(pd.to_numeric(t[c], errors="coerce").sum())
    counts = [("registered", "registered voters", num("registered_voters")),
              ("ballots", "ballots cast", num("public_count")),
              ("e", "ballots cast on election day", num("split1")),
              ("a", "ballots cast by mail (paper absentee)", num("split2")),
              ("w", "ballots cast early in person (walk-in absentee)", num("split3"))]
    rows = []
    for k, label, o in counts:
        f = header.get(k)
        rows.append({"office": "(countywide counts)", "party": "", "candidate": label, "total_ours": o,
                     "total_final": f, "difference": None if f is None else f - o,
                     "status": "MISSING_FINAL" if f is None else "SAME" if f == o else "DIFFERS"})
    out = pd.concat([out.sort_values(["office", "candidate"]), pd.DataFrame(rows)], ignore_index=True)
    for c in ("total_ours", "total_final", "difference"):
        out[c] = out[c].astype("Int64")                        # whole numbers; blank where missing

    csv = DATA_DIR / f"{election.lower()}_final_summary_check.csv"
    out.to_csv(csv, index=False)

    cand = out[out["office"] != "(countywide counts)"]
    print(f"Final summary: {len(final)} candidate rows in {final['office'].nunique()} contests")
    print(f"Our precinct data ({election}): {len(ours)} candidate rows in {ours['office'].nunique()} contests\n")
    print(cand["status"].value_counts().to_string(), "\n")
    for status in ("DIFFERS", "ONLY_FINAL", "ONLY_OURS"):
        part = cand[cand["status"] == status]
        if len(part):
            print(f"--- {status} ({len(part)})")
            print(part.to_string(index=False), "\n")
    print("--- countywide counts (final summary vs sum of our precinct rows)")
    print(out[out["office"] == "(countywide counts)"][["candidate", "total_ours", "total_final", "difference"]].to_string(index=False))
    print(f"\nWrote {csv}")
    unmatched = cand["status"].isin(["ONLY_FINAL", "ONLY_OURS"]).sum()
    if unmatched or (out["status"] == "MISSING_FINAL").any():
        sys.exit(f"STOP: {unmatched} candidate rows could not be matched between the two sources "
                 f"(or a countywide count is missing) - fix the matching before using this check")


if __name__ == "__main__":
    main()
