"""Chart endpoints for the crop sown registry dashboard.

Each endpoint returns a JSON array of row objects whose keys match what the
oan_dashboards components read. Read only from the cs_rpt_* reporting views;
see AGENTS.md for the rules.

  cs_rpt_crop_sown  one row per farmer-plot-season registration
  cs_rpt_sowing     one row per sowing line; area_sown_ha is the area to SUM
  cs_rpt_planning, cs_rpt_cultivation, cs_rpt_harvest
                    one row per active planning, cultivation and harvest line, with
                    the same filter columns as cs_rpt_sowing (hectares, quintals)
"""

import copy
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends

from app.api.dependencies import get_db_pool
from app.api.filters import ChartFilters, Where, build_where_clause
from app.core import geo

router = APIRouter()

Rows = list[dict[str, Any]]


async def fetch(pool: asyncpg.Pool, query: str, where: Where) -> Rows:
    async with pool.acquire() as conn:
        records = await conn.fetch(query, *where.values)
    return [dict(r) for r in records]


@router.get("/cropKpis", response_model=Rows)
async def get_crop_kpis(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    where = build_where_clause(filters)
    query = f"""
        SELECT
            COALESCE(SUM(area_sown_ha), 0)::float8                           AS total_area,
            COALESCE(SUM(area_sown_ha) FILTER (WHERE is_owned), 0)::float8   AS owned_area,
            COUNT(DISTINCT farmer_key)::bigint                               AS farmers,
            COUNT(DISTINCT crop_sown_id)::bigint                             AS registrations,
            COUNT(DISTINCT commodity)::bigint                                AS crop_types,
            COUNT(DISTINCT COALESCE(woreda_code, woreda_name))::bigint       AS woredas_reporting,
            -- Lines with nothing sown yet say nothing about plot size.
            COALESCE(AVG(NULLIF(area_sown_ha, 0)), 0)::float8                AS avg_plot_size
        FROM cs_rpt_sowing
        {where.sql}
    """
    return await fetch(pool, query, where)


@router.get("/cropAreaByCrop", response_model=Rows)
async def get_area_by_crop(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    where = build_where_clause(filters, extra=("commodity IS NOT NULL",))
    query = f"""
        SELECT
            MAX(commodity_name)                          AS crop,
            commodity                                    AS crop_code,
            COALESCE(SUM(area_sown_ha), 0)::float8       AS area,
            COUNT(DISTINCT farmer_key)::bigint           AS farmers
        FROM cs_rpt_sowing
        {where.sql}
        GROUP BY commodity
        ORDER BY area DESC, crop_code
    """
    return await fetch(pool, query, where)


async def area_by_geo_level(pool: asyncpg.Pool, filters: ChartFilters, level: str) -> Rows:
    """Hectares sown per administrative unit at dashboard level `level`.

    The map reads its value from `farmers` whatever the measure is, so the
    hectares are returned under that key and the farmer count as
    `farmer_count`. `<level>_code` is the P-code map boundaries are keyed on.
    `level` comes from the fixed handlers below, never from the request.
    """
    where = build_where_clause(filters)
    name, code = geo.name_column(level), geo.code_column(level)
    query = f"""
        SELECT
            COALESCE(MAX({name}), 'Unknown')                 AS {level},
            COALESCE({code}, 'Unknown')                      AS {level}_code,
            ROUND(COALESCE(SUM(area_sown_ha), 0), 2)::float8 AS farmers,
            COUNT(DISTINCT farmer_key)::bigint               AS farmer_count
        FROM cs_rpt_sowing
        {where.sql}
        GROUP BY {code}, CASE WHEN {code} IS NULL THEN {name} END
        ORDER BY farmers DESC, {level}_code
    """
    return await fetch(pool, query, where)


@router.get("/cropAreaByRegion", response_model=Rows)
async def get_area_by_region(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await area_by_geo_level(pool, filters, "region")


@router.get("/cropAreaByZone", response_model=Rows)
async def get_area_by_zone(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await area_by_geo_level(pool, filters, "zone")


@router.get("/cropAreaByWoreda", response_model=Rows)
async def get_area_by_woreda(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await area_by_geo_level(pool, filters, "woreda")


@router.get("/cropAreaByKebele", response_model=Rows)
async def get_area_by_kebele(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await area_by_geo_level(pool, filters, "kebele")


@router.get("/cropTopWoredas", response_model=Rows)
async def get_top_woredas(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    where = build_where_clause(filters, extra=("(woreda_code IS NOT NULL OR woreda_name IS NOT NULL)",))
    query = f"""
        SELECT
            MAX(woreda_name)                             AS woreda,
            COALESCE(woreda_code, 'Unknown')             AS woreda_code,
            COALESCE(SUM(area_sown_ha), 0)::float8       AS area,
            COUNT(DISTINCT farmer_key)::bigint           AS farmers
        FROM cs_rpt_sowing
        {where.sql}
        GROUP BY woreda_code, CASE WHEN woreda_code IS NULL THEN woreda_name END
        HAVING COALESCE(SUM(area_sown_ha), 0) > 0
        ORDER BY area DESC, woreda_code
        LIMIT 8
    """
    return await fetch(pool, query, where)


@router.get("/cropLandTenureSplit", response_model=Rows)
async def get_land_tenure_split(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # Ownership is the plot's, taken from its cultivation record; a sowing line
    # without one yet is reported as UNKNOWN.
    where = build_where_clause(filters)
    query = f"""
        SELECT
            COALESCE(MAX(ownership_type_name), 'Unknown')  AS ownership_type,
            COALESCE(ownership_type, 'UNKNOWN')            AS ownership_type_code,
            COUNT(*)::bigint                               AS parcels,
            COALESCE(SUM(area_sown_ha), 0)::float8         AS area
        FROM cs_rpt_sowing
        {where.sql}
        GROUP BY ownership_type
        ORDER BY parcels DESC, ownership_type_code
    """
    return await fetch(pool, query, where)


@router.get("/cropBySeason", response_model=Rows)
async def get_crop_by_season(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    where = build_where_clause(filters)
    query = f"""
        SELECT
            COALESCE(MAX(season_name), 'Unknown')        AS season,
            COALESCE(season, 'UNKNOWN')                  AS season_code,
            COALESCE(SUM(area_sown_ha), 0)::float8       AS area,
            COUNT(DISTINCT farmer_key)::bigint           AS farmers
        FROM cs_rpt_sowing
        {where.sql}
        GROUP BY season
        ORDER BY area DESC, season_code
    """
    return await fetch(pool, query, where)


@router.get("/cropTrendByMonth", response_model=Rows)
async def get_trend_by_month(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # By sowing date; a line not sown yet falls back to its registration date.
    where = build_where_clause(filters, extra=("recorded_on IS NOT NULL",))
    query = f"""
        SELECT
            TO_CHAR(DATE_TRUNC('month', recorded_on), 'YYYY-MM')              AS period,
            COUNT(DISTINCT farmer_key)::bigint                                AS farmers,
            COALESCE(SUM(area_sown_ha), 0)::float8                            AS total_area,
            COALESCE(SUM(area_sown_ha) FILTER (WHERE is_owned), 0)::float8    AS owned_area
        FROM cs_rpt_sowing
        {where.sql}
        GROUP BY 1
        ORDER BY 1
    """
    return await fetch(pool, query, where)


async def registrations_by(
    pool: asyncpg.Pool, filters: ChartFilters, column: str, key: str, default_active: bool = True
) -> Rows:
    """Registrations per value of a crop_sown column. `column` and `key` are fixed literals."""
    where = build_where_clause(filters, view="crop_sown", default_active=default_active)
    query = f"""
        SELECT COALESCE({column}, 'UNKNOWN') AS {key}, COUNT(*)::bigint AS registrations
        FROM cs_rpt_crop_sown
        {where.sql}
        GROUP BY 1
        ORDER BY registrations DESC, 1
    """
    return await fetch(pool, query, where)


@router.get("/cropByStatus", response_model=Rows)
async def get_crop_by_status(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # Approval-workflow status (APPROVAL_STATUS_DRAFT .. APPROVAL_STATUS_APPROVED).
    return await registrations_by(pool, filters, "status", "status")


@router.get("/cropByLifecycleStage", response_model=Rows)
async def get_crop_by_lifecycle_stage(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # PENDING_PLANNING, PLANNING_APPROVED, ..., HARVESTING_APPROVED.
    return await registrations_by(pool, filters, "lifecycle_stage", "lifecycle_stage")


@router.get("/cropByRecordState", response_model=Rows)
async def get_crop_by_record_state(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # A breakdown by status must see every status, so no ACTIVE default here.
    return await registrations_by(pool, filters, "record_status", "record_state", default_active=False)


# Each measure of the planned-vs-actual charts: view, its area column, the name it is given below.
AREA_SOURCES = (
    ("cs_rpt_planning", "planned_area_ha", "planned"),
    ("cs_rpt_sowing", "area_sown_ha", "sown"),
    ("cs_rpt_cultivation", "actual_crop_area_ha", "cultivated"),
    ("cs_rpt_harvest", "area_harvested_ha", "harvested"),
)


async def planned_vs_actual(
    pool: asyncpg.Pool, filters: ChartFilters, inner: str, outer: str, group: str, extra: tuple[str, ...] = ()
) -> Rows:
    """Hectares planned, sown, cultivated and harvested, per `group`.

    The four views carry the same filter columns, so one WHERE clause serves
    them all. `inner` names the grouping columns of every line, `outer` is what
    is selected per group. All three are fixed literals from the handlers below.
    """
    # The planning, cultivation and harvest views hold active lines only, so a recordState that
    # sowing alone could honour would mix states: the chart counts active lines throughout.
    active = copy.copy(filters)
    active.recordState = None
    where = build_where_clause(active, extra=extra)
    lines = " UNION ALL ".join(
        f"SELECT {inner}, "
        + ", ".join(f"{column} AS {name}" if name == own else f"NULL::numeric AS {name}" for _, _, name in AREA_SOURCES)
        + f" FROM {view} {where.sql}"
        for view, column, own in AREA_SOURCES
    )
    query = f"""
        SELECT
            {outer},
            COALESCE(SUM(planned), 0)::float8        AS planned_area,
            COALESCE(SUM(sown), 0)::float8           AS sown_area,
            COALESCE(SUM(cultivated), 0)::float8     AS cultivated_area,
            COALESCE(SUM(harvested), 0)::float8      AS harvested_area
        FROM ({lines}) AS lines
        GROUP BY {group}
        ORDER BY planned_area DESC, {group}
    """
    return await fetch(pool, query, where)


@router.get("/cropPlannedVsActual", response_model=Rows)
async def get_planned_vs_actual(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await planned_vs_actual(
        pool,
        filters,
        inner="commodity AS crop_code, commodity_name AS crop",
        outer="MAX(crop) AS crop, crop_code",
        group="crop_code",
        extra=("commodity IS NOT NULL",),
    )


@router.get("/cropPlannedVsActualByYear", response_model=Rows)
async def get_planned_vs_actual_by_year(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await planned_vs_actual(
        pool,
        filters,
        inner="COALESCE(crop_year, 'Unknown') AS crop_year",
        outer="crop_year",
        group="crop_year",
    )


async def planned_vs_actual_by_geo_level(pool: asyncpg.Pool, filters: ChartFilters, level: str) -> Rows:
    """Planned vs actual per administrative unit; `level` comes from the fixed handlers below."""
    name, code = geo.name_column(level), geo.code_column(level)
    return await planned_vs_actual(
        pool,
        filters,
        inner=f"{name} AS {level}, {code} AS {level}_code",
        outer=f"COALESCE(MAX({level}), 'Unknown') AS {level}, COALESCE({level}_code, 'Unknown') AS {level}_code",
        group=f"{level}_code, CASE WHEN {level}_code IS NULL THEN {level} END",
    )


@router.get("/cropPlannedVsActualByRegion", response_model=Rows)
async def get_planned_vs_actual_by_region(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await planned_vs_actual_by_geo_level(pool, filters, "region")


@router.get("/cropPlannedVsActualByZone", response_model=Rows)
async def get_planned_vs_actual_by_zone(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await planned_vs_actual_by_geo_level(pool, filters, "zone")


@router.get("/cropPlannedVsActualByWoreda", response_model=Rows)
async def get_planned_vs_actual_by_woreda(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await planned_vs_actual_by_geo_level(pool, filters, "woreda")


@router.get("/cropPlannedVsActualByKebele", response_model=Rows)
async def get_planned_vs_actual_by_kebele(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    return await planned_vs_actual_by_geo_level(pool, filters, "kebele")


@router.get("/cropProductivity", response_model=Rows)
async def get_productivity(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # Quintals per hectare. Only lines with an area and a quantity count, so a line missing one does
    # not skew the ratio of sums; the area is above 0 there, so the division cannot fail.
    where = build_where_clause(
        filters, extra=("commodity IS NOT NULL", "area_harvested_ha > 0", "qty_harvested_qtl IS NOT NULL")
    )
    query = f"""
        SELECT
            MAX(commodity_name)                                                    AS crop,
            commodity                                                              AS crop_code,
            SUM(qty_harvested_qtl)::float8                                         AS qty_harvested,
            SUM(area_harvested_ha)::float8                                         AS area_harvested,
            ROUND(SUM(qty_harvested_qtl) / NULLIF(SUM(area_harvested_ha), 0), 2)::float8 AS yield_per_ha
        FROM cs_rpt_harvest
        {where.sql}
        GROUP BY commodity
        ORDER BY yield_per_ha DESC, crop_code
    """
    return await fetch(pool, query, where)


@router.get("/cropForecast", response_model=Rows)
async def get_forecast(filters: ChartFilters = Depends(), pool: asyncpg.Pool = Depends(get_db_pool)):
    # Forecast production (quintals) from the planning lines, against what the harvest lines hold so far.
    where = build_where_clause(filters, extra=("commodity IS NOT NULL",))
    query = f"""
        SELECT
            MAX(crop)                                    AS crop,
            crop_code,
            COALESCE(SUM(planned_area), 0)::float8       AS planned_area,
            COALESCE(SUM(forecast), 0)::float8           AS forecast_production,
            COALESCE(SUM(harvested), 0)::float8          AS harvested_quantity
        FROM (
            SELECT commodity AS crop_code, commodity_name AS crop, planned_area_ha AS planned_area,
                   forecast_production_qtl AS forecast, NULL::numeric AS harvested
            FROM cs_rpt_planning {where.sql}
            UNION ALL
            SELECT commodity, commodity_name, NULL::numeric, NULL::numeric, qty_harvested_qtl
            FROM cs_rpt_harvest {where.sql}
        ) AS lines
        GROUP BY crop_code
        ORDER BY forecast_production DESC, crop_code
    """
    return await fetch(pool, query, where)
