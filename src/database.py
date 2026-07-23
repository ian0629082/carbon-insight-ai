from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


@contextmanager
def _connect(database_path: Path):
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize_database(database_path: Path) -> None:
    """Create the local persistence layer used by the second-version MVP."""
    with _connect(database_path) as connection:
        connection.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS companies (
                company_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sites (
                site_id INTEGER PRIMARY KEY,
                company_id INTEGER NOT NULL REFERENCES companies(company_id),
                name TEXT NOT NULL,
                UNIQUE(company_id, name)
            );
            CREATE TABLE IF NOT EXISTS departments (
                department_id INTEGER PRIMARY KEY,
                company_id INTEGER NOT NULL REFERENCES companies(company_id),
                name TEXT NOT NULL,
                UNIQUE(company_id, name)
            );
            CREATE TABLE IF NOT EXISTS activity_records (
                activity_record_id INTEGER PRIMARY KEY,
                record_id TEXT NOT NULL,
                activity_date TEXT NOT NULL,
                company_id INTEGER NOT NULL REFERENCES companies(company_id),
                site_id INTEGER NOT NULL REFERENCES sites(site_id),
                department_id INTEGER NOT NULL REFERENCES departments(department_id),
                activity_type TEXT NOT NULL,
                quantity REAL NOT NULL,
                unit TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                UNIQUE(company_id, record_id)
            );
            CREATE TABLE IF NOT EXISTS emission_factors (
                factor_id TEXT PRIMARY KEY,
                activity_type TEXT NOT NULL,
                unit TEXT NOT NULL,
                factor_value REAL NOT NULL,
                factor_unit TEXT NOT NULL,
                valid_year INTEGER NOT NULL,
                source TEXT NOT NULL,
                version TEXT NOT NULL,
                UNIQUE(activity_type, unit, valid_year)
            );
            CREATE TABLE IF NOT EXISTS reduction_targets (
                target_id INTEGER PRIMARY KEY,
                company_id INTEGER NOT NULL REFERENCES companies(company_id),
                target_year INTEGER NOT NULL,
                baseline_year INTEGER NOT NULL,
                reduction_percent REAL NOT NULL CHECK(reduction_percent > 0 AND reduction_percent <= 100),
                UNIQUE(company_id, target_year)
            );
            CREATE TABLE IF NOT EXISTS import_logs (
                import_id INTEGER PRIMARY KEY,
                company_id INTEGER REFERENCES companies(company_id),
                filename TEXT NOT NULL,
                source_rows INTEGER NOT NULL,
                imported_rows INTEGER NOT NULL,
                rejected_rows INTEGER NOT NULL,
                imported_at TEXT NOT NULL
            );
        """)


def sync_emission_factors(database_path: Path, factors: pd.DataFrame) -> None:
    required = ["factor_id", "activity_type", "unit", "factor_value", "factor_unit", "valid_year", "source", "version"]
    data = factors[required].copy()
    data["valid_year"] = data["valid_year"].astype(int)
    with _connect(database_path) as connection:
        connection.execute("DELETE FROM emission_factors")
        connection.executemany(
            """INSERT INTO emission_factors
               (factor_id, activity_type, unit, factor_value, factor_unit, valid_year, source, version)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            data.itertuples(index=False, name=None),
        )


def load_emission_factors(database_path: Path) -> pd.DataFrame:
    with _connect(database_path) as connection:
        return pd.read_sql_query("SELECT * FROM emission_factors ORDER BY valid_year, activity_type", connection)


def upsert_emission_factor(database_path: Path, factor: dict[str, object]) -> None:
    with _connect(database_path) as connection:
        connection.execute(
            """INSERT INTO emission_factors
            (factor_id, activity_type, unit, factor_value, factor_unit, valid_year, source, version)
            VALUES (:factor_id, :activity_type, :unit, :factor_value, :factor_unit, :valid_year, :source, :version)
            ON CONFLICT(activity_type, unit, valid_year) DO UPDATE SET
              factor_id=excluded.factor_id, factor_value=excluded.factor_value,
              factor_unit=excluded.factor_unit, source=excluded.source, version=excluded.version""",
            factor,
        )


def save_records(database_path: Path, records: pd.DataFrame, filename: str) -> dict[str, int]:
    """Store validated records and their company/site/department dimensions.

    Duplicate record IDs inside the same company are not overwritten and count as rejected.
    """
    imported = rejected = 0
    now = datetime.now(timezone.utc).isoformat()
    companies: set[int] = set()
    with _connect(database_path) as connection:
        for row in records.itertuples(index=False):
            company_name, site_name, department_name = str(row.company), str(row.site), str(row.department)
            connection.execute("INSERT OR IGNORE INTO companies(name, created_at) VALUES (?, ?)", (company_name, now))
            company_id = connection.execute("SELECT company_id FROM companies WHERE name = ?", (company_name,)).fetchone()[0]
            companies.add(company_id)
            connection.execute("INSERT OR IGNORE INTO sites(company_id, name) VALUES (?, ?)", (company_id, site_name))
            connection.execute("INSERT OR IGNORE INTO departments(company_id, name) VALUES (?, ?)", (company_id, department_name))
            site_id = connection.execute("SELECT site_id FROM sites WHERE company_id = ? AND name = ?", (company_id, site_name)).fetchone()[0]
            department_id = connection.execute("SELECT department_id FROM departments WHERE company_id = ? AND name = ?", (company_id, department_name)).fetchone()[0]
            try:
                connection.execute(
                    """INSERT INTO activity_records
                    (record_id, activity_date, company_id, site_id, department_id, activity_type, quantity, unit, imported_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (str(row.record_id), pd.Timestamp(row.date).date().isoformat(), company_id, site_id, department_id,
                     str(row.activity_type), float(row.quantity), str(row.unit), now),
                )
                imported += 1
            except sqlite3.IntegrityError:
                rejected += 1
        for company_id in companies:
            connection.execute(
                """INSERT INTO import_logs(company_id, filename, source_rows, imported_rows, rejected_rows, imported_at)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (company_id, filename, len(records), imported, rejected, now),
            )
    return {"imported": imported, "rejected": rejected}


def list_companies(database_path: Path) -> pd.DataFrame:
    with _connect(database_path) as connection:
        return pd.read_sql_query("SELECT company_id, name FROM companies ORDER BY name", connection)


def load_records(database_path: Path, company_id: int | None = None) -> pd.DataFrame:
    query = """
        SELECT ar.record_id, ar.activity_date AS date, c.name AS company, s.name AS site,
               d.name AS department, ar.activity_type, ar.quantity, ar.unit
        FROM activity_records ar
        JOIN companies c ON c.company_id = ar.company_id
        JOIN sites s ON s.site_id = ar.site_id
        JOIN departments d ON d.department_id = ar.department_id
    """
    parameters: tuple = ()
    if company_id is not None:
        query += " WHERE c.company_id = ?"
        parameters = (company_id,)
    query += " ORDER BY date, record_id"
    with _connect(database_path) as connection:
        records = pd.read_sql_query(query, connection, params=parameters)
    if not records.empty:
        records["date"] = pd.to_datetime(records["date"])
    return records


def upsert_target(database_path: Path, company_id: int, target_year: int, baseline_year: int, reduction_percent: float) -> None:
    with _connect(database_path) as connection:
        connection.execute(
            """INSERT INTO reduction_targets(company_id, target_year, baseline_year, reduction_percent)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(company_id, target_year) DO UPDATE SET
               baseline_year = excluded.baseline_year, reduction_percent = excluded.reduction_percent""",
            (company_id, target_year, baseline_year, reduction_percent),
        )


def load_targets(database_path: Path, company_id: int) -> pd.DataFrame:
    with _connect(database_path) as connection:
        return pd.read_sql_query(
            "SELECT target_year, baseline_year, reduction_percent FROM reduction_targets WHERE company_id = ? ORDER BY target_year",
            connection, params=(company_id,),
        )
