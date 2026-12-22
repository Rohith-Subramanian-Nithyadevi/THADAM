"""Mark files as lab practice data, shown only in Lab mode (DECISIONS C61). Only files with SYNTHETIC data are accepted.

    python -m app.labdata 1 2 3 4          these files are lab data
    python -m app.labdata --undo 1         file 1 is ordinary data again

The file numbers are the numbers in the address of the file's page (/intake/<number>).
"""

import argparse

import psycopg

from app.audit import record_event
from app.config import get_settings
from app.db import connect


def mark(conn: psycopg.Connection, ids: list[int], lab: bool, user_id=None) -> int:
    """Returns how many files changed. The caller commits."""
    changed = conn.execute("SELECT app.mark_lab_batches(%s, %s)", (ids, lab)).fetchone()[0]
    if changed:
        record_event(conn, action="batch.lab_marked" if lab else "batch.lab_unmarked", entity_type="batch",
                     entity_id=",".join(map(str, sorted(ids)))[:200], actor_id=user_id, payload={"batches": sorted(ids)})
    return changed


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ids", nargs="+", type=int)
    p.add_argument("--undo", action="store_true")
    a = p.parse_args()
    with connect(get_settings(), "thadam-labdata") as conn:
        n = mark(conn, a.ids, not a.undo)
        conn.commit()
        hidden = conn.execute("SELECT (SELECT count(DISTINCT complaint_id) FROM app.lab_revision), "
                              "(SELECT count(*) FROM app.lab_indicator)").fetchone()
    print(f"{n} file(s) changed. Lab-only now: {hidden[0]} complaints, {hidden[1]} identifiers.")


if __name__ == "__main__":
    main()
