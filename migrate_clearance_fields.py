import sqlite3
from datetime import datetime, timezone
from config import Config

MIGRATION_ID = "001_add_clearance_section_fields"

NEW_COLUMNS = [
    ("clearance_doc_id", "TEXT"),
    ("clearance_type", "TEXT"),
    ("address_country", "TEXT"),
    ("address_region", "TEXT"),
    ("address_sub_city", "TEXT"),
    ("address_woreda", "TEXT"),
    ("applicant_clearance_photo", "TEXT"),
]


def run_migration():
    conn = sqlite3.connect(Config.DB_FILE)
    try:
        cursor = conn.cursor()

        # Verify the target table exists
        table_exists = cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='applications'"
        ).fetchone()
        if not table_exists:
            raise RuntimeError(
                "Table 'applications' does not exist. Run init_db() before migrating."
            )

        # Create a migration history table if it doesn't exist
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                id TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
        """)

        # Inspect existing columns on applications
        existing_columns = {
            row[1] for row in cursor.execute("PRAGMA table_info(applications)").fetchall()
        }

        added = []
        skipped = []

        for col_name, col_type in NEW_COLUMNS:
            if col_name in existing_columns:
                skipped.append(col_name)
                continue

            cursor.execute(
                f"ALTER TABLE applications ADD COLUMN {col_name} {col_type}"
            )
            added.append(col_name)

        # Record migration
        cursor.execute(
            "INSERT OR IGNORE INTO schema_migrations (id, applied_at) VALUES (?, ?)",
            (MIGRATION_ID, datetime.now(timezone.utc).isoformat()),
        )

        conn.commit()

        print(f"Migration '{MIGRATION_ID}' completed.")
        if added:
            print(f"  Added columns:   {', '.join(added)}")
        if skipped:
            print(f"  Already existed: {', '.join(skipped)}")

    except Exception as exc:
        conn.rollback()
        print(f"Migration failed and was rolled back: {exc}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    run_migration()