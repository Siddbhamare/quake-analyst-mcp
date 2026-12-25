"""Queries an analyst would really write. All must pass the guard and give the same rows as without it."""

# fmt: off
SITES = "fct_site_quake_exposure"
WEEKS = "mart_weekly_supplier_exposure"

LEGIT = {
    "plain": "SELECT * FROM plants",
    "filter, order, limit": "SELECT name, annual_spend_usd_synthetic FROM suppliers WHERE annual_spend_usd_synthetic > 5000000 ORDER BY 2 DESC, 1 LIMIT 3",
    "semicolon and comment": "SELECT count(*) AS n FROM dim_earthquakes; -- how many rows?",
    "inner join": f"SELECT p.name, f.magnitude, f.distance_km FROM {SITES} f JOIN plants p ON p.plant_id = f.site_id WHERE f.site_type = 'plant'",
    "left join, coalesce": f"SELECT s.name, COALESCE(m.spend_exposed_usd_synthetic, 0) AS exposed FROM suppliers s LEFT JOIN {WEEKS} m USING (supplier_id)",
    "group by, having": "SELECT country, count(*) AS n, sum(annual_spend_usd_synthetic) AS spend FROM suppliers GROUP BY country HAVING sum(annual_spend_usd_synthetic) > 10000000 ORDER BY spend DESC",
    "group by all": f"SELECT site_type, max(magnitude), round(avg(distance_km), 6) FROM {SITES} GROUP BY ALL ORDER BY ALL",
    "cte": f"WITH big AS (SELECT * FROM {SITES} WHERE magnitude >= 5) SELECT site_type, count(DISTINCT event_id) AS quakes FROM big GROUP BY site_type",
    "chained ctes": f"WITH a AS (SELECT supplier_id, spend_exposed_usd_synthetic AS e FROM {WEEKS}), b AS (SELECT supplier_id, max(e) AS e FROM a GROUP BY 1) SELECT s.name, b.e FROM b JOIN suppliers s USING (supplier_id) ORDER BY 2 DESC",
    "cte with the name of its source": "WITH suppliers AS (SELECT * FROM suppliers WHERE country = 'JP') SELECT * FROM suppliers",
    "cte in mixed case": f"WITH Recent AS (SELECT * FROM {SITES}) SELECT count(*) FROM RECENT",
    "rank": f"SELECT supplier_id, rank() OVER (PARTITION BY week_start ORDER BY spend_exposed_usd_synthetic DESC) AS r FROM {WEEKS}",
    "lag, running sum": f"SELECT week_start, lag(min_distance_km) OVER (ORDER BY week_start, supplier_id) AS prev, sum(spend_exposed_usd_synthetic) OVER (ORDER BY week_start, supplier_id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running FROM {WEEKS}",
    "qualify": f"SELECT site_id, event_id, magnitude FROM {SITES} QUALIFY row_number() OVER (PARTITION BY site_type ORDER BY magnitude DESC, distance_km) = 1",
    "case": f"SELECT site_id, CASE WHEN magnitude >= 6 THEN 'severe' WHEN magnitude >= 5 THEN 'moderate' ELSE 'light' END AS band FROM {SITES}",
    "simple case": "SELECT CASE country WHEN 'JP' THEN 'Japan' ELSE country END AS c FROM plants",
    "date_trunc": "SELECT date_trunc('week', event_time_utc) AS wk, count(*) AS n FROM dim_earthquakes GROUP BY 1 ORDER BY 1",
    "interval": "SELECT count(*) FROM dim_earthquakes WHERE event_time_utc >= TIMESTAMP '2026-12-25 00:00:00' - INTERVAL 7 DAY",
    "interval as text": "SELECT count(*) FROM dim_earthquakes WHERE event_time_utc >= DATE '2026-12-25' - INTERVAL '7 days'",
    "date_diff": f"SELECT event_id, date_diff('day', event_time_utc, TIMESTAMP '2026-12-25 00:00:00') AS days_ago FROM {SITES}",
    "extract, date_part": "SELECT DISTINCT EXTRACT(dow FROM event_time_utc) AS dow, date_part('hour', event_time_utc) AS h, year(event_time_utc) AS y FROM dim_earthquakes",
    "strftime": "SELECT strftime(event_time_utc, '%Y-%m-%d') AS d, max(magnitude) FROM dim_earthquakes GROUP BY 1",
    "casts": f"SELECT event_time_utc::DATE AS d, CAST(magnitude AS DECIMAL(3, 1)) AS m, TRY_CAST(site_id AS INTEGER) AS n FROM {SITES}",
    "union all": "SELECT country, 'plant' AS kind FROM plants UNION ALL SELECT country, 'supplier' FROM suppliers ORDER BY 1, 2",
    "intersect, except": "SELECT country FROM plants INTERSECT SELECT country FROM suppliers EXCEPT SELECT 'MX'",
    "scalar subquery": "SELECT name, annual_spend_usd_synthetic / (SELECT sum(annual_spend_usd_synthetic) FROM suppliers) AS share FROM suppliers",
    "in subquery": f"SELECT name FROM suppliers WHERE supplier_id IN (SELECT site_id FROM {SITES} WHERE site_type = 'supplier')",
    "correlated exists": f"SELECT p.name FROM plants p WHERE EXISTS (SELECT 1 FROM {SITES} f WHERE f.site_id = p.plant_id AND f.magnitude > 6)",
    "derived table": f"SELECT avg(n) FROM (SELECT site_id, count(*) AS n FROM {SITES} GROUP BY site_id) AS t",
    "text functions": "SELECT upper(name), lower(country), length(name), substr(name, 1, 3), trim(name), split_part(name, ' ', 1), concat(country, '-', supplier_id), country || ':' || supplier_id FROM suppliers",
    "like, ilike, regex": "SELECT * FROM suppliers WHERE name ILIKE '%met%' OR name LIKE 'K%' OR regexp_matches(name, '^F')",
    "rounding": "SELECT round(avg(magnitude), 2), ceil(max(depth_km)), floor(min(depth_km)), abs(-1), greatest(1, 2), least(1, 2) FROM dim_earthquakes",
    "statistics": "SELECT median(magnitude), round(stddev(magnitude), 6), quantile_cont(depth_km, 0.9), round(corr(magnitude, depth_km), 6) FROM dim_earthquakes",
    "aggregate with a filter": "SELECT count(*) FILTER (WHERE magnitude > 5) AS strong, count(*) AS total FROM dim_earthquakes",
    "string_agg": "SELECT country, string_agg(name, ', ' ORDER BY name) AS names FROM suppliers GROUP BY country",
    "arg_max": "SELECT week_start, arg_max(event_id, magnitude) AS strongest FROM dim_earthquakes WHERE magnitude > 6.4 GROUP BY 1",
    "nullif, is null": "SELECT name, NULLIF(city, '') AS city FROM suppliers WHERE tier IS NULL OR tier IS NOT NULL AND NOT country IN ('US', 'CA')",
    "distinct, between": f"SELECT DISTINCT site_id FROM {SITES} WHERE distance_km BETWEEN 10 AND 100",
    "distinct on": f"SELECT DISTINCT ON (site_type) site_type, event_id, magnitude FROM {SITES} ORDER BY site_type, magnitude DESC, distance_km",
    "from first": "FROM plants SELECT name WHERE country = 'JP'",
    "in parentheses": "(SELECT name FROM plants ORDER BY 1 LIMIT 2)",
    "quoted names": 'SELECT "name" AS "Plant name" FROM "plants"',
    "upper case": "SELECT COUNT(*) FROM PLANTS",
    "null-safe comparison": "SELECT supplier_id FROM suppliers WHERE country IS DISTINCT FROM 'JP'",
    "any_value, bool_or": f"SELECT site_id, any_value(site_type), bool_or(magnitude > 6) AS had_m6 FROM {SITES} GROUP BY site_id",
    "share of the total": "SELECT name, round(100.0 * annual_spend_usd_synthetic / sum(annual_spend_usd_synthetic) OVER (), 1) AS pct FROM suppliers",
    "week over week": f"WITH w AS (SELECT week_start, sum(spend_exposed_usd_synthetic) AS spend FROM {WEEKS} GROUP BY 1) SELECT week_start, spend - lag(spend) OVER (ORDER BY week_start) AS change FROM w ORDER BY 1",
    "both kinds of site": f"SELECT f.site_type, COALESCE(p.name, s.name) AS site, max(f.magnitude), min(f.distance_km) FROM {SITES} f LEFT JOIN plants p ON f.site_type = 'plant' AND p.plant_id = f.site_id LEFT JOIN suppliers s ON f.site_type = 'supplier' AND s.supplier_id = f.site_id GROUP BY 1, 2",
    "exclude": "SELECT * EXCLUDE (latitude, longitude) FROM plants",
    "text that is not ASCII": "SELECT * FROM suppliers WHERE name <> '\u0160koda \u81ea\u52d5\u8eca'",
    "limit and offset": "SELECT * FROM dim_earthquakes ORDER BY event_time_utc, event_id LIMIT 2 OFFSET 2",
    "distance by hand": "SELECT name, 2 * 6371 * asin(sqrt(power(sin(radians(latitude - 35) / 2), 2) + cos(radians(35)) * cos(radians(latitude)) * power(sin(radians(longitude - 135) / 2), 2))) AS km FROM plants",
    "if, modulo, integer division": f"SELECT if(magnitude > 5, 1, 0) AS strong, 7 % 3, 7 // 2 FROM {SITES}",
}

# One call for every function on the allowlist, over fct_site_quake_exposure.
CALLS = """
count(*) | count_if(magnitude > 5) | sum(magnitude) | avg(magnitude) | min(magnitude) | max(magnitude) | median(magnitude)
quantile_cont(magnitude, 0.9) | mode(site_type) | stddev(magnitude) | variance(magnitude) | corr(magnitude, distance_km)
arg_max(site_id, distance_km) | arg_min(site_id, distance_km) | any_value(site_type) | bool_and(magnitude > 5) | bool_or(magnitude > 5)
string_agg(site_id, ',' ORDER BY site_id) | round(sum(magnitude), 1) | sum(magnitude) / count(*)
row_number() OVER (ORDER BY distance_km) | rank() OVER (ORDER BY magnitude) | dense_rank() OVER (ORDER BY magnitude)
percent_rank() OVER (ORDER BY magnitude) | ntile(2) OVER (ORDER BY distance_km)
lag(site_id) OVER (ORDER BY distance_km) | lead(site_id, 2, 'none') OVER (ORDER BY distance_km)
first_value(site_id) OVER (ORDER BY distance_km) | last_value(site_id IGNORE NULLS) OVER (ORDER BY distance_km)
round(magnitude, 1) | ceil(magnitude) | floor(magnitude) | trunc(magnitude) | abs(-magnitude) | sign(magnitude)
greatest(1, magnitude) | least(1, magnitude) | sqrt(magnitude) | power(magnitude, 2) | magnitude ^ 2 | ln(magnitude)
log10(magnitude) | exp(magnitude) | pi() | radians(distance_km) | degrees(magnitude) | sin(magnitude) | cos(magnitude)
asin(0.5) | acos(0.5) | atan2(1, 2) | coalesce(NULL, site_id) | nullif(site_type, 'plant') | upper(site_id) | lower(site_id)
length(site_id) | trim(site_id) | substr(site_id, 1, 1) | left(site_id, 1) | right(site_id, 1) | concat(site_id, '-', event_id)
split_part(site_id, '-', 1) | strpos(site_id, 'P') | starts_with(site_id, 'P') | ends_with(site_id, '1') | contains(site_id, 'P')
regexp_matches(site_id, '^P[A-Z]+-[0-9]+$') | date_trunc('month', event_time_utc) | date_trunc('week', event_time_utc::DATE)
date_diff('day', event_time_utc, TIMESTAMP '2026-12-25') | date_add(event_time_utc, INTERVAL 1 DAY)
event_time_utc::DATE + INTERVAL 1 MONTH | extract(dow FROM event_time_utc) | extract(year FROM event_time_utc)
date_part('hour', event_time_utc) | year(event_time_utc) | quarter(event_time_utc) | month(event_time_utc) | week(event_time_utc)
day(event_time_utc) | dayofweek(event_time_utc) | hour(event_time_utc) | dayname(event_time_utc) | monthname(event_time_utc)
last_day(event_time_utc) | strftime(event_time_utc, '%Y-%m') | (magnitude + 1) % 3 | mod(7 + 1, 3) | -(-magnitude) | - -magnitude
7 // 2 | 7 / 2 | NOT (magnitude > 5 OR distance_km > 5) AND TRUE
"""
CALLS = [call.strip() for line in CALLS.strip().splitlines() for call in line.split(" | ")]
