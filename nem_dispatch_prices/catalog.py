from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogEntry:
    name: str
    kind: str
    plain_name: str
    description: str
    key_columns: tuple[str, ...]
    example_questions: tuple[str, ...]
    aliases: tuple[str, ...] = ()


CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        name="DISPATCHPRICE",
        kind="MMS table",
        plain_name="regional dispatch price",
        description="5-minute regional energy and FCAS prices. Use this for RRP, average price, min/max price, and price time series by region.",
        key_columns=("SETTLEMENTDATE", "REGIONID", "RRP", "INTERVENTION"),
        example_questions=("latest 10 prices in NSW1", "average price in SA1 from 2024/01/01 to 2024/01/31"),
        aliases=("price", "rrp", "regional price", "dispatch price"),
    ),
    CatalogEntry(
        name="BIDDAYOFFER_D",
        kind="MMS table",
        plain_name="daily bid price bands",
        description="Daily bid price bands for each DUID, bid type, and direction. Join this to BIDPEROFFER_D to price bid availability.",
        key_columns=("SETTLEMENTDATE", "DUID", "BIDTYPE", "DIRECTION", "PRICEBAND1..10"),
        example_questions=("compare battery and traditional energy bids from 2024/01/01 to 2024/02/01",),
        aliases=("bid price", "price band", "daily bid"),
    ),
    CatalogEntry(
        name="BIDPEROFFER_D",
        kind="MMS table",
        plain_name="5-minute bid availability",
        description="5-minute bid availability by DUID and price band. This is the main table for comparing how batteries and generators offered capacity.",
        key_columns=("INTERVAL_DATETIME", "DUID", "BIDTYPE", "DIRECTION", "MAXAVAIL", "BANDAVAIL1..10"),
        example_questions=("compare battery and traditional energy bids from 2024/01/01 to 2024/02/01",),
        aliases=("bid availability", "offer availability", "band availability"),
    ),
    CatalogEntry(
        name="generator_closure",
        kind="metadata table",
        plain_name="generator closure metadata",
        description="DUID-level site name, region, commitment status, and expected closure year from the AEMO closure workbook.",
        key_columns=("DUID", "REGIONID", "SITE_NAME", "EXPECTED_CLOSURE_YEAR"),
        example_questions=("closure year for NSW1", "closure year for ER01"),
        aliases=("closure", "retirement", "retire", "site name"),
    ),
    CatalogEntry(
        name="DISPATCHLOAD",
        kind="MMS table",
        plain_name="unit dispatch quantity",
        description="5-minute unit dispatch targets and quantities, including TOTALCLEARED, INITIALMW, availability, and semi-dispatch cap fields.",
        key_columns=("SETTLEMENTDATE", "DUID", "INTERVENTION", "TOTALCLEARED", "INITIALMW", "AVAILABILITY"),
        example_questions=("unit quantity for ER01 last 7 days", "compare bids and dispatched quantity for batteries"),
        aliases=("quantity", "dispatch quantity", "totalcleared", "dispatchload"),
    ),
    CatalogEntry(
        name="DISPATCHREGIONSUM",
        kind="MMS table",
        plain_name="regional demand and total quantity",
        description="5-minute regional totals such as TOTALDEMAND, available generation, available load, dispatchable generation, and dispatchable load.",
        key_columns=("SETTLEMENTDATE", "REGIONID", "INTERVENTION", "TOTALDEMAND", "AVAILABLEGENERATION"),
        example_questions=("total demand in NSW1 last 7 days",),
        aliases=("total demand", "regional demand", "total quantity", "dispatchregionsum"),
    ),
    CatalogEntry(
        name="DISPATCH_UNIT_SCADA",
        kind="MMS table",
        plain_name="actual unit output",
        description="5-minute unit SCADA metered output. Useful for comparing dispatch targets, bids, and actual generation or battery operation.",
        key_columns=("SETTLEMENTDATE", "DUID", "SCADAVALUE"),
        example_questions=("actual output for HPRG1 last 7 days",),
        aliases=("scada", "actual output", "metered output"),
    ),
    CatalogEntry(
        name="DUDETAIL",
        kind="MMS table",
        plain_name="unit technical and loss factor details",
        description="Effective-dated unit details, including region, connection point, max capacity, transmission loss factor (TLF), and distribution loss factor (DLF) where published.",
        key_columns=("EFFECTIVEDATE", "DUID", "VERSIONNO", "TRANSMISSIONLOSSFACTOR", "DISTRIBUTIONLOSSFACTOR", "MAXCAPACITY"),
        example_questions=("TLF for ER01", "loss factors for batteries"),
        aliases=("tlf", "dlf", "loss factor", "technical details", "capacity"),
    ),
)


GLOSSARY: dict[str, str] = {
    "DUID": "Dispatchable Unit Identifier: AEMO's short code for a generating unit, load, battery, or scheduled resource.",
    "MMS": "Market Management System: AEMO's operational market data model and published data archive.",
    "RRP": "Regional Reference Price: the regional spot price in $/MWh for an interval.",
    "BIDTYPE": "The service being offered, such as ENERGY, RAISE6SEC, RAISE60SEC, RAISE5MIN, RAISEREG, LOWER6SEC, LOWER60SEC, LOWER5MIN, or LOWERREG.",
    "INTERVENTION": "AEMO intervention flag. For many user questions, the effective view selects the highest intervention record per interval.",
    "SETTLEMENTDATE": "The market interval timestamp. In this project, time filters use rows after the start time and up to the end time.",
    "TOTALCLEARED": "The dispatch target quantity for a unit in MW for the interval.",
    "SCADAVALUE": "Metered or telemetered unit output in MW from DISPATCH_UNIT_SCADA.",
    "TOTALDEMAND": "Regional operational demand in MW from DISPATCHREGIONSUM.",
    "TLF": "Transmission Loss Factor. Often represented in MMS as TRANSMISSIONLOSSFACTOR.",
    "DLF": "Distribution Loss Factor. Often represented in MMS as DISTRIBUTIONLOSSFACTOR.",
}


def catalog_rows(limit: int = 50) -> list[tuple[str, str, str, str, str]]:
    return [
        (entry.name, entry.kind, entry.plain_name, entry.description, ", ".join(entry.key_columns))
        for entry in CATALOG[:limit]
    ]


def glossary_rows(term: str | None = None) -> list[tuple[str, str]]:
    if term:
        upper = term.upper()
        return [(key, value) for key, value in GLOSSARY.items() if key == upper]
    return sorted(GLOSSARY.items())


def find_catalog_entry(text: str) -> CatalogEntry | None:
    lowered = text.lower()
    for entry in CATALOG:
        terms = (entry.name.lower(), entry.plain_name.lower(), *(alias.lower() for alias in entry.aliases))
        if any(term in lowered for term in terms):
            return entry
    return None
