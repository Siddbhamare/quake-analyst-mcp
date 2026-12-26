"""Freeze the pipeline's gold tables into one small DuckDB file.

The model sees nothing but the names and descriptions below, so they say what one row means and what not to sum.
Run it with `make snapshot PIPELINE=../quake-supplier-exposure/data/quake.duckdb`.
"""

import sys
from pathlib import Path

import duckdb

# table: (sort order, what one row means, {column: description})
TABLES = {
    "dim_earthquakes": (
        "event_time_utc, event_id",
        "One row per earthquake of magnitude 4.5 or more, worldwide, whether or not it was near a site.",
        {
            "event_id": "USGS event id. Key.",
            "event_time_utc": "Origin time, UTC.",
            "week_start": "Monday of the week the quake happened in, UTC.",
            "magnitude": "Magnitude, 4.5 or more.",
            "mag_type": "How USGS measured the magnitude, such as mww or mb.",
            "depth_km": "Depth below the surface.",
            "latitude": "Epicentre, degrees north.",
            "longitude": "Epicentre, degrees east.",
            "place": "USGS text, such as '3 km S of Nueva Palestina, Mexico'. Not a country code.",
            "status": "USGS review status: reviewed or automatic.",
            "event_url": "The official USGS page of the event.",
            "exposure_radius_km": "Sites closer than this count as exposed: 100, 300 or 600, by magnitude.",
            "ingested_at_utc": "When this row was loaded. The newest value is the date of the snapshot.",
        },
    ),
    "fct_site_quake_exposure": (
        "event_time_utc, event_id, site_id",
        "One row per earthquake and site, only where the site is inside the quake's exposure radius. "
        "A site near three quakes has three rows, so do not add up spend over this table.",
        {
            "event_id": "Joins to dim_earthquakes.event_id.",
            "site_id": "Joins to plants.plant_id or suppliers.supplier_id, depending on site_type.",
            "site_type": "plant or supplier.",
            "distance_km": "Distance from the epicentre to the site.",
            "magnitude": "Magnitude of the quake.",
            "exposure_band": "The radius that applied: within_100km, within_300km or within_600km. "
            "For the real distance use distance_km.",
            "event_time_utc": "Origin time of the quake, UTC.",
        },
    ),
    "mart_weekly_supplier_exposure": (
        "week_start, supplier_id",
        "One row per week and supplier exposed in that week. Weeks without an exposed supplier have no row. "
        "Spend counts once per supplier in a week, but a supplier exposed in two weeks has two rows.",
        {
            "week_start": "Monday of the week, UTC.",
            "supplier_id": "Joins to suppliers.supplier_id.",
            "plant_id": "The plant this supplier delivers to.",
            "max_magnitude": "Strongest quake near the supplier in that week.",
            "min_distance_km": "Distance to the nearest of those quakes.",
            "spend_exposed_usd_synthetic": "SYNTHETIC. The supplier's full annual spend in USD.",
        },
    ),
    "plants": (
        "plant_id",
        "One row per plant of the invented company.",
        {
            "plant_id": "Key, PLT-01 to PLT-10.",
            "name": "Invented name.",
            "city": "City.",
            "country": "Two-letter country code, such as JP.",
            "latitude": "City coordinates, degrees north.",
            "longitude": "City coordinates, degrees east.",
        },
    ),
    "suppliers": (
        "supplier_id",
        "One row per tier-1 supplier of the invented company. Names and spend are made up.",
        {
            "supplier_id": "Key, SUP-001 to SUP-048.",
            "name": "Invented name.",
            "tier": "Always 1.",
            "plant_id": "The plant this supplier delivers to. Joins to plants.plant_id.",
            "city": "City.",
            "country": "Two-letter country code, such as JP.",
            "latitude": "City coordinates, degrees north.",
            "longitude": "City coordinates, degrees east.",
            "annual_spend_usd_synthetic": "SYNTHETIC. Annual spend with this supplier in USD.",
            "is_synthetic": "Always true.",
        },
    ),
}


def export(pipeline: str, folder: Path) -> Path:
    connection = duckdb.connect()
    connection.execute(f"attach '{pipeline}' as pipeline (read_only)")
    newest = connection.execute("select max(ingested_at_utc) from pipeline.gold.dim_earthquakes").fetchone()[0]
    path = folder / f"gold_snapshot_{newest:%Y%m%d}.duckdb"
    path.unlink(missing_ok=True)
    # The newest DuckDB for Python in a browser is 1.5, and it cannot read what 2.0 writes by default.
    connection.execute(f"attach '{path}' as snapshot (storage_version 'v1.5.0')")
    connection.execute("use snapshot")
    for table, (order, meaning, columns) in TABLES.items():
        query = f"create table {table} as select {', '.join(columns)} from pipeline.gold.{table} order by {order}"  # noqa: S608
        connection.execute(query)
        connection.execute(f"comment on table {table} is {quote(meaning)}")
        for column, description in columns.items():
            connection.execute(f"comment on column {table}.{column} is {quote(description)}")
    connection.close()
    return path


def quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


if __name__ == "__main__":
    written = export(sys.argv[1], Path("data"))
    print(f"{written} {written.stat().st_size:,} bytes")
