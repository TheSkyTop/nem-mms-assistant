from __future__ import annotations

import sqlite3
from datetime import datetime
import math

import numpy as np
import pandas as pd


def volume_weighted_average_price(output, prices) -> float | None:
    output = pd.Series(output, dtype="float64")
    prices = pd.Series(prices, dtype="float64")
    total_volume = output.sum()
    if total_volume == 0:
        return None
    return (output * prices).sum() / total_volume


def volume_weighted_average_trading_price(capacity_and_scada_grouped):
    return volume_weighted_average_price(
        capacity_and_scada_grouped["TRADING_TOTALCLEARED"],
        capacity_and_scada_grouped["TRADING_RRP"],
    )


def volume_weighted_average_spot_price(capacity_and_scada_grouped):
    return volume_weighted_average_price(
        capacity_and_scada_grouped["SCADAVALUE"],
        capacity_and_scada_grouped["DISPATCH_RRP"],
    )


def alt_volume_weighted_average_trading_price(capacity_and_scada_grouped):
    return volume_weighted_average_price(
        capacity_and_scada_grouped["TRADING_TOTALCLEARED"],
        capacity_and_scada_grouped["TRADING_VWAP"],
    )


def capacity_factor(capacity_and_scada_grouped):
    scada_data = np.where(
        capacity_and_scada_grouped["SCADAVALUE"].isnull(),
        0.0,
        capacity_and_scada_grouped["SCADAVALUE"],
    )
    return (scada_data / capacity_and_scada_grouped["MAXCAPACITY"]).mean()


def volume(capacity_and_scada_grouped):
    return capacity_and_scada_grouped["SCADAVALUE"].sum() / 12


def performance_at_nodal_peak(capacity_and_scada_grouped):
    index_max = capacity_and_scada_grouped["TOTALDEMAND"].idxmax()
    output_at_peak = capacity_and_scada_grouped["SCADAVALUE"][index_max]
    if np.isnan(output_at_peak):
        output_at_peak = 0
    return output_at_peak / capacity_and_scada_grouped["MAXCAPACITY"][index_max]


def capacity_factor_over_90th_percentile_of_nodal_demand(capacity_and_scada_grouped):
    data_entries = len(capacity_and_scada_grouped["TOTALDEMAND"])
    entries_in_90th_percentile = math.ceil(data_entries / 10)
    peak_subset = capacity_and_scada_grouped.sort_values("TOTALDEMAND", ascending=False)
    peak_subset = peak_subset.reset_index(drop=True).iloc[:entries_in_90th_percentile, :]
    return capacity_factor(peak_subset)


def stats_for_group(capacity_and_scada_grouped):
    month = list(capacity_and_scada_grouped["MONTH"])[0]
    duid = list(capacity_and_scada_grouped["DUID"])[0]
    return pd.DataFrame(
        {
            "Month": [month],
            "DUID": [duid],
            "CapacityFactor": [capacity_factor(capacity_and_scada_grouped)],
            "Volume": [volume(capacity_and_scada_grouped)],
            "TRADING_VWAP": [volume_weighted_average_trading_price(capacity_and_scada_grouped)],
            "DISPATCH_VWAP": [volume_weighted_average_spot_price(capacity_and_scada_grouped)],
            "NodalPeakCapacityFactor": performance_at_nodal_peak(capacity_and_scada_grouped),
            "Nodal90thPercentileCapacityFactor": [
                capacity_factor_over_90th_percentile_of_nodal_demand(capacity_and_scada_grouped)
            ],
        }
    )


def stats_by_month_and_plant(capacity_and_scada):
    capacity_and_scada = capacity_and_scada.copy()
    capacity_and_scada["effective_set_date"] = capacity_and_scada["SETTLEMENTDATE"]
    capacity_and_scada["MONTH"] = (
        capacity_and_scada["effective_set_date"].dt.year.astype(str)
        + "-"
        + capacity_and_scada["effective_set_date"].dt.month.astype(str).str.zfill(2)
    )
    frames = [stats_for_group(group) for _, group in capacity_and_scada.groupby(["MONTH", "DUID"], sort=True)]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def merge_tables_for_plant_stats(
    timeseries_df,
    gen_max_cap,
    gen_region,
    scada,
    trading_load,
    dispatch_price,
    trading_price,
    region_summary,
):
    gen_max_cap = gen_max_cap.sort_values(["EFFECTIVEDATE", "DUID"])
    scada = scada.sort_values(["SETTLEMENTDATE", "DUID"])
    merged_data = pd.merge_asof(
        scada,
        gen_max_cap,
        left_on="SETTLEMENTDATE",
        right_on="EFFECTIVEDATE",
        by="DUID",
    )
    gen_region = gen_region.sort_values(["START_DATE", "DUID"])
    merged_data = merged_data.sort_values(["SETTLEMENTDATE", "DUID"])
    merged_data = pd.merge_asof(
        merged_data,
        gen_region,
        left_on="SETTLEMENTDATE",
        right_on="START_DATE",
        by="DUID",
    )
    merged_data = merged_data[~merged_data["REGIONID"].isnull()]
    merged_data = pd.merge(merged_data, trading_load, "left", on=["SETTLEMENTDATE", "DUID"])
    merged_data = pd.merge(merged_data, dispatch_price, "left", on=["SETTLEMENTDATE", "REGIONID"])
    merged_data = pd.merge(merged_data, trading_price, "left", on=["SETTLEMENTDATE", "REGIONID"])
    merged_data = pd.merge(merged_data, region_summary, "left", on=["SETTLEMENTDATE", "REGIONID"])
    merged_data = merged_data.loc[
        :,
        (
            "DUID",
            "EFFECTIVEDATE",
            "REGIONID",
            "SETTLEMENTDATE",
            "MAXCAPACITY",
            "SCADAVALUE",
            "TOTALCLEARED",
            "RRP_x",
            "RRP_y",
            "TOTALDEMAND",
        ),
    ]
    merged_data.columns = [
        "DUID",
        "DUDETAIL_EFFECTIVEDATE",
        "REGIONID",
        "SETTLEMENTDATE",
        "MAXCAPACITY",
        "SCADAVALUE",
        "TRADING_TOTALCLEARED",
        "DISPATCH_RRP",
        "TRADING_RRP",
        "TOTALDEMAND",
    ]
    return merged_data


def select_intervention_if_present(data, primary_key):
    data = data.sort_values(["INTERVENTION"])
    return data.groupby([col for col in primary_key if col != "INTERVENTION"], as_index=False).last()


def select_highest_version_number(data, primary_key):
    data = data.copy()
    data["VERSIONNO"] = pd.to_numeric(data["VERSIONNO"])
    data = data.sort_values(["VERSIONNO"])
    data["VERSIONNO"] = data["VERSIONNO"].astype(int).astype(str)
    group_columns = [col for col in primary_key if col != "VERSIONNO"]
    result = data.groupby(group_columns, as_index=False).last()
    sort_columns = [column for column in ("DUID", "EFFECTIVEDATE") if column in result.columns] or group_columns
    return result.sort_values(sort_columns).reset_index(drop=True)


def calc_trading_vwap_price(regional_demand, dispatch_price):
    demand_and_price = pd.merge(regional_demand, dispatch_price, "inner", on=["SETTLEMENTDATE", "REGIONID"])
    demand_and_price["COST"] = demand_and_price["RRP"] * demand_and_price["TOTALDEMAND"]
    demand_and_price = demand_and_price.set_index("SETTLEMENTDATE")
    demand_and_price = (
        demand_and_price.groupby("REGIONID")
        .resample("30min", label="right", closed="right")
        .aggregate({"COST": "sum", "TOTALDEMAND": "sum"})
    )
    demand_and_price["TRADING_VWAP"] = demand_and_price["COST"] / demand_and_price["TOTALDEMAND"]
    demand_and_price.reset_index(inplace=True)
    return demand_and_price.loc[:, ("SETTLEMENTDATE", "REGIONID", "TRADING_VWAP")]


def calc_trading_load(scada):
    trading_load = scada.copy().set_index("SETTLEMENTDATE")
    trading_load["SCADAVALUE"] = pd.to_numeric(trading_load["SCADAVALUE"])
    trading_load = (
        trading_load.groupby("DUID")
        .resample("30min", label="right", closed="right")
        .aggregate({"SCADAVALUE": "mean"})
    )
    trading_load.reset_index(inplace=True)
    trading_load.columns = ["DUID", "SETTLEMENTDATE", "TOTALCLEARED"]
    return trading_load


def calc_trading_price(dispatch_price):
    dispatch_price = dispatch_price.copy().set_index("SETTLEMENTDATE")
    trading_price = (
        dispatch_price.groupby("REGIONID")
        .resample("30min", label="right", closed="right")
        .aggregate({"RRP": "mean"})
    )
    trading_price.reset_index(inplace=True)
    return trading_price


def bid_stack_expression(prefix: str = "p") -> tuple[str, str, str]:
    availability = " + ".join(f"COALESCE({prefix}.bandavail{i}, 0)" for i in range(1, 11))
    weighted_price = " + ".join(
        f"COALESCE({prefix}.bandavail{i}, 0) * COALESCE(d.priceband{i}, 0)" for i in range(1, 11)
    )
    low_price_availability = " + ".join(
        f"CASE WHEN COALESCE(d.priceband{i}, 0) <= 0 THEN COALESCE({prefix}.bandavail{i}, 0) ELSE 0 END"
        for i in range(1, 11)
    )
    return availability, weighted_price, low_price_availability


def query_monthly_bid_stats(
    conn: sqlite3.Connection,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    groups: list[str] | None = None,
    bidtype: str = "ENERGY",
    limit: int = 200,
) -> sqlite3.Cursor:
    availability, weighted_price, low_price_availability = bid_stack_expression("p")
    where = ["p.bidtype = ?"]
    params: list[object] = [bidtype.upper()]
    if start_time is not None:
        where.append("p.interval_datetime > ?")
        params.append(start_time.strftime("%Y/%m/%d %H:%M:%S"))
    if end_time is not None:
        where.append("p.interval_datetime <= ?")
        params.append(end_time.strftime("%Y/%m/%d %H:%M:%S"))
    if groups:
        placeholders = ", ".join("?" for _ in groups)
        where.append(f"w.unit_group IN ({placeholders})")
        params.extend(group.lower() for group in groups)
    params.append(limit)
    where_sql = " AND ".join(where)

    return conn.execute(
        f"""
        SELECT
            substr(p.interval_datetime, 1, 7) AS month,
            COALESCE(w.unit_group, 'unclassified') AS unit_group,
            COALESCE(w.technology, '') AS technology,
            COALESCE(g.site_name, w.unit_name, '') AS site_name,
            g.expected_closure_year,
            p.duid,
            p.direction,
            COUNT(*) AS intervals,
            ROUND(AVG(p.maxavail), 3) AS avg_maxavail_mw,
            ROUND(AVG(({availability})), 3) AS avg_band_avail_mw,
            ROUND(AVG(({low_price_availability})), 3) AS avg_non_positive_avail_mw,
            ROUND(
                AVG(CASE WHEN ({availability}) > 0 THEN ({weighted_price}) / ({availability}) END),
                3
            ) AS avg_weighted_bid_price,
            ROUND(SUM(({availability})) / 12.0, 3) AS bid_volume_mwh
        FROM bid_per_offer p
        JOIN bid_day_offer d
          ON d.settlementdate = p.settlementdate
         AND d.duid = p.duid
         AND d.bidtype = p.bidtype
         AND d.direction = p.direction
        LEFT JOIN unit_watchlist w
          ON w.duid = p.duid
        LEFT JOIN generator_closure g
          ON g.duid = p.duid
        WHERE {where_sql}
        GROUP BY month, unit_group, technology, site_name, g.expected_closure_year, p.duid, p.direction
        ORDER BY month, unit_group, technology, p.duid, p.direction
        LIMIT ?
        """,
        params,
    )


def dispatch_price_effective_sql() -> str:
    return """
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


def create_analysis_views(conn: sqlite3.Connection) -> None:
    conn.execute("DROP VIEW IF EXISTS dispatch_price_effective")
    conn.execute(f"CREATE VIEW dispatch_price_effective AS {dispatch_price_effective_sql()}")
    conn.commit()
