"""
provisional.py - the ONE list of elections whose results are provisional.

An election is provisional while its PRECINCT report in source_pdfs/ is not confirmed to be the
county's final canvass. A final countywide summary alone does not finalize it: precinct rows can
only come from a precinct report, so it is recorded as a check instead
(scripts/compare_final_summary.py -> data/<election>_final_summary_check.csv). Every output that carries a `provisional` flag (the workbook,
data/normalized/, site/data/) reads this list, so they can never disagree.

To finalize an election: replace its PDF in source_pdfs/ with the Clerk's certified report,
remove it from this list, rerun the pipeline, and note it in the release notes.
"""

PROVISIONAL = {
    "2026-PRIMARY": "report printed 5/12/2026, before the certification deadline; "
                    "not confirmed as the certified canvass",
    "2026-GENERAL": "precinct breakdown is the election-night report (printed 11/3/2026 11:40 PM); "
                    "the Clerk's final countywide summary (printed 11/13/2026, with provisional "
                    "ballots) differs from it by only a few votes per candidate "
                    "(data/2026-general_final_summary_check.csv); no final precinct breakdown "
                    "has been posted",
}


def is_provisional(election):
    """election like '2026-GENERAL' (a source_file_id's -PRECINCT suffix is ignored)."""
    return election.replace("-PRECINCT", "") in PROVISIONAL
