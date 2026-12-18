import pytest

# What every planned-vs-actual row measures, in hectares.
AREAS = ("planned_area", "sown_area", "cultivated_area", "harvested_area")

# The keys each oan_dashboards component reads. A chart whose keys drift from
# these renders empty in the UI without any error, so pin them here.
CONTRACT = {
    "cropKpis": {
        "total_area",
        "owned_area",
        "farmers",
        "registrations",
        "crop_types",
        "woredas_reporting",
        "avg_plot_size",
    },
    "cropAreaByCrop": {"crop", "crop_code", "area", "farmers"},
    "cropAreaByRegion": {"region", "region_code", "farmers", "farmer_count"},
    "cropAreaByZone": {"zone", "zone_code", "farmers", "farmer_count"},
    "cropAreaByWoreda": {"woreda", "woreda_code", "farmers", "farmer_count"},
    "cropAreaByKebele": {"kebele", "kebele_code", "farmers", "farmer_count"},
    "cropTopWoredas": {"woreda", "woreda_code", "area", "farmers"},
    "cropLandTenureSplit": {"ownership_type", "ownership_type_code", "parcels", "area"},
    "cropBySeason": {"season", "season_code", "area", "farmers"},
    "cropTrendByMonth": {"period", "farmers", "total_area", "owned_area"},
    "cropByStatus": {"status", "registrations"},
    "cropByLifecycleStage": {"lifecycle_stage", "registrations"},
    "cropByRecordState": {"record_state", "registrations"},
    "cropPlannedVsActual": {"crop", "crop_code", *AREAS},
    "cropPlannedVsActualByYear": {"crop_year", *AREAS},
    "cropPlannedVsActualByRegion": {"region", "region_code", *AREAS},
    "cropPlannedVsActualByZone": {"zone", "zone_code", *AREAS},
    "cropPlannedVsActualByWoreda": {"woreda", "woreda_code", *AREAS},
    "cropPlannedVsActualByKebele": {"kebele", "kebele_code", *AREAS},
    "cropProductivity": {"crop", "crop_code", "qty_harvested", "area_harvested", "yield_per_ha"},
    "cropForecast": {"crop", "crop_code", "planned_area", "forecast_production", "harvested_quantity"},
}

ALL_FILTERS = {
    "region": "ET04",
    "zone": "ET0407",
    "woreda": "ET040706",
    "kebele": "ET040706888019",
    "recordState": "ACTIVE",
    "status": "APPROVED",
    "season": "MEHER",
    "cropYear": "2026",
    "commodity": "WHEAT",
}


async def get(client, chart, **params):
    response = await client.get(f"/api/v1/charts/{chart}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("chart", sorted(CONTRACT))
async def test_contract_without_filters(client, chart):
    rows = await get(client, chart)
    assert rows, f"{chart} returned no rows"
    for row in rows:
        assert set(row) == CONTRACT[chart]


@pytest.mark.parametrize("chart", sorted(CONTRACT))
async def test_every_filter_at_once(client, chart):
    rows = await get(client, chart, **ALL_FILTERS)
    for row in rows:
        assert set(row) == CONTRACT[chart]


async def test_kpis_count_active_lines_of_active_registrations(client):
    [kpis] = await get(client, "cropKpis")
    # s5 is retired and s6 belongs to a retired registration; f1 has two plots.
    assert kpis == {
        "total_area": pytest.approx(7.0),
        "owned_area": pytest.approx(3.5),
        "farmers": 3,
        "registrations": 4,
        "crop_types": 4,
        "woredas_reporting": 3,
        "avg_plot_size": pytest.approx(1.75),
    }


@pytest.mark.parametrize("region", ["ET04", "region-ET04", "REGION_ET04"])
async def test_geography_accepts_any_code_form(client, region):
    [kpis] = await get(client, "cropKpis", region=region)
    assert (kpis["total_area"], kpis["registrations"]) == (pytest.approx(4.0), 2)


@pytest.mark.parametrize("commodity", ["CROP_COMMODITY_WHEAT", "WHEAT", "wheat"])
async def test_commodity_filter(client, commodity):
    [kpis] = await get(client, "cropKpis", commodity=commodity)
    assert (kpis["total_area"], kpis["crop_types"]) == (pytest.approx(5.0), 1)


async def test_commodity_filter_on_registrations(client):
    rows = await get(client, "cropByStatus", commodity="WHEAT")
    assert {r["status"]: r["registrations"] for r in rows} == {
        "APPROVAL_STATUS_APPROVED": 1,
        "APPROVAL_STATUS_SUBMITTED": 1,
    }


@pytest.mark.parametrize("season", ["CROP_SEASON_BELG", "BELG", "belg"])
async def test_season_filter(client, season):
    [kpis] = await get(client, "cropKpis", season=season)
    assert (kpis["total_area"], kpis["registrations"]) == (pytest.approx(1.5), 1)


async def test_status_filter(client):
    [kpis] = await get(client, "cropKpis", status="DRAFT")
    assert (kpis["total_area"], kpis["registrations"]) == (pytest.approx(1.5), 2)


async def test_crop_year_filter(client):
    [kpis] = await get(client, "cropKpis", cropYear="2025")
    assert (kpis["total_area"], kpis["registrations"], kpis["avg_plot_size"]) == (0, 1, 0)


async def test_area_by_crop(client):
    rows = await get(client, "cropAreaByCrop")
    assert [(r["crop"], r["area"], r["farmers"]) for r in rows] == [
        ("Wheat", pytest.approx(5.0), 2),
        ("Maize", pytest.approx(1.5), 1),
        ("Teff", pytest.approx(0.5), 1),
        ("Sorghum", 0, 1),
    ]


async def test_area_by_region_puts_hectares_under_farmers(client):
    rows = await get(client, "cropAreaByRegion")
    assert [(r["region"], r["region_code"], r["farmers"], r["farmer_count"]) for r in rows] == [
        ("Oromia", "ET04", pytest.approx(4.0), 1),
        ("Afar", "ET02", pytest.approx(3.0), 1),
        ("Unknown", "Unknown", 0, 1),
    ]


async def test_top_woredas(client):
    rows = await get(client, "cropTopWoredas")
    assert [(r["woreda"], r["area"]) for r in rows] == [
        ("Afdera", pytest.approx(3.0)),
        ("Ada'a", pytest.approx(2.5)),
        ("Adama", pytest.approx(1.5)),
    ]


async def test_tenure_reports_unknown_ownership(client):
    rows = await get(client, "cropLandTenureSplit")
    assert [(r["ownership_type"], r["parcels"], r["area"]) for r in rows] == [
        ("Owner", 2, pytest.approx(3.5)),
        ("Unknown", 2, pytest.approx(3.0)),
        ("Tenant", 1, pytest.approx(0.5)),
    ]


async def test_by_season(client):
    rows = await get(client, "cropBySeason")
    assert [(r["season"], r["area"], r["farmers"]) for r in rows] == [
        ("Meher", pytest.approx(5.5), 3),
        ("Belg", pytest.approx(1.5), 1),
    ]


async def test_trend_by_month(client):
    rows = await get(client, "cropTrendByMonth")
    assert rows == [
        {"period": "2026-04", "farmers": 1, "total_area": pytest.approx(1.5), "owned_area": pytest.approx(1.5)},
        {"period": "2026-06", "farmers": 2, "total_area": pytest.approx(2.5), "owned_area": pytest.approx(2.0)},
        {"period": "2026-07", "farmers": 1, "total_area": pytest.approx(3.0), "owned_area": 0},
    ]


async def test_status_breakdown(client):
    rows = await get(client, "cropByStatus")
    assert {r["status"]: r["registrations"] for r in rows} == {
        "APPROVAL_STATUS_DRAFT": 2,
        "APPROVAL_STATUS_APPROVED": 1,
        "APPROVAL_STATUS_SUBMITTED": 1,
    }


async def test_lifecycle_breakdown(client):
    rows = await get(client, "cropByLifecycleStage")
    assert {r["lifecycle_stage"]: r["registrations"] for r in rows} == {
        "SOWING_APPROVED": 2,
        "PENDING_PLANNING": 1,
        "DRAFT": 1,
    }


async def test_record_state_breakdown_sees_every_status(client):
    rows = await get(client, "cropByRecordState")
    assert {r["record_state"]: r["registrations"] for r in rows} == {"ACTIVE": 4, "INACTIVE": 1}


def areas(row):
    return tuple(row[k] for k in AREAS)


async def test_planned_vs_actual_by_crop(client):
    rows = await get(client, "cropPlannedVsActual")
    # p5, s6, h6 belong to a retired registration; s5 is a retired line. A crop sown with nothing planned is kept.
    assert [(r["crop"], r["crop_code"], *areas(r)) for r in rows] == [
        ("Wheat", "CROP_COMMODITY_WHEAT", *map(pytest.approx, (7.0, 5.0, 4.5, 5.0))),
        ("Maize", "CROP_COMMODITY_MAIZE", *map(pytest.approx, (2.0, 1.5, 0, 0))),
        ("Teff", "CROP_COMMODITY_TEFF", *map(pytest.approx, (1.0, 0.5, 0.5, 0.5))),
        ("Sorghum", "CROP_COMMODITY_SORGHUM", 0, 0, 0, 0),
    ]


async def test_planned_vs_actual_by_year(client):
    rows = await get(client, "cropPlannedVsActualByYear")
    assert [(r["crop_year"], *areas(r)) for r in rows] == [
        ("2026", *map(pytest.approx, (10.0, 7.0, 5.0, 5.5))),
        ("2025", 0, 0, 0, 0),
    ]


async def test_planned_vs_actual_by_region_reports_a_missing_address_as_unknown(client):
    rows = await get(client, "cropPlannedVsActualByRegion")
    assert [(r["region"], r["region_code"], *areas(r)) for r in rows] == [
        ("Oromia", "ET04", *map(pytest.approx, (6.0, 4.0, 2.5, 2.5))),
        ("Afar", "ET02", *map(pytest.approx, (4.0, 3.0, 2.5, 3.0))),
        ("Unknown", "Unknown", 0, 0, 0, 0),
    ]


async def test_planned_vs_actual_honours_the_filters(client):
    rows = await get(client, "cropPlannedVsActual", commodity="teff", region="ET04")
    assert [(r["crop"], *areas(r)) for r in rows] == [("Teff", *map(pytest.approx, (1.0, 0.5, 0.5, 0.5)))]
    rows = await get(client, "cropPlannedVsActualByYear", cropYear="2025")
    assert [(r["crop_year"], *areas(r)) for r in rows] == [("2025", 0, 0, 0, 0)]


async def test_productivity_is_quantity_over_area_for_lines_with_both(client):
    rows = await get(client, "cropProductivity")
    # h4 has no area, h5 no quantity, h6 is on a retired registration.
    assert [(r["crop"], r["qty_harvested"], r["area_harvested"], r["yield_per_ha"]) for r in rows] == [
        ("Teff", pytest.approx(6.0), pytest.approx(0.5), pytest.approx(12.0)),
        ("Wheat", pytest.approx(42.0), pytest.approx(4.0), pytest.approx(10.5)),
    ]


async def test_forecast_against_harvested_so_far(client):
    rows = await get(client, "cropForecast")
    # p4 has no expected yield, so it forecasts nothing; h4's quantity counts as harvested though it has no area.
    assert [(r["crop"], r["planned_area"], r["forecast_production"], r["harvested_quantity"]) for r in rows] == [
        ("Wheat", pytest.approx(7.0), pytest.approx(80.0), pytest.approx(47.0)),
        ("Teff", pytest.approx(1.0), pytest.approx(8.0), pytest.approx(6.0)),
        ("Maize", pytest.approx(2.0), 0, 0),
    ]


@pytest.mark.parametrize(
    "chart", ["cropPlannedVsActual", "cropPlannedVsActualByRegion", "cropProductivity", "cropForecast"]
)
async def test_no_matching_data_is_an_empty_list(client, chart):
    assert await get(client, chart, cropYear="1999") == []


@pytest.mark.parametrize("chart", ["cropProductivity", "cropForecast"])
async def test_lines_that_are_not_active_are_not_reported(client, chart):
    assert await get(client, chart, recordState="INACTIVE") == []


async def test_planned_vs_actual_counts_active_lines_whatever_the_record_state(client):
    assert await get(client, "cropPlannedVsActual", recordState="INACTIVE") == await get(client, "cropPlannedVsActual")


async def test_unknown_chart_is_404(client):
    response = await client.get("/api/v1/charts/farmerKpis")
    assert response.status_code == 404


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
