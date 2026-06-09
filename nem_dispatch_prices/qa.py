from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from .catalog import catalog_rows, find_catalog_entry, glossary_rows
from .custom_tables import query_monthly_bid_stats
from .time_filters import parse_datetime


REGIONS = ("NSW1", "QLD1", "SA1", "TAS1", "VIC1")
GROUPS = ("battery", "traditional")


@dataclass(frozen=True)
class Answer:
    question: str
    intent: str
    columns: tuple[str, ...]
    rows: list[tuple[object, ...]]
    sql: str | None = None
    params: tuple[object, ...] = ()

    def format(self, max_rows: int = 50) -> str:
        if not self.rows:
            return "No rows matched that question."
        lines = ["\t".join(self.columns)]
        lines.extend("\t".join("" if value is None else str(value) for value in row) for row in self.rows[:max_rows])
        if len(self.rows) > max_rows:
            lines.append(f"... {len(self.rows) - max_rows} more rows")
        return "\n".join(lines)


def answer_question(conn: sqlite3.Connection, question: str, limit: int = 50) -> Answer:
    parsed = ParsedQuestion.from_text(question, limit)
    if parsed.intent == "catalog":
        return _catalog(parsed)
    if parsed.intent == "glossary":
        return _glossary(parsed)
    if parsed.intent == "monthly_bid_stats":
        return _monthly_bid_stats(conn, parsed)
    if parsed.intent == "closure":
        return _closure(conn, parsed)
    if parsed.intent == "unit_quantity":
        return _unit_quantity(conn, parsed)
    if parsed.intent == "regional_quantity":
        return _regional_quantity(conn, parsed)
    if parsed.intent == "loss_factors":
        return _loss_factors(conn, parsed)
    if parsed.intent == "generator_bid_detail":
        return _generator_bid_detail(conn, parsed)
    if parsed.intent == "generator_snapshot":
        return _generator_snapshot(conn, parsed)
    if parsed.intent == "generator_info":
        return _generator_info(conn, parsed)
    if parsed.intent == "daily_bid_monitor":
        return _daily_bid_monitor(conn, parsed)
    if parsed.intent == "regional_price_summary":
        return _regional_price_summary(conn, parsed)
    if parsed.intent == "latest_prices":
        return _latest_prices(conn, parsed)
    raise ValueError(
        "I can answer questions about latest regional prices, average/min/max prices, "
        "and monthly bid stats. Try: 'average price in NSW1 from 2024/01/01 to 2024/01/31'."
    )


@dataclass(frozen=True)
class ParsedQuestion:
    text: str
    intent: str
    region: str | None
    groups: tuple[str, ...]
    bidtype: str
    start_time: datetime | None
    end_time: datetime | None
    limit: int

    @classmethod
    def from_text(cls, question: str, limit: int) -> ParsedQuestion:
        text = question.strip()
        lowered = text.lower()
        groups = tuple(group for group in GROUPS if group in lowered)
        region = _find_region(text)
        start_time, end_time = _find_time_range(text)
        bidtype = _find_bidtype(text)
        parsed_limit = _find_limit(text) or limit
        duid = _find_duid(text)

        if any(phrase in lowered for phrase in ("what tables", "available tables", "data catalog", "table catalog")):
            return cls(text, "catalog", region, groups, bidtype, start_time, end_time, parsed_limit)
        if lowered.startswith(("what is ", "what does ", "explain ", "define ")):
            return cls(text, "glossary", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(word in lowered for word in ("closure", "close", "retire", "retirement")):
            return cls(text, "closure", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(word in lowered for word in ("tlf", "dlf", "loss factor", "lossfactor")):
            return cls(text, "loss_factors", region, groups, bidtype, start_time, end_time, parsed_limit)
        if duid and any(phrase in lowered for phrase in ("price band", "price bands", "bid band", "bid bands", "bidding quantity")):
            return cls(text, "generator_bid_detail", region, groups, bidtype, start_time, end_time, parsed_limit)
        if "daily" in lowered and any(word in lowered for word in ("bid", "bids", "offer", "offers", "monitor")):
            return cls(text, "daily_bid_monitor", region, groups, bidtype, start_time, end_time, parsed_limit)
        if duid and any(word in lowered for word in ("snapshot", "recent", "latest", "price", "rrp", "dispatch", "quantity", "output", "bid", "bids", "offer", "offers")):
            return cls(text, "generator_snapshot", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(phrase in lowered for phrase in ("generator information", "generator info", "all generators", "all units", "unit information")):
            return cls(text, "generator_info", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(word in lowered for word in ("total demand", "regional demand", "total quantity")):
            return cls(text, "regional_quantity", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(word in lowered for word in ("quantity", "totalcleared", "dispatch target", "scada", "actual output", "metered output")):
            return cls(text, "unit_quantity", region, groups, bidtype, start_time, end_time, parsed_limit)
        if "bid" in lowered or "offer" in lowered or "availability" in lowered or "band" in lowered:
            return cls(text, "monthly_bid_stats", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(word in lowered for word in ("average", "avg", "mean", "maximum", "max", "minimum", "min")):
            return cls(text, "regional_price_summary", region, groups, bidtype, start_time, end_time, parsed_limit)
        if any(word in lowered for word in ("latest", "recent", "last", "price", "rrp")):
            return cls(text, "latest_prices", region, groups, bidtype, start_time, end_time, parsed_limit)
        return cls(text, "unknown", region, groups, bidtype, start_time, end_time, parsed_limit)


def _catalog(parsed: ParsedQuestion) -> Answer:
    entry = find_catalog_entry(parsed.text)
    if entry:
        rows = [(
            entry.name,
            entry.kind,
            entry.plain_name,
            entry.description,
            ", ".join(entry.key_columns),
            " | ".join(entry.example_questions),
        )]
    else:
        rows = [(*row, "") for row in catalog_rows(parsed.limit)]
    return Answer(
        parsed.text,
        "catalog",
        ("table", "kind", "plain_name", "description", "key_columns", "example_questions"),
        rows,
    )


def _glossary(parsed: ParsedQuestion) -> Answer:
    entry = find_catalog_entry(parsed.text)
    if entry:
        rows = [(entry.name, entry.description)]
    else:
        term = _find_glossary_term(parsed.text)
        rows = glossary_rows(term)
    return Answer(parsed.text, "glossary", ("term", "meaning"), rows)


def _latest_prices(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    if parsed.region:
        where.append("regionid = ?")
        params.append(parsed.region)
    if parsed.start_time:
        where.append("settlementdate > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("settlementdate <= ?")
        params.append(_format_time(parsed.end_time))
    params.append(parsed.limit)
    sql = """
        SELECT settlementdate, regionid, rrp, price_status, intervention
        FROM dispatch_price_effective
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY settlementdate DESC, regionid LIMIT ?"
    rows = _fetch(conn, sql, params)
    return Answer(parsed.text, parsed.intent, ("settlementdate", "regionid", "rrp", "price_status", "intervention"), rows, sql, tuple(params))


def _regional_price_summary(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    if parsed.region:
        where.append("regionid = ?")
        params.append(parsed.region)
    if parsed.start_time:
        where.append("settlementdate > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("settlementdate <= ?")
        params.append(_format_time(parsed.end_time))
    sql = """
        SELECT
            regionid,
            COUNT(*) AS intervals,
            ROUND(AVG(rrp), 3) AS avg_rrp,
            ROUND(MIN(rrp), 3) AS min_rrp,
            ROUND(MAX(rrp), 3) AS max_rrp,
            MIN(settlementdate) AS first_interval,
            MAX(settlementdate) AS last_interval
        FROM dispatch_price_effective
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " GROUP BY regionid ORDER BY regionid LIMIT ?"
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    columns = ("regionid", "intervals", "avg_rrp", "min_rrp", "max_rrp", "first_interval", "last_interval")
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _monthly_bid_stats(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    rows = [tuple(row) for row in query_monthly_bid_stats(
        conn,
        parsed.start_time,
        parsed.end_time,
        list(parsed.groups),
        parsed.bidtype,
        parsed.limit,
    )]
    columns = (
        "month",
        "unit_group",
        "technology",
        "site_name",
        "expected_closure_year",
        "duid",
        "direction",
        "intervals",
        "avg_maxavail_mw",
        "avg_band_avail_mw",
        "avg_non_positive_avail_mw",
        "avg_weighted_bid_price",
        "bid_volume_mwh",
    )
    return Answer(parsed.text, parsed.intent, columns, rows)


def _closure(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    if parsed.region:
        where.append("g.regionid = ?")
        params.append(parsed.region)
    duid = _find_duid(parsed.text)
    if duid:
        where.append("g.duid = ?")
        params.append(duid)
    sql = """
        SELECT
            g.regionid,
            g.site_name,
            g.duid,
            COALESCE(w.unit_group, '') AS unit_group,
            COALESCE(w.technology, '') AS technology,
            g.commitment_status,
            g.expected_closure_year,
            g.closure_date,
            g.publication_date
        FROM generator_closure g
        LEFT JOIN unit_watchlist w
          ON w.duid = g.duid
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY g.expected_closure_year, g.regionid, g.duid LIMIT ?"
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    columns = (
        "regionid",
        "site_name",
        "duid",
        "unit_group",
        "technology",
        "commitment_status",
        "expected_closure_year",
        "closure_date",
        "publication_date",
    )
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _unit_quantity(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    duid = _find_duid(parsed.text)
    if duid:
        where.append("l.duid = ?")
        params.append(duid)
    if parsed.start_time:
        where.append("l.settlementdate > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("l.settlementdate <= ?")
        params.append(_format_time(parsed.end_time))
    sql = """
        SELECT
            l.settlementdate,
            l.duid,
            l.totalcleared,
            l.initialmw,
            l.availability,
            s.scadavalue,
            p.regionid,
            p.rrp
        FROM dispatch_load l
        LEFT JOIN dispatch_unit_scada s
          ON s.settlementdate = l.settlementdate AND s.duid = l.duid
        LEFT JOIN generator_closure g
          ON g.duid = l.duid
        LEFT JOIN dispatch_price_effective p
          ON p.settlementdate = l.settlementdate AND p.regionid = g.regionid
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY l.settlementdate DESC, l.duid LIMIT ?"
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    return Answer(parsed.text, parsed.intent, ("settlementdate", "duid", "totalcleared", "initialmw", "availability", "scadavalue", "regionid", "rrp"), rows, sql, tuple(params))


def _regional_quantity(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    if parsed.region:
        where.append("r.regionid = ?")
        params.append(parsed.region)
    if parsed.start_time:
        where.append("r.settlementdate > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("r.settlementdate <= ?")
        params.append(_format_time(parsed.end_time))
    sql = """
        SELECT r.settlementdate, r.regionid, r.totaldemand, r.availablegeneration, r.availableload, COALESCE(p.rrp, r.rrp) AS rrp
        FROM dispatchregionsum r
        LEFT JOIN dispatch_price_effective p
          ON p.settlementdate = r.settlementdate AND p.regionid = r.regionid
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.settlementdate DESC, r.regionid LIMIT ?"
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    return Answer(parsed.text, parsed.intent, ("settlementdate", "regionid", "totaldemand", "availablegeneration", "availableload", "rrp"), rows, sql, tuple(params))


def _loss_factors(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    duid = _find_duid(parsed.text)
    if duid:
        where.append("duid = ?")
        params.append(duid)
    sql = """
        SELECT duid, regionid, connectionpointid, effectivedate, versionno,
               transmissionlossfactor, distributionlossfactor, maxcapacity
        FROM dudetail
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY effectivedate DESC, versionno DESC, duid LIMIT ?"
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    columns = ("duid", "regionid", "connectionpointid", "effectivedate", "versionno", "transmissionlossfactor", "distributionlossfactor", "maxcapacity")
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _generator_info(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = []
    params: list[object] = []
    if parsed.region:
        where.append("COALESCE(g.regionid, d.regionid, w.regionid) = ?")
        params.append(parsed.region)
    duid = _find_duid(parsed.text)
    if duid:
        where.append("COALESCE(g.duid, d.duid, w.duid) = ?")
        params.append(duid)
    name_expr = "LOWER(COALESCE(g.site_name, w.unit_name, u.duid, ''))"
    inferred_fuel = f"""
            CASE
              WHEN {name_expr} LIKE '%pumped storage%' OR {name_expr} LIKE '%hydro%' OR {name_expr} IN ('pindari', 'glenbawn', 'burrendong', 'copeton', 'shoalhaven', 'jindabyne', 'jounama', 'upper tumut') OR u.duid LIKE '%HYD%' THEN 'Water'
              WHEN {name_expr} LIKE '%bess%' OR {name_expr} LIKE '%battery%' OR {name_expr} LIKE '%energy storage%' OR {name_expr} LIKE '%storage%' THEN 'Lithium-ion Battery'
              WHEN {name_expr} LIKE '%wind%' OR u.duid LIKE '%WF%' THEN 'Wind'
              WHEN {name_expr} LIKE '%solar%' OR {name_expr} LIKE '%sun farm%' OR u.duid LIKE '%SF%' THEN 'Solar PV'
              WHEN {name_expr} LIKE '%renewable hybrid%' OR {name_expr} LIKE '%hybrid%' THEN 'Hybrid'
              WHEN {name_expr} LIKE '%gas%' OR {name_expr} LIKE '%power station%' OR u.duid LIKE '%GT%' THEN 'Natural Gas'
              WHEN {name_expr} LIKE '%biomass%' OR {name_expr} LIKE '%bioreactor%' OR {name_expr} LIKE '%wastewater%' THEN 'Bioenergy'
              ELSE ''
            END
    """
    inferred_technology = f"""
            CASE
              WHEN {name_expr} LIKE '%pumped storage%' OR {name_expr} LIKE '%hydro%' OR {name_expr} IN ('pindari', 'glenbawn', 'burrendong', 'copeton', 'shoalhaven', 'jindabyne', 'jounama', 'upper tumut') OR u.duid LIKE '%HYD%' THEN 'Hydroelectric'
              WHEN {name_expr} LIKE '%bess%' OR {name_expr} LIKE '%battery%' OR {name_expr} LIKE '%energy storage%' OR {name_expr} LIKE '%storage%' THEN 'Battery Energy Storage System'
              WHEN {name_expr} LIKE '%wind%' OR u.duid LIKE '%WF%' THEN 'Wind Farm'
              WHEN {name_expr} LIKE '%solar%' OR {name_expr} LIKE '%sun farm%' OR u.duid LIKE '%SF%' THEN 'Solar'
              WHEN {name_expr} LIKE '%renewable hybrid%' OR {name_expr} LIKE '%hybrid%' THEN 'Hybrid Renewable Plant'
              WHEN {name_expr} LIKE '%gas%' OR {name_expr} LIKE '%power station%' OR u.duid LIKE '%GT%' THEN 'Gas Turbine'
              WHEN {name_expr} LIKE '%biomass%' OR {name_expr} LIKE '%bioreactor%' OR {name_expr} LIKE '%wastewater%' THEN 'Biomass / Waste'
              ELSE ''
            END
    """
    inferred_operator = """
            CASE u.duid
              WHEN 'TARBESS1' THEN 'Stanwell Corporation'
              WHEN 'CHBESS1' THEN 'CS Energy'
              WHEN 'BBATTERY1' THEN 'Genex Power'
              WHEN 'GREENB1' THEN 'Vena Energy'
              WHEN 'WDBESS1' THEN 'Neoen / CleanCo'
              WHEN 'WDBESS2' THEN 'Neoen / CleanCo'
              WHEN 'SNB01' THEN 'Quinbrook Infrastructure Partners'
              WHEN 'SNB02' THEN 'Quinbrook Infrastructure Partners'
              WHEN 'WANDB1' THEN 'Vena Energy'
              WHEN 'BRDDBES1' THEN 'ACE Power'
              WHEN 'ULPBESS1' THEN 'Akaysha Energy'
              WHEN 'BRNDBES1' THEN 'Akaysha Energy'
              WHEN 'KEPBG1' THEN 'Windlab / Eurus Energy'
              WHEN 'BALB1' THEN 'EnergyAustralia / AusNet Services'
              WHEN 'PIBESS1' THEN 'AusNet Services / Mondo'
              WHEN 'HBESS1' THEN 'ENGIE / Fluence'
              WHEN 'RANGEB1' THEN 'Eku Energy / Shell Energy'
              WHEN 'MRNBESS1' THEN 'Valent Energy'
              WHEN 'BULBES1' THEN 'HMC Capital / Neoen'
              WHEN 'KESSB1' THEN 'Edify Energy / Sosteneo'
              WHEN 'TRGBESS1' THEN 'FRV Australia'
              ELSE ''
            END
    """
    inferred_capacity = """
            CASE u.duid
              WHEN 'TARBESS1' THEN 300.0
              WHEN 'CHBESS1' THEN 100.0
              WHEN 'BBATTERY1' THEN 50.0
              WHEN 'GREENB1' THEN 200.0
              WHEN 'WDBESS1' THEN 270.0
              WHEN 'WDBESS2' THEN 270.0
              WHEN 'SNB01' THEN 750.0
              WHEN 'SNB02' THEN 750.0
              WHEN 'WANDB1' THEN 100.0
              WHEN 'BRDDBES1' THEN 200.0
              WHEN 'ULPBESS1' THEN 150.0
              WHEN 'BRNDBES1' THEN 200.0
              WHEN 'KEPBG1' THEN 2.0
              ELSE NULL
            END
    """
    inferred_longitude = """
            CASE u.duid
              WHEN 'TARBESS1' THEN 151.9167
              WHEN 'CHBESS1' THEN 150.6170
              WHEN 'BBATTERY1' THEN 150.4670
              WHEN 'GREENB1' THEN 153.0000
              WHEN 'WDBESS1' THEN 150.1833
              WHEN 'WDBESS2' THEN 150.1833
              WHEN 'SNB01' THEN 152.9800
              WHEN 'SNB02' THEN 152.9800
              WHEN 'WANDB1' THEN 149.9600
              WHEN 'BRDDBES1' THEN 149.5000
              WHEN 'ULPBESS1' THEN 150.3100
              WHEN 'BRNDBES1' THEN 152.9800
              WHEN 'KEPBG1' THEN 144.2000
              ELSE NULL
            END
    """
    inferred_latitude = """
            CASE u.duid
              WHEN 'TARBESS1' THEN -26.7833
              WHEN 'CHBESS1' THEN -26.7400
              WHEN 'BBATTERY1' THEN -23.5700
              WHEN 'GREENB1' THEN -27.7200
              WHEN 'WDBESS1' THEN -26.9667
              WHEN 'WDBESS2' THEN -26.9667
              WHEN 'SNB01' THEN -27.3200
              WHEN 'SNB02' THEN -27.3200
              WHEN 'WANDB1' THEN -26.1400
              WHEN 'BRDDBES1' THEN -22.7200
              WHEN 'ULPBESS1' THEN -26.7200
              WHEN 'BRNDBES1' THEN -27.3200
              WHEN 'KEPBG1' THEN -20.7200
              ELSE NULL
            END
    """
    sql = f"""
        WITH all_duids AS (
            SELECT duid FROM generator_closure
            UNION
            SELECT duid FROM dudetail
            UNION
            SELECT duid FROM unit_watchlist
        ),
        latest_detail AS (
            SELECT d.*
            FROM dudetail d
            JOIN (
                SELECT duid, MAX(effectivedate) AS effectivedate, MAX(versionno) AS versionno
                FROM dudetail
                GROUP BY duid
            ) latest
              ON latest.duid = d.duid AND latest.effectivedate = d.effectivedate
             AND latest.versionno = d.versionno
        )
        SELECT
            u.duid,
            COALESCE(g.site_name, w.unit_name, '') AS site_name,
            COALESCE(g.regionid, d.regionid, w.regionid, '') AS regionid,
            CASE
              WHEN NULLIF({inferred_fuel}, '') IS NOT NULL
               AND ({name_expr} LIKE '%bess%' OR {name_expr} LIKE '%battery%' OR {name_expr} LIKE '%energy storage%')
               AND LOWER(COALESCE(pm.fuel_type, '')) NOT LIKE '%battery%' THEN NULLIF({inferred_fuel}, '')
              ELSE COALESCE(pm.fuel_type, NULLIF({inferred_fuel}, ''))
            END AS fuel_type,
            CASE
              WHEN NULLIF({inferred_technology}, '') IS NOT NULL
               AND ({name_expr} LIKE '%bess%' OR {name_expr} LIKE '%battery%' OR {name_expr} LIKE '%energy storage%')
               AND LOWER(COALESCE(pm.generation_type, '')) NOT LIKE '%battery%' THEN NULLIF({inferred_technology}, '')
              ELSE COALESCE(pm.generation_type, w.technology, d.starttype, NULLIF({inferred_technology}, ''))
            END AS technology,
            COALESCE(NULLIF({inferred_operator}, ''), pm.operator, '') AS operator,
            d.connectionpointid,
            COALESCE({inferred_capacity}, d.maxcapacity, pm.capacity_mw) AS capacity_mw,
            ROUND(COALESCE(pm.longitude, {inferred_longitude}), 6) AS longitude,
            ROUND(COALESCE(pm.latitude, {inferred_latitude}), 6) AS latitude,
            d.transmissionlossfactor,
            d.distributionlossfactor,
            g.expected_closure_year,
            COALESCE(g.commitment_status, pm.status, '') AS status
        FROM all_duids u
        LEFT JOIN generator_closure g ON g.duid = u.duid
        LEFT JOIN latest_detail d ON d.duid = u.duid
        LEFT JOIN unit_watchlist w ON w.duid = u.duid
        LEFT JOIN generator_metadata pm
          ON (
              pm.plant_key = g.site_key
              OR LOWER(pm.plant_name) = LOWER(w.unit_name)
              OR
              (
                  COALESCE(LOWER(g.site_name), LOWER(w.unit_name), '') LIKE '%battery%'
                  AND (
                      LOWER(pm.plant_name) LIKE '%battery%'
                      OR LOWER(pm.generation_type) LIKE '%battery%'
                      OR LOWER(pm.fuel_type) LIKE '%battery%'
                  )
                  AND (
                      LOWER(pm.plant_name) = LOWER(g.site_name)
                      OR LOWER(pm.plant_name) = LOWER(w.unit_name)
                      OR pm.plant_key = g.site_key
                      OR pm.plant_key LIKE '%' || g.site_key || '%'
                      OR g.site_key LIKE '%' || pm.plant_key || '%'
                      OR LOWER(pm.plant_name) LIKE '%' || LOWER(g.site_name) || '%'
                      OR LOWER(pm.plant_name) LIKE '%' || LOWER(w.unit_name) || '%'
                  )
              )
              OR (
                  COALESCE(LOWER(g.site_name), LOWER(w.unit_name), '') NOT LIKE '%battery%'
                  AND LOWER(pm.plant_name) NOT LIKE '%battery%'
                  AND LOWER(pm.generation_type) NOT LIKE '%battery%'
                  AND LOWER(pm.fuel_type) NOT LIKE '%battery%'
                  AND (
                      LOWER(pm.plant_name) = LOWER(g.site_name)
                      OR LOWER(pm.plant_name) = LOWER(w.unit_name)
                      OR pm.plant_key = g.site_key
                      OR pm.plant_key LIKE '%' || g.site_key || '%'
                      OR g.site_key LIKE '%' || pm.plant_key || '%'
                      OR LOWER(pm.plant_name) LIKE '%' || LOWER(g.site_name) || '%'
                      OR LOWER(g.site_name) LIKE '%' || LOWER(pm.plant_name) || '%'
                      OR LOWER(pm.plant_name) LIKE '%' || LOWER(w.unit_name) || '%'
                      OR LOWER(w.unit_name) LIKE '%' || LOWER(pm.plant_name) || '%'
                  )
              )
          )
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += """
        ORDER BY regionid,
                 CASE
                   WHEN LOWER(COALESCE(pm.fuel_type, '')) LIKE '%brown coal%' THEN 1
                   WHEN LOWER(COALESCE(pm.fuel_type, '')) LIKE '%wind%' THEN 2
                   WHEN LOWER(COALESCE(pm.fuel_type, '')) LIKE '%solar%' THEN 3
                   WHEN LOWER(COALESCE(pm.fuel_type, '')) LIKE '%battery%' THEN 4
                   WHEN LOWER(COALESCE(pm.fuel_type, '')) LIKE '%gas%' THEN 5
                   WHEN LOWER(COALESCE(pm.fuel_type, '')) LIKE '%water%' THEN 6
                   WHEN COALESCE(pm.fuel_type, '') = '' THEN 9
                   ELSE 7
                 END,
                 capacity_mw DESC,
                 g.expected_closure_year,
                 u.duid
        LIMIT ?
    """
    columns = ("duid", "site_name", "regionid", "fuel_type", "technology", "operator", "connectionpointid", "capacity_mw", "longitude", "latitude", "tlf", "dlf", "expected_closure_year", "status")
    params.append(parsed.limit * 20)
    rows = _dedupe_generator_info(_fetch(conn, sql, params))
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _generator_snapshot(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    duid = _find_duid(parsed.text)
    if not duid:
        return Answer(parsed.text, parsed.intent, (), [])
    where = ["p.duid = ?", "p.bidtype = ?"]
    params: list[object] = [duid, parsed.bidtype]
    if parsed.start_time:
        where.append("p.interval_datetime > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("p.interval_datetime <= ?")
        params.append(_format_time(parsed.end_time))
    availability = " + ".join(f"COALESCE(p.bandavail{i}, 0)" for i in range(1, 11))
    weighted_price = " + ".join(f"COALESCE(p.bandavail{i}, 0) * COALESCE(b.priceband{i}, 0)" for i in range(1, 11))
    regional_rrp = "COALESCE(price.rrp, r.rrp)"
    in_market_availability = " + ".join(
        f"CASE WHEN b.priceband{i} <= {regional_rrp} THEN COALESCE(p.bandavail{i}, 0) ELSE 0 END"
        for i in range(1, 11)
    )
    in_market_weighted_price = " + ".join(
        f"CASE WHEN b.priceband{i} <= {regional_rrp} THEN COALESCE(p.bandavail{i}, 0) * COALESCE(b.priceband{i}, 0) ELSE 0 END"
        for i in range(1, 11)
    )
    daily_band_select = ",\n            ".join(
        f"ROUND(AVG(b.priceband{i}), 3) AS avg_priceband{i}, "
        f"ROUND(SUM(COALESCE(p.bandavail{i}, 0) / 12.0), 2) AS band{i}_mwh"
        for i in range(1, 11)
    )
    fuel_type = "COALESCE(pm.fuel_type, w.technology, '')"
    variable_cost = f"""
        CASE
          WHEN LOWER({fuel_type}) LIKE '%brown coal%' THEN 25.0
          WHEN LOWER({fuel_type}) LIKE '%black coal%' OR LOWER({fuel_type}) = 'coal' THEN 45.0
          WHEN LOWER({fuel_type}) LIKE '%gas%' THEN 95.0
          WHEN LOWER({fuel_type}) LIKE '%diesel%' THEN 180.0
          WHEN LOWER({fuel_type}) LIKE '%hydro%' OR LOWER({fuel_type}) LIKE '%water%' THEN 10.0
          WHEN LOWER({fuel_type}) LIKE '%wind%' THEN 5.0
          WHEN LOWER({fuel_type}) LIKE '%solar%' THEN 5.0
          WHEN LOWER({fuel_type}) LIKE '%battery%' OR LOWER({fuel_type}) LIKE '%storage%' THEN 3.0
          ELSE 20.0
        END
    """
    sql = f"""
        WITH latest_detail AS (
            SELECT d.*
            FROM dudetail d
            JOIN (
                SELECT duid, MAX(effectivedate) AS effectivedate, MAX(versionno) AS versionno
                FROM dudetail
                GROUP BY duid
            ) latest
              ON latest.duid = d.duid
             AND latest.effectivedate = d.effectivedate
             AND latest.versionno = d.versionno
        )
        SELECT
            p.interval_datetime,
            p.duid,
            COALESCE(g.site_name, w.unit_name, '') AS site_name,
            COALESCE(g.regionid, d.regionid, w.regionid, '') AS regionid,
            p.direction,
            p.bidtype,
            ROUND(p.maxavail, 3) AS maxavail_mw,
            ROUND(({availability}), 3) AS bid_available_mw,
            ROUND(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) END, 3) AS weighted_bid_price,
            ROUND(l.totalcleared, 3) AS dispatch_target_mw,
            ROUND(l.initialmw, 3) AS initial_mw,
            ROUND(s.scadavalue, 3) AS actual_scada_mw,
            ROUND(COALESCE(price.rrp, r.rrp), 3) AS regional_rrp,
            ROUND(r.totaldemand, 3) AS regional_totaldemand_mw,
            ROUND(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) - COALESCE(price.rrp, r.rrp) END, 3) AS bid_spread_to_rrp,
            ROUND(CASE WHEN r.totaldemand > 0 THEN 100.0 * ({availability}) / r.totaldemand END, 3) AS bid_available_pct_demand,
            ROUND(d.transmissionlossfactor, 5) AS tlf,
            ROUND(d.distributionlossfactor, 5) AS dlf
        FROM bid_per_offer p
        LEFT JOIN bid_day_offer b
          ON b.settlementdate = p.settlementdate
         AND b.duid = p.duid
         AND b.bidtype = p.bidtype
         AND b.direction = p.direction
        LEFT JOIN dispatch_load l
          ON l.settlementdate = p.interval_datetime AND l.duid = p.duid
        LEFT JOIN dispatch_unit_scada s
          ON s.settlementdate = p.interval_datetime AND s.duid = p.duid
        LEFT JOIN generator_closure g
          ON g.duid = p.duid
        LEFT JOIN unit_watchlist w
          ON w.duid = p.duid
        LEFT JOIN latest_detail d
          ON d.duid = p.duid
        LEFT JOIN dispatch_price_effective price
          ON price.settlementdate = p.interval_datetime
         AND price.regionid = COALESCE(g.regionid, d.regionid, w.regionid)
        LEFT JOIN dispatchregionsum r
          ON r.settlementdate = p.interval_datetime
         AND r.regionid = COALESCE(g.regionid, d.regionid, w.regionid)
        WHERE {" AND ".join(where)}
        ORDER BY p.interval_datetime DESC, p.direction
        LIMIT ?
    """
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    columns = (
        "interval_datetime",
        "duid",
        "site_name",
        "regionid",
        "direction",
        "bidtype",
        "maxavail_mw",
        "bid_available_mw",
        "weighted_bid_price",
        "dispatch_target_mw",
        "initial_mw",
        "actual_scada_mw",
        "regional_rrp",
        "regional_totaldemand_mw",
        "bid_spread_to_rrp",
        "bid_available_pct_demand",
        "tlf",
        "dlf",
    )
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _generator_bid_detail(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    duid = _find_duid(parsed.text)
    if not duid:
        return Answer(parsed.text, parsed.intent, (), [])
    where = ["p.duid = ?", "p.bidtype = ?"]
    params: list[object] = [duid, parsed.bidtype]
    if parsed.start_time:
        where.append("p.interval_datetime > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("p.interval_datetime <= ?")
        params.append(_format_time(parsed.end_time))
    availability = " + ".join(f"COALESCE(p.bandavail{i}, 0)" for i in range(1, 11))
    weighted_price = " + ".join(f"COALESCE(p.bandavail{i}, 0) * COALESCE(b.priceband{i}, 0)" for i in range(1, 11))
    band_price_cols = ",\n            ".join(f"ROUND(b.priceband{i}, 3) AS priceband{i}" for i in range(1, 11))
    band_avail_cols = ",\n            ".join(f"ROUND(p.bandavail{i}, 3) AS bandavail{i}_mw" for i in range(1, 11))
    sql = f"""
        WITH latest_detail AS (
            SELECT d.*
            FROM dudetail d
            JOIN (
                SELECT duid, MAX(effectivedate) AS effectivedate, MAX(versionno) AS versionno
                FROM dudetail
                GROUP BY duid
            ) latest
              ON latest.duid = d.duid
             AND latest.effectivedate = d.effectivedate
             AND latest.versionno = d.versionno
        )
        SELECT
            p.interval_datetime,
            p.duid,
            COALESCE(g.site_name, w.unit_name, '') AS site_name,
            COALESCE(g.regionid, d.regionid, w.regionid, '') AS regionid,
            p.direction,
            p.bidtype,
            ROUND(({availability}), 3) AS bid_available_mw,
            ROUND(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) END, 3) AS weighted_bid_price,
            ROUND(l.totalcleared, 3) AS dispatch_target_mw,
            ROUND(l.initialmw, 3) AS initial_mw,
            ROUND(s.scadavalue, 3) AS actual_scada_mw,
            ROUND(COALESCE(price.rrp, r.rrp), 3) AS regional_rrp,
            ROUND(r.totaldemand, 3) AS regional_totaldemand_mw,
            ROUND(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) - COALESCE(price.rrp, r.rrp) END, 3) AS bid_spread_to_rrp,
            ROUND(CASE WHEN r.totaldemand > 0 THEN 100.0 * ({availability}) / r.totaldemand END, 3) AS bid_available_pct_demand,
            {band_price_cols},
            {band_avail_cols}
        FROM bid_per_offer p
        LEFT JOIN bid_day_offer b
          ON b.settlementdate = p.settlementdate
         AND b.duid = p.duid
         AND b.bidtype = p.bidtype
         AND b.direction = p.direction
        LEFT JOIN dispatch_load l
          ON l.settlementdate = p.interval_datetime AND l.duid = p.duid
        LEFT JOIN dispatch_unit_scada s
          ON s.settlementdate = p.interval_datetime AND s.duid = p.duid
        LEFT JOIN generator_closure g
          ON g.duid = p.duid
        LEFT JOIN unit_watchlist w
          ON w.duid = p.duid
        LEFT JOIN latest_detail d
          ON d.duid = p.duid
        LEFT JOIN dispatch_price_effective price
          ON price.settlementdate = p.interval_datetime
         AND price.regionid = COALESCE(g.regionid, d.regionid, w.regionid)
        LEFT JOIN dispatchregionsum r
          ON r.settlementdate = p.interval_datetime
         AND r.regionid = COALESCE(g.regionid, d.regionid, w.regionid)
        WHERE {" AND ".join(where)}
        ORDER BY p.interval_datetime DESC, p.direction
        LIMIT ?
    """
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    columns = (
        "interval_datetime", "duid", "site_name", "regionid", "direction", "bidtype",
        "bid_available_mw", "weighted_bid_price", "dispatch_target_mw", "initial_mw",
        "actual_scada_mw", "regional_rrp", "regional_totaldemand_mw",
        "bid_spread_to_rrp", "bid_available_pct_demand",
        *(f"priceband{i}" for i in range(1, 11)),
        *(f"bandavail{i}_mw" for i in range(1, 11)),
    )
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _daily_bid_monitor(conn: sqlite3.Connection, parsed: ParsedQuestion) -> Answer:
    where = ["p.bidtype = ?"]
    params: list[object] = [parsed.bidtype]
    duid = _find_duid(parsed.text)
    if duid:
        where.append("p.duid = ?")
        params.append(duid)
    if parsed.region:
        where.append("COALESCE(g.regionid, d.regionid, w.regionid) = ?")
        params.append(parsed.region)
    if parsed.start_time:
        where.append("p.interval_datetime > ?")
        params.append(_format_time(parsed.start_time))
    if parsed.end_time:
        where.append("p.interval_datetime <= ?")
        params.append(_format_time(parsed.end_time))
    availability = " + ".join(f"COALESCE(p.bandavail{i}, 0)" for i in range(1, 11))
    weighted_price = " + ".join(f"COALESCE(p.bandavail{i}, 0) * COALESCE(b.priceband{i}, 0)" for i in range(1, 11))
    regional_rrp = "COALESCE(price.rrp, r.rrp)"
    in_market_availability = " + ".join(
        f"CASE WHEN b.priceband{i} <= {regional_rrp} THEN COALESCE(p.bandavail{i}, 0) ELSE 0 END"
        for i in range(1, 11)
    )
    in_market_weighted_price = " + ".join(
        f"CASE WHEN b.priceband{i} <= {regional_rrp} THEN COALESCE(p.bandavail{i}, 0) * COALESCE(b.priceband{i}, 0) ELSE 0 END"
        for i in range(1, 11)
    )
    daily_band_select = ",\n            ".join(
        f"ROUND(AVG(b.priceband{i}), 3) AS avg_priceband{i}, "
        f"ROUND(SUM(COALESCE(p.bandavail{i}, 0) / 12.0), 2) AS band{i}_mwh"
        for i in range(1, 11)
    )
    fuel_type = "COALESCE(profile.fuel_type, w.technology, '')"
    variable_cost = f"""
        CASE
          WHEN LOWER({fuel_type}) LIKE '%brown coal%' THEN 25.0
          WHEN LOWER({fuel_type}) LIKE '%black coal%' OR LOWER({fuel_type}) = 'coal' THEN 45.0
          WHEN LOWER({fuel_type}) LIKE '%gas%' THEN 95.0
          WHEN LOWER({fuel_type}) LIKE '%diesel%' THEN 180.0
          WHEN LOWER({fuel_type}) LIKE '%hydro%' OR LOWER({fuel_type}) LIKE '%water%' THEN 10.0
          WHEN LOWER({fuel_type}) LIKE '%wind%' THEN 5.0
          WHEN LOWER({fuel_type}) LIKE '%solar%' THEN 5.0
          WHEN LOWER({fuel_type}) LIKE '%battery%' OR LOWER({fuel_type}) LIKE '%storage%' THEN 3.0
          ELSE 20.0
        END
    """
    sql = f"""
        WITH latest_detail AS (
            SELECT d.*
            FROM dudetail d
            JOIN (
                SELECT duid, MAX(effectivedate) AS effectivedate
                FROM dudetail
                GROUP BY duid
            ) latest
              ON latest.duid = d.duid AND latest.effectivedate = d.effectivedate
        ),
        generator_profile AS (
            SELECT
                u.duid,
                MAX(COALESCE(pm.fuel_type, w.technology, '')) AS fuel_type
            FROM (SELECT DISTINCT duid FROM bid_per_offer) u
            LEFT JOIN generator_closure g
              ON g.duid = u.duid
            LEFT JOIN unit_watchlist w
              ON w.duid = u.duid
            LEFT JOIN generator_metadata pm
              ON (
                  pm.plant_key = g.site_key
                  OR LOWER(pm.plant_name) = LOWER(g.site_name)
                  OR LOWER(pm.plant_name) = LOWER(w.unit_name)
                  OR LOWER(g.site_name) LIKE '%' || LOWER(pm.plant_name) || '%'
                  OR LOWER(pm.plant_name) LIKE '%' || LOWER(g.site_name) || '%'
              )
            GROUP BY u.duid
        )
        SELECT
            substr(p.interval_datetime, 1, 10) AS day,
            p.duid,
            COALESCE(g.site_name, w.unit_name, '') AS site_name,
            COALESCE(g.regionid, d.regionid, w.regionid, '') AS regionid,
            {fuel_type} AS fuel_type,
            p.direction,
            COUNT(*) AS intervals,
            ROUND(AVG(p.maxavail), 3) AS avg_maxavail_mw,
            ROUND(AVG(({availability})), 3) AS avg_bid_availability_mw,
            ROUND(AVG(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) END), 3) AS avg_weighted_bid_price,
            ROUND(AVG(({in_market_availability})), 3) AS avg_in_market_bid_mw,
            ROUND(AVG(CASE WHEN ({in_market_availability}) > 0 THEN ({in_market_weighted_price}) / ({in_market_availability}) END), 3) AS avg_in_market_bid_price,
            ROUND(100.0 * SUM(({in_market_availability})) / NULLIF(SUM(({availability})), 0), 3) AS in_market_bid_pct,
            ROUND(AVG(l.totalcleared), 3) AS avg_dispatch_target_mw,
            ROUND(AVG(s.scadavalue), 3) AS avg_actual_output_mw,
            ROUND(AVG({regional_rrp}), 3) AS avg_region_rrp,
            ROUND(AVG(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) - {regional_rrp} END), 3) AS avg_bid_spread_to_rrp,
            ROUND(MIN({regional_rrp}), 3) AS min_region_rrp,
            ROUND(MAX({regional_rrp}), 3) AS max_region_rrp,
            ROUND(AVG(r.totaldemand), 3) AS avg_region_totaldemand_mw,
            ROUND(AVG(d.transmissionlossfactor), 5) AS avg_tlf,
            ROUND(AVG(d.distributionlossfactor), 5) AS avg_dlf,
            ROUND(AVG({variable_cost}), 3) AS assumed_variable_cost,
            ROUND(SUM(({availability}) / 12.0), 2) AS bid_volume_mwh,
            ROUND(SUM(({in_market_availability}) / 12.0), 2) AS in_market_bid_mwh,
            ROUND(SUM(({availability}) * COALESCE({regional_rrp}, 0) / 12.0), 2) AS bid_exposure_value,
            ROUND(SUM(({in_market_availability}) * COALESCE({regional_rrp}, 0) / 12.0), 2) AS in_market_exposure_value,
            ROUND(SUM(COALESCE(s.scadavalue, l.totalcleared, 0) * COALESCE({regional_rrp}, 0) / 12.0), 2) AS estimated_energy_revenue,
            ROUND(SUM(COALESCE(s.scadavalue, l.totalcleared, 0) * (COALESCE({regional_rrp}, 0) - ({variable_cost})) / 12.0), 2) AS estimated_gross_margin,
            ROUND(SUM(({in_market_availability}) * (COALESCE({regional_rrp}, 0) - ({variable_cost})) / 12.0), 2) AS bid_proxy_gross_margin,
            SUM(CASE WHEN l.totalcleared IS NOT NULL THEN 1 ELSE 0 END) AS dispatch_intervals,
            SUM(CASE WHEN s.scadavalue IS NOT NULL THEN 1 ELSE 0 END) AS scada_intervals,
            SUM(CASE WHEN {regional_rrp} IS NOT NULL THEN 1 ELSE 0 END) AS price_intervals,
            SUM(CASE WHEN {regional_rrp} < 0 THEN 1 ELSE 0 END) AS negative_price_intervals,
            SUM(CASE WHEN {regional_rrp} >= 300 THEN 1 ELSE 0 END) AS high_price_intervals,
            {daily_band_select}
        FROM bid_per_offer p
        LEFT JOIN bid_day_offer b
          ON b.settlementdate = p.settlementdate
         AND b.duid = p.duid
         AND b.bidtype = p.bidtype
         AND b.direction = p.direction
        LEFT JOIN dispatch_load l
          ON l.settlementdate = p.interval_datetime AND l.duid = p.duid
        LEFT JOIN dispatch_unit_scada s
          ON s.settlementdate = p.interval_datetime AND s.duid = p.duid
        LEFT JOIN generator_closure g
          ON g.duid = p.duid
        LEFT JOIN unit_watchlist w
          ON w.duid = p.duid
        LEFT JOIN generator_profile profile
          ON profile.duid = p.duid
        LEFT JOIN latest_detail d
          ON d.duid = p.duid
        LEFT JOIN dispatch_price_effective price
          ON price.settlementdate = p.interval_datetime
         AND price.regionid = COALESCE(g.regionid, d.regionid, w.regionid)
        LEFT JOIN dispatchregionsum r
          ON r.settlementdate = p.interval_datetime
         AND r.regionid = COALESCE(g.regionid, d.regionid, w.regionid)
        WHERE {" AND ".join(where)}
        GROUP BY 1, 2, 3, 4, 5, 6
        ORDER BY 1 DESC, 4, 2, 6
        LIMIT ?
    """
    params.append(parsed.limit)
    rows = _fetch(conn, sql, params)
    columns = (
        "day", "duid", "site_name", "regionid", "fuel_type", "direction", "intervals",
        "avg_maxavail_mw", "avg_bid_availability_mw", "avg_weighted_bid_price",
        "avg_in_market_bid_mw", "avg_in_market_bid_price", "in_market_bid_pct", "avg_dispatch_target_mw",
        "avg_actual_output_mw", "avg_region_rrp", "avg_bid_spread_to_rrp",
        "min_region_rrp", "max_region_rrp", "avg_region_totaldemand_mw",
        "avg_tlf", "avg_dlf", "assumed_variable_cost", "bid_volume_mwh", "in_market_bid_mwh",
        "bid_exposure_value", "in_market_exposure_value",
        "estimated_energy_revenue", "estimated_gross_margin", "bid_proxy_gross_margin",
        "dispatch_intervals", "scada_intervals",
        "price_intervals", "negative_price_intervals", "high_price_intervals",
    ) + tuple(
        value
        for i in range(1, 11)
        for value in (f"avg_priceband{i}", f"band{i}_mwh")
    )
    return Answer(parsed.text, parsed.intent, columns, rows, sql, tuple(params))


def _fetch(conn: sqlite3.Connection, sql: str, params: Iterable[object]) -> list[tuple[object, ...]]:
    return [tuple(row) for row in conn.execute(sql, tuple(params))]


def _dedupe_by_column(rows: list[tuple[object, ...]], column_index: int) -> list[tuple[object, ...]]:
    seen = set()
    unique = []
    for row in rows:
        key = row[column_index]
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def _dedupe_generator_info(rows: list[tuple[object, ...]]) -> list[tuple[object, ...]]:
    best: dict[object, tuple[object, ...]] = {}
    for row in rows:
        duid = row[0]
        if duid not in best or _generator_info_score(row) > _generator_info_score(best[duid]):
            best[duid] = row
    return sorted(best.values(), key=_generator_info_sort_key)


def _generator_info_score(row: tuple[object, ...]) -> tuple[int, float, int]:
    fuel = str(row[3] or "").strip()
    capacity = _float_or_zero(row[7])
    has_geo = int(row[8] is not None and row[9] is not None)
    has_fuel = int(bool(fuel))
    return (has_fuel, capacity, has_geo)


def _generator_info_sort_key(row: tuple[object, ...]) -> tuple[object, int, float, object, object]:
    return (
        row[2] or "",
        _fuel_sort_rank(str(row[3] or "")),
        -_float_or_zero(row[7]),
        row[12] or 9999,
        row[0] or "",
    )


def _fuel_sort_rank(fuel: str) -> int:
    text = fuel.lower()
    if "coal" in text:
        return 1
    if "wind" in text:
        return 2
    if "solar" in text:
        return 3
    if "battery" in text or "storage" in text:
        return 4
    if "gas" in text:
        return 5
    if "water" in text or "hydro" in text:
        return 6
    if not text:
        return 9
    return 7


def _float_or_zero(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _find_region(text: str) -> str | None:
    upper = text.upper()
    for region in REGIONS:
        if re.search(rf"\b{region}\b", upper):
            return region
    return None


def _find_bidtype(text: str) -> str:
    upper = text.upper()
    for bidtype in ("ENERGY", "RAISE6SEC", "RAISE60SEC", "RAISE5MIN", "RAISEREG", "LOWER6SEC", "LOWER60SEC", "LOWER5MIN", "LOWERREG"):
        if re.search(rf"\b{bidtype}\b", upper):
            return bidtype
    return "ENERGY"


def _find_limit(text: str) -> int | None:
    match = re.search(r"\b(?:top|limit|last|latest|recent)\s+(\d+)\b", text, flags=re.IGNORECASE)
    if not match:
        return None
    return max(1, int(match.group(1)))


def _find_duid(text: str) -> str | None:
    stop_words = {
        "AEMO", "MMS", "NEM", "SQL", "RRP", "DUID", "DAILY", "BID", "BIDS",
        "ENERGY", "LAST", "DAYS", "DAY", "WEEK", "WEEKS", "MONTH", "MONTHS",
        "GENERATOR", "GENERATORS", "INFO", "INFORMATION", "PRICE", "QUANTITY",
        "TOTAL", "DEMAND", "REGIONAL", "ACTUAL", "OUTPUT", "ALL", "FOR", "FROM", "THE", "TO",
        "WHAT", "WAS", "WERE", "AVERAGE", "AVG", "MEAN", "COMPARE", "COMPARISON",
        "BATTERY", "BATTERIES", "TRADITIONAL", "LATEST", "RECENT", "SNAPSHOT",
        "BAND", "BANDS", "AVAILABILITY", "OFFER", "OFFERS", "BIDDING",
        "AND", "OR", "WITH", "BY", "AT", "IN", "OF",
    }
    for match in re.finditer(r"\b[A-Z][A-Z0-9_]{2,12}\b", text.upper()):
        value = match.group(0)
        if value not in set(REGIONS) | stop_words:
            return value
    return None


def _find_glossary_term(text: str) -> str | None:
    upper = text.upper()
    for term in ("DUID", "MMS", "RRP", "BIDTYPE", "INTERVENTION", "SETTLEMENTDATE"):
        if re.search(rf"\b{term}\b", upper):
            return term
    return None


def _find_time_range(text: str) -> tuple[datetime | None, datetime | None]:
    relative = _find_relative_range(text)
    if relative != (None, None):
        return relative
    values = [_parse_time_match(match.group(0)) for match in _time_pattern().finditer(text)]
    values = [value for value in values if value is not None]
    if len(values) >= 2:
        return values[0], values[1]
    if len(values) == 1:
        lowered = text.lower()
        if any(word in lowered for word in ("before", "until", "to", "end")):
            return None, values[0]
        return values[0], None
    return None, None


def _find_relative_range(text: str) -> tuple[datetime | None, datetime | None]:
    lowered = text.lower()
    match = re.search(r"\blast\s+(\d+)\s+(day|days|week|weeks|month|months)\b", lowered)
    if not match:
        return None, None
    amount = int(match.group(1))
    unit = match.group(2)
    days = amount
    if unit.startswith("week"):
        days = amount * 7
    elif unit.startswith("month"):
        days = amount * 31
    end = datetime.now().replace(microsecond=0)
    start = end - timedelta(days=days)
    return start, end


def _time_pattern() -> re.Pattern[str]:
    return re.compile(
        r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?\b"
    )


def _parse_time_match(value: str) -> datetime | None:
    normalized = value.replace("-", "/").replace("T", " ")
    if " " not in normalized:
        normalized += " 00:00:00"
    elif re.search(r"\s\d{1,2}:\d{2}$", normalized):
        normalized += ":00"
    try:
        return parse_datetime(normalized)
    except ValueError:
        return None


def _format_time(value: datetime) -> str:
    return value.strftime("%Y/%m/%d %H:%M:%S")
