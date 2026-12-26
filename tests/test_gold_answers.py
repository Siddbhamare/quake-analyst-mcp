"""Every expected answer, worked out a second time in plain Python.

It starts from the raw coordinates and magnitudes and uses another distance formula, so it shares no code with
the gold SQL, the dbt models or the exposure tables. If both agree, a mistake would have to be made twice.
"""

import math
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import duckdb
import pytest
import yaml

from eval.compare import same_rows

QUESTIONS = yaml.safe_load(Path("eval/questions.yaml").read_text())["questions"]


def read(table):
    with duckdb.connect("data/gold_snapshot_20261225.duckdb", read_only=True) as connection:
        cursor = connection.execute(f"from {table}")
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def km(a, b):
    """Angle between two unit vectors. The pipeline uses the haversine formula."""

    def vector(p):
        lat, lon = math.radians(p["latitude"]), math.radians(p["longitude"])
        return math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)

    return 6371.0088 * math.acos(sum(x * y for x, y in zip(vector(a), vector(b), strict=True)))


def monday(moment):
    return moment.date() - timedelta(days=moment.weekday())


@pytest.fixture(scope="module")
def answers():
    quakes, plants, suppliers = read("dim_earthquakes"), read("plants"), read("suppliers")
    names = {p["plant_id"]: p["name"] for p in plants}

    near = []  # (quake, site, distance)
    for quake in quakes:
        radius = 600 if quake["magnitude"] >= 6.5 else 300 if quake["magnitude"] >= 5.5 else 100
        near += [(quake, site, d) for site in plants + suppliers if (d := km(quake, site)) <= radius]
    near_plant = [(q, s, d) for q, s, d in near if "supplier_id" not in s]
    near_supplier = [(q, s, d) for q, s, d in near if "supplier_id" in s]

    exposed = {s["supplier_id"]: s for _, s, _ in near_supplier}.values()
    by_week = defaultdict(dict)  # Monday: {supplier: nearest distance}
    for quake, site, distance in near_supplier:
        week = by_week[monday(quake["event_time_utc"])]
        week[site["name"]] = min(distance, week.get(site["name"], math.inf))
    spend = {s["name"]: s["annual_spend_usd_synthetic"] for s in suppliers}
    weekly_spend = {str(week): sum(spend[name] for name in sites) for week, sites in by_week.items()}
    quakes_by_week = Counter(monday(q["event_time_utc"]) for q in quakes)
    weeks_exposed = Counter(name for sites in by_week.values() for name in sites)
    spend_by_plant = Counter()
    for supplier in exposed:
        spend_by_plant[names[supplier["plant_id"]]] += supplier["annual_spend_usd_synthetic"]

    strongest = max(quakes, key=lambda q: q["magnitude"])
    nearest = min(near_plant, key=lambda pair: pair[2])
    sites_hit = Counter(q["event_id"] for q, _, _ in near).most_common(1)[0]
    return {
        "q01": [[len({q["event_id"] for q in quakes})]],
        "q02": [[strongest["magnitude"], strongest["place"]]],
        "q03": [[sum(q["magnitude"] >= 6 for q in quakes)]],
        "q04": [[sum(q["depth_km"] > 300 for q in quakes)]],
        "q05": quakes_by_week.most_common(1),
        "q06": Counter({s["name"]: spend[s["name"]] for s in exposed}).most_common(5),
        "q07": [[nearest[1]["name"], round(nearest[2], 1)]],
        "q08": [[sum(spend[s["name"]] for s in exposed if s["country"] in ("JP", "US"))]],
        "q09": [[len({q["event_id"] for q, _, d in near_plant if q["magnitude"] >= 6 and d <= 300})]],
        "q10": [[weekly_spend["2026-11-02"] - weekly_spend["2026-10-26"]]],
        "q11": [
            [n, round(d, 1)] for week, sites in by_week.items() if str(week) == "2026-12-21" for n, d in sites.items()
        ],
        "q12": [[len(exposed)]],
        "q13": [[n, weeks] for n, weeks in weeks_exposed.items() if weeks == max(weeks_exposed.values())],
        "q14": [[len(set(quakes_by_week) - set(by_week))]],
        "q15": [[round(100 * sum(spend[s["name"]] for s in exposed) / sum(spend.values()), 1)]],
        "q16": [[c] for c in {s["country"] for s in suppliers} - {p["country"] for p in plants}],
        "q17": spend_by_plant.most_common(1),
        "q18": [[n] for n in {s["name"] for q, s, _ in near_plant if q["depth_km"] > 100}],
        "q19": [[next(q["place"] for q in quakes if q["event_id"] == sites_hit[0]), sites_hit[1]]],
        "q20": [[round(sum(q["magnitude"] for q in quakes) / len(quakes), 2)]],
    }


@pytest.mark.parametrize("item", QUESTIONS, ids=lambda item: item["id"])
def test_expected_rows_match_an_independent_calculation(answers, item):
    assert same_rows(answers[item["id"]], item["expected"])


def test_every_question_is_covered(answers):
    assert [item["id"] for item in QUESTIONS] == list(answers) == [f"q{n:02}" for n in range(1, 21)]
