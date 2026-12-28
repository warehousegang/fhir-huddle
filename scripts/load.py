"""Load a FHIR bundle into SQLite (huddle.db, or $HUDDLE_DB).

Usage: python scripts/load.py data/fhir/demo_bundle.json
"""

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, ingest  # noqa: E402

TABLES = ["raw_fhir_resources", "patients", "appointments", "conditions", "observations", "encounters"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    conn = db.connect()
    stats = ingest.load_bundle(conn, bundle)
    print("loaded", stats, "into", db.db_path())
    for table in TABLES:
        print(table, conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0])
    conn.close()


if __name__ == "__main__":
    main()
