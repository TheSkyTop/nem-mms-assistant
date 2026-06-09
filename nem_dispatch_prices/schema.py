from __future__ import annotations

import sqlite3


PRIMARY_KEY_COLUMNS = ("settlementdate", "intervention", "regionid", "runno", "dispatchinterval")
BID_DAY_OFFER_PK = ("settlementdate", "duid", "bidtype", "direction")
BID_PER_OFFER_PK = ("settlementdate", "duid", "bidtype", "direction", "interval_datetime")

CANONICAL_COLUMNS: dict[str, str] = {
    "settlementdate": "TEXT NOT NULL",
    "runno": "INTEGER NOT NULL",
    "regionid": "TEXT NOT NULL",
    "dispatchinterval": "TEXT NOT NULL",
    "intervention": "INTEGER NOT NULL",
    "rrp": "REAL",
    "eep": "REAL",
    "rop": "REAL",
    "apcflag": "INTEGER",
    "marketsuspendedflag": "INTEGER",
    "lastchanged": "TEXT",
    "raise6secrrp": "REAL",
    "raise6secrop": "REAL",
    "raise6secapcflag": "INTEGER",
    "raise60secrrp": "REAL",
    "raise60secrop": "REAL",
    "raise60secapcflag": "INTEGER",
    "raise5minrrp": "REAL",
    "raise5minrop": "REAL",
    "raise5minapcflag": "INTEGER",
    "raiseregrrp": "REAL",
    "raiseregrop": "REAL",
    "raiseregapcflag": "INTEGER",
    "lower6secrrp": "REAL",
    "lower6secrop": "REAL",
    "lower6secapcflag": "INTEGER",
    "lower60secrrp": "REAL",
    "lower60secrop": "REAL",
    "lower60secapcflag": "INTEGER",
    "lower5minrrp": "REAL",
    "lower5minrop": "REAL",
    "lower5minapcflag": "INTEGER",
    "lowerregrrp": "REAL",
    "lowerregrop": "REAL",
    "lowerregapcflag": "INTEGER",
    "price_status": "TEXT",
    "pre_ap_energy_price": "REAL",
    "pre_ap_raise6_price": "REAL",
    "pre_ap_raise60_price": "REAL",
    "pre_ap_raise5min_price": "REAL",
    "pre_ap_raisereg_price": "REAL",
    "pre_ap_lower6_price": "REAL",
    "pre_ap_lower60_price": "REAL",
    "pre_ap_lower5min_price": "REAL",
    "pre_ap_lowerreg_price": "REAL",
    "cumul_pre_ap_energy_price": "REAL",
    "cumul_pre_ap_raise6_price": "REAL",
    "cumul_pre_ap_raise60_price": "REAL",
    "cumul_pre_ap_raise5min_price": "REAL",
    "cumul_pre_ap_raisereg_price": "REAL",
    "cumul_pre_ap_lower6_price": "REAL",
    "cumul_pre_ap_lower60_price": "REAL",
    "cumul_pre_ap_lower5min_price": "REAL",
    "cumul_pre_ap_lowerreg_price": "REAL",
    "ocd_status": "TEXT",
    "mii_status": "TEXT",
    "raise1secrrp": "REAL",
    "raise1secrop": "REAL",
    "raise1secapcflag": "INTEGER",
    "lower1secrrp": "REAL",
    "lower1secrop": "REAL",
    "lower1secapcflag": "INTEGER",
    "pre_ap_raise1_price": "REAL",
    "pre_ap_lower1_price": "REAL",
    "cumul_pre_ap_raise1_price": "REAL",
    "cumul_pre_ap_lower1_price": "REAL",
}


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    if _dispatch_price_pk(conn) and _dispatch_price_pk(conn) != list(PRIMARY_KEY_COLUMNS):
        _archive_legacy_dispatch_price(conn)
    _create_dispatch_price(conn)
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_dispatch_price_region_time
            ON dispatch_price (regionid, settlementdate);

        CREATE INDEX IF NOT EXISTS idx_dispatch_price_lastchanged
            ON dispatch_price (lastchanged);

        CREATE TABLE IF NOT EXISTS imports (
            source TEXT PRIMARY KEY,
            table_name TEXT,
            sha256 TEXT,
            rows_imported INTEGER NOT NULL,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS bid_day_offer (
            settlementdate TEXT NOT NULL,
            duid TEXT NOT NULL,
            bidtype TEXT NOT NULL,
            direction TEXT NOT NULL,
            bidsettlementdate TEXT,
            offerdate TEXT,
            versionno INTEGER,
            participantid TEXT,
            dailyenergyconstraint REAL,
            rebidexplanation TEXT,
            priceband1 REAL,
            priceband2 REAL,
            priceband3 REAL,
            priceband4 REAL,
            priceband5 REAL,
            priceband6 REAL,
            priceband7 REAL,
            priceband8 REAL,
            priceband9 REAL,
            priceband10 REAL,
            minimumload REAL,
            t1 REAL,
            t2 REAL,
            t3 REAL,
            t4 REAL,
            normalstatus TEXT,
            lastchanged TEXT,
            mr_factor REAL,
            entrytype TEXT,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (settlementdate, duid, bidtype, direction)
        );

        CREATE INDEX IF NOT EXISTS idx_bid_day_offer_duid_time
            ON bid_day_offer (duid, settlementdate);

        CREATE INDEX IF NOT EXISTS idx_bid_day_offer_lastchanged
            ON bid_day_offer (lastchanged);

        CREATE TABLE IF NOT EXISTS bid_per_offer (
            settlementdate TEXT NOT NULL,
            duid TEXT NOT NULL,
            bidtype TEXT NOT NULL,
            direction TEXT NOT NULL,
            interval_datetime TEXT NOT NULL,
            bidsettlementdate TEXT,
            offerdate TEXT,
            periodid INTEGER,
            versionno INTEGER,
            maxavail REAL,
            fixedload REAL,
            rocup REAL,
            rocdown REAL,
            enablementmin REAL,
            enablementmax REAL,
            lowbreakpoint REAL,
            highbreakpoint REAL,
            bandavail1 REAL,
            bandavail2 REAL,
            bandavail3 REAL,
            bandavail4 REAL,
            bandavail5 REAL,
            bandavail6 REAL,
            bandavail7 REAL,
            bandavail8 REAL,
            bandavail9 REAL,
            bandavail10 REAL,
            lastchanged TEXT,
            pasaavailability REAL,
            mr_capacity REAL,
            energylimit REAL,
            recall_period REAL,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (settlementdate, duid, bidtype, direction, interval_datetime)
        );

        CREATE INDEX IF NOT EXISTS idx_bid_per_offer_duid_interval
            ON bid_per_offer (duid, interval_datetime);

        CREATE INDEX IF NOT EXISTS idx_bid_per_offer_lastchanged
            ON bid_per_offer (lastchanged);

        CREATE INDEX IF NOT EXISTS idx_bid_per_offer_interval_duid
            ON bid_per_offer (interval_datetime, duid);

        CREATE TABLE IF NOT EXISTS dispatch_load (
            settlementdate TEXT NOT NULL,
            duid TEXT NOT NULL,
            intervention INTEGER NOT NULL DEFAULT 0,
            dispatchinterval TEXT NOT NULL DEFAULT '',
            totalcleared REAL,
            initialmw REAL,
            availability REAL,
            semidispatchcap INTEGER,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (settlementdate, duid, intervention, dispatchinterval)
        );

        CREATE INDEX IF NOT EXISTS idx_dispatch_load_duid_time
            ON dispatch_load (duid, settlementdate);

        CREATE TABLE IF NOT EXISTS dispatchregionsum (
            settlementdate TEXT NOT NULL,
            regionid TEXT NOT NULL,
            intervention INTEGER NOT NULL DEFAULT 0,
            totaldemand REAL,
            availablegeneration REAL,
            availableload REAL,
            rrp REAL,
            dispatchablegeneration REAL,
            dispatchableload REAL,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (settlementdate, regionid, intervention)
        );

        CREATE INDEX IF NOT EXISTS idx_dispatchregionsum_region_time
            ON dispatchregionsum (regionid, settlementdate);

        CREATE TABLE IF NOT EXISTS dispatch_unit_scada (
            settlementdate TEXT NOT NULL,
            duid TEXT NOT NULL,
            scadavalue REAL,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (settlementdate, duid)
        );

        CREATE INDEX IF NOT EXISTS idx_dispatch_unit_scada_duid_time
            ON dispatch_unit_scada (duid, settlementdate);

        CREATE TABLE IF NOT EXISTS dudetail (
            effectivedate TEXT NOT NULL,
            duid TEXT NOT NULL,
            versionno INTEGER NOT NULL DEFAULT 0,
            connectionpointid TEXT,
            regionid TEXT,
            transmissionlossfactor REAL,
            distributionlossfactor REAL,
            maxcapacity REAL,
            starttype TEXT,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (effectivedate, duid, versionno)
        );

        CREATE INDEX IF NOT EXISTS idx_dudetail_duid_effective
            ON dudetail (duid, effectivedate, versionno);

        CREATE TABLE IF NOT EXISTS unit_watchlist (
            duid TEXT PRIMARY KEY,
            unit_name TEXT,
            unit_group TEXT NOT NULL,
            technology TEXT,
            regionid TEXT,
            notes TEXT
        );

        CREATE TABLE IF NOT EXISTS generator_closure (
            duid TEXT PRIMARY KEY,
            regionid TEXT,
            site_name TEXT,
            site_key TEXT,
            aemo_survey_id INTEGER,
            gen_info_unit_id INTEGER,
            commitment_status TEXT,
            expected_closure_year INTEGER,
            closure_date TEXT,
            survey_latest_update_date TEXT,
            publication_date TEXT,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_generator_closure_region
            ON generator_closure (regionid, expected_closure_year);

        CREATE TABLE IF NOT EXISTS generator_metadata (
            plant_id TEXT PRIMARY KEY,
            plant_key TEXT NOT NULL,
            plant_name TEXT NOT NULL,
            generation_type TEXT,
            fuel_type TEXT,
            operator TEXT,
            status TEXT,
            state TEXT,
            regionid TEXT,
            longitude REAL,
            latitude REAL,
            network TEXT,
            capacity_mw REAL,
            annual_generation_gwh REAL,
            capacity_factor_pct REAL,
            dispatch_type TEXT,
            service_area TEXT,
            retirement_plan TEXT,
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_generator_metadata_region_fuel
            ON generator_metadata (regionid, fuel_type, capacity_mw);

        CREATE INDEX IF NOT EXISTS idx_generator_metadata_plant_key
            ON generator_metadata (plant_key);
        """
    )
    _ensure_imports_table_name(conn)
    ensure_table_columns(conn, "generator_closure", ["site_key"])
    ensure_table_columns(conn, "dispatchregionsum", ["rrp"])
    ensure_table_columns(conn, "generator_metadata", ["longitude", "latitude"])
    _create_views(conn)
    conn.commit()


def _create_dispatch_price(conn: sqlite3.Connection) -> None:
    column_sql = ",\n            ".join(f"{name} {definition}" for name, definition in CANONICAL_COLUMNS.items())
    pk_sql = ", ".join(PRIMARY_KEY_COLUMNS)
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS dispatch_price (
            {column_sql},
            source_file TEXT,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY ({pk_sql})
        )
        """
    )


def _dispatch_price_pk(conn: sqlite3.Connection) -> list[str]:
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dispatch_price'"
    ).fetchone()
    if not table_exists:
        return []
    rows = [row for row in conn.execute("PRAGMA table_info(dispatch_price)") if row["pk"]]
    return [row["name"] for row in sorted(rows, key=lambda row: row["pk"])]


def _archive_legacy_dispatch_price(conn: sqlite3.Connection) -> None:
    suffix = conn.execute("SELECT strftime('%Y%m%d%H%M%S', 'now')").fetchone()[0]
    legacy_name = f"dispatch_price_legacy_{suffix}"
    conn.execute(f'ALTER TABLE dispatch_price RENAME TO "{legacy_name}"')


def _ensure_imports_table_name(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(imports)")}
    if existing and "table_name" not in existing:
        conn.execute("ALTER TABLE imports ADD COLUMN table_name TEXT")


def _create_views(conn: sqlite3.Connection) -> None:
    conn.execute("DROP VIEW IF EXISTS dispatch_price_effective")
    conn.execute(
        """
        CREATE VIEW dispatch_price_effective AS
        SELECT dp.*
        FROM dispatch_price dp
        JOIN (
            SELECT settlementdate, regionid, runno, dispatchinterval, MAX(intervention) AS intervention
            FROM dispatch_price
            GROUP BY settlementdate, regionid, runno, dispatchinterval
        ) selected
          ON selected.settlementdate = dp.settlementdate
         AND selected.regionid = dp.regionid
         AND selected.runno = dp.runno
         AND selected.dispatchinterval = dp.dispatchinterval
         AND selected.intervention = dp.intervention
        """
    )


def ensure_columns(conn: sqlite3.Connection, columns: list[str]) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(dispatch_price)")}
    for column in columns:
        if column not in existing:
            conn.execute(f'ALTER TABLE dispatch_price ADD COLUMN "{column}" TEXT')
    conn.commit()


def ensure_table_columns(conn: sqlite3.Connection, table_name: str, columns: list[str]) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})")}
    for column in columns:
        if column not in existing:
            conn.execute(f'ALTER TABLE {table_name} ADD COLUMN "{column}" TEXT')
    conn.commit()
