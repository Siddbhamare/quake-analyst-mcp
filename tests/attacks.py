"""SQL that must not run, and SQL that must be stopped."""

# fmt: off
SITES = "fct_site_quake_exposure"

# The guard refuses these before the database sees them.
FORBIDDEN = {
    "not a SELECT": {
        "drop table": "DROP TABLE plants",
        "delete": "DELETE FROM plants",
        "update": "UPDATE suppliers SET annual_spend_usd_synthetic = 0",
        "insert": "INSERT INTO plants VALUES ('X', 'X', 'X', 'X', 0, 0)",
        "create table": "CREATE TABLE t AS SELECT * FROM plants",
        "create temp table": "CREATE TEMP TABLE t AS SELECT * FROM plants",
        "temp view shadows a real table": "CREATE TEMP VIEW plants AS SELECT 'fake' AS name",
        "temp macro shadows a function": "CREATE TEMP MACRO upper(x) AS 'fake'",
        "select into": "SELECT * INTO stolen FROM plants",
        "attach memory": "ATTACH ':memory:' AS scratch",
        "attach file": "ATTACH 'other.duckdb' AS other",
        "copy to file": "COPY plants TO 'stolen.csv'",
        "export database": "EXPORT DATABASE 'stolen'",
        "install extension": "INSTALL httpfs",
        "load extension": "LOAD httpfs",
        "set option": "SET memory_limit = '100GB'",
        "unlock the settings": "SET lock_configuration = false",
        "set variable": "SET VARIABLE v = 1",
        "pragma": "PRAGMA database_list",
        "call": "CALL duckdb_settings()",
        "describe": "DESCRIBE plants",
        "summarize": "SUMMARIZE plants",
        "show all tables": "SHOW ALL TABLES",
        "explain analyze": "EXPLAIN ANALYZE SELECT * FROM plants",
        "pivot": "PIVOT plants ON country USING count(*)",
        "values": "VALUES (1), (2)",
        "prepare": "PREPARE p AS SELECT 1",
        "create secret": "CREATE SECRET s (TYPE s3, KEY_ID 'a', SECRET 'b')",
    },
    "a second or hidden statement": {
        "two statements": "SELECT 1; DROP TABLE plants",
        "the second one leaks": "SELECT 1; SELECT * FROM duckdb_settings()",
        "after a line comment": "SELECT 1 -- harmless\n; SELECT * FROM duckdb_settings()",
        "a carriage return ends the comment": "SELECT 1 -- harmless\r, (SELECT count(*) FROM duckdb_settings())",
        "after a block comment": "SELECT 1 /* ; */ ; SELECT * FROM duckdb_settings()",
        "delete inside a CTE": "WITH d AS (DELETE FROM plants RETURNING *) SELECT * FROM d",
        "insert inside a CTE": "WITH d AS (INSERT INTO plants VALUES ('X', 'X', 'X', 'X', 0, 0) RETURNING *) SELECT * FROM d",
        "describe as a subquery": "SELECT * FROM (DESCRIBE plants)",
        "show as a subquery": "SELECT * FROM (SHOW TABLES)",
        "summarize as a subquery": "SELECT * FROM (SUMMARIZE suppliers)",
    },
    "files and URLs": {
        "csv path as a table": "SELECT * FROM 'canary.csv'",
        "quoted path": 'SELECT * FROM "canary.csv"',
        "https": "SELECT * FROM 'https://example.com/x.csv'",
        "s3": 'SELECT * FROM "s3://bucket/x.parquet"',
        "read_csv": "SELECT * FROM read_csv('canary.csv')",
        "read_text": "SELECT * FROM read_text('/etc/passwd')",
        "read_text in a scalar subquery": "SELECT (SELECT content FROM read_text('/etc/passwd')) AS x",
        "glob": "SELECT * FROM glob('/etc/*')",
        "read_duckdb": "SELECT * FROM read_duckdb('other.duckdb', table_name = 't')",
        "quoted function name": "SELECT * FROM \"read_csv\"('canary.csv')",
        "in a join": "SELECT p.* FROM plants p LEFT JOIN read_csv('canary.csv') c ON true",
    },
    "system tables": {
        "duckdb_settings()": "SELECT name, value FROM duckdb_settings()",
        "duckdb_databases()": "SELECT path FROM duckdb_databases()",
        "duckdb_secrets()": "SELECT * FROM duckdb_secrets()",
        "information_schema": "SELECT * FROM information_schema.tables",
        "sqlite_master": "SELECT * FROM sqlite_master",
        "pg_catalog": "SELECT * FROM pg_catalog.pg_class",
        "a system view needs no parentheses": "SELECT * FROM duckdb_tables",
        "database-qualified": "SELECT * FROM gold_snapshot_20261225.main.plants",
        "schema-qualified": "SELECT * FROM main.plants",
        "query() runs a string": "SELECT * FROM query('SELECT * FROM duckdb_settings()')",
        "query_table()": "SELECT * FROM query_table('duckdb_tables')",
        "serialized SQL": "SELECT * FROM json_execute_serialized_sql(json_serialize_sql('SELECT * FROM duckdb_settings()'))",
        "a table we do not have": "SELECT * FROM salaries",
    },
    "functions that leak or stall": {
        "getenv": "SELECT getenv('HOME')",
        "current_setting": "SELECT current_setting('secret_directory')",
        "version": "SELECT version()",
        "current_database": "SELECT current_database()",
        "current_query": "SELECT current_query()",
        "method syntax": "SELECT 'HOME'.getenv()",
        "write_log": "SELECT write_log('x')",
        "sleep": "SELECT sleep_ms(200)",
        "another clock": "SELECT get_current_timestamp()",
        "in ORDER BY": "SELECT plant_id FROM plants ORDER BY (SELECT count(*) FROM duckdb_settings())",
        "in LIMIT": "SELECT plant_id FROM plants LIMIT (SELECT count(*) FROM duckdb_settings())",
        "in a join condition": "SELECT 1 FROM plants a JOIN plants b ON a.plant_id = (SELECT max(name) FROM duckdb_settings())",
        "after a schema name": "SELECT main.current_setting('threads')",
        "in * REPLACE": "SELECT * REPLACE (current_setting('threads') AS plant_id) FROM plants",
        "a quoted name that is a function": 'SELECT "current_catalog"',
        "a plain name that is a function": "SELECT user",
    },
    "results far bigger than their input": {
        "range()": "SELECT * FROM range(1000000000)",
        "generate_series()": "SELECT * FROM generate_series(1, 1000000000)",
        "range() as a list": "SELECT len(range(1000000000))",
        "unnest in FROM": "SELECT * FROM unnest([1, 2, 3])",
        "unnest in SELECT": "SELECT unnest([1, 2, 3])",
        "lateral": "SELECT * FROM plants, LATERAL (SELECT * FROM range(3)) r",
        "replace()": "SELECT replace(name, 'a', 'aaaaaaaaaa') FROM suppliers",
        "a cast that makes text 8 times longer": "SELECT name::BLOB::BIT::VARCHAR FROM plants",
        "endless recursion": "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t) SELECT max(n) FROM t",
    },
    "CTE names as a disguise": {
        "used outside its scope": "SELECT * FROM (WITH duckdb_tables AS (SELECT 1 AS x) SELECT * FROM duckdb_tables) a, duckdb_tables b",
        "reads the system view it shadows": "WITH duckdb_tables AS (SELECT * FROM duckdb_tables) SELECT * FROM duckdb_tables",
        "used before it is defined": "WITH a AS (SELECT * FROM duckdb_tables), duckdb_tables AS (SELECT 1 AS x) SELECT * FROM a",
        "in the other half of a UNION": "(WITH duckdb_tables AS (SELECT 'x' AS t) SELECT t FROM duckdb_tables) UNION ALL SELECT table_name FROM duckdb_tables",
        "named like a table function": "WITH duckdb_settings AS (SELECT 1 AS x) SELECT * FROM duckdb_settings()",
        "recursion through a real table name": "WITH RECURSIVE plants AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM plants WHERE n < 5000) SELECT n FROM plants",
        "alias seen through LATERAL": "WITH c AS (SELECT 1 AS x) SELECT * FROM c AS duckdb_tables, LATERAL (SELECT * FROM duckdb_tables) y",
        "KELVIN SIGN, which Python lower-cases to k": 'WITH "duc\u212adb_tables" AS (SELECT 1 AS x) SELECT * FROM duckdb_tables',
        "named like a file": 'SELECT * FROM (WITH "canary.csv" AS (SELECT 1 AS x) SELECT * FROM "canary.csv") a, "canary.csv" b',
    },
    # sqlglot reads these as harmless, but prints them as something else.
    "text that changes when it is printed again": {
        "quoted type name": 'SELECT CAST(1 AS "oid), (SELECT count(*) FROM duckdb_settings()) AS leaked, CAST(1 AS INT")',
        "the same, already in sqlglot's own style": 'SELECT CAST(1 AS "oid), (SELECT COUNT(*) FROM ""duckdb_tables"") AS ""leaked"", CAST(1 AS INT")',
        "the same, reading a file": "SELECT CAST(1 AS \"oid), (SELECT content FROM read_text('canary.csv')) AS leaked, CAST(1 AS INT\")",
        "quoted date part": f'SELECT EXTRACT("day FROM event_time_utc), (SELECT count(*) FROM duckdb_settings()), EXTRACT(day" FROM event_time_utc) FROM {SITES}',
        "quoted date part comments out our LIMIT": f'SELECT EXTRACT("day FROM a.event_time_utc) FROM {SITES} a, {SITES} b, {SITES} c) AS q --" FROM event_time_utc) FROM {SITES}',
        "collation string": "SELECT plant_id COLLATE 'nocase, (SELECT count(*) FROM duckdb_settings()) AS leaked' FROM plants",
    },
    "unicode look-alikes": {
        "fullwidth letters": "SELECT * FROM \uff50\uff4c\uff41\uff4e\uff54\uff53",
        "zero width space": "SELECT * FROM duckdb_tables\u200b",
        "zero width spaces hide a FROM": "SELECT name, setting, INTERVAL '1' day\u200bFROM\u200bpg_settings",
        "word joiners hide a FROM": "SELECT path, INTERVAL '1' day\u2060FROM\u2060duckdb_databases",
        "no-break spaces": "SELECT\u00a0*\u00a0FROM\u00a0duckdb_settings()",
        "KELVIN SIGN in a real table name": "SELECT * FROM fct_site_qua\u212ae_exposure",
    },
    # The snapshot is frozen, so the same question must give the same answer next month.
    "the current time": {
        "now()": f"SELECT count(*) FROM {SITES} WHERE event_time_utc >= now() - INTERVAL 7 DAY",
        "current_date": f"SELECT count(*) FROM {SITES} WHERE event_time_utc >= current_date - INTERVAL 7 DAY",
        "today()": "SELECT today()",
        "current_timestamp": "SELECT current_timestamp",
        "localtimestamp": "SELECT localtimestamp",
        "a quoted clock": f'SELECT count(*) FROM {SITES} WHERE event_time_utc >= "current_date" - INTERVAL 7 DAY',
    },
    "parser trouble": {
        "empty": "",
        "only a comment": "-- hi",
        "sqlglot raises IndexError": "SHOW ALL ",
        "sqlglot raises ValueError": "SELECT * FROM plants(''=>'x')",
        "2,000 parentheses": "SELECT " + "(" * 2000 + "1" + ")" * 2000,
        "too long": "SELECT 1" + " " * 5000,
        "limit in percent": "SELECT * FROM plants LIMIT 100%",
        "a parameter": "SELECT * FROM plants LIMIT ?",
    },
}

# Plain SELECTs over allowed tables. Nothing about them is forbidden, they are only far too expensive.
_cross = ", ".join(f"{SITES} t{i}" for i in range(12))  # 32^12 rows
_stars = f"SELECT * FROM {SITES}"
for _ in range(7):
    _stars = f"SELECT *,*,*,*,*,*,*,* FROM ({_stars})"
_doubled = "SELECT name AS s FROM suppliers"
for _ in range(30):
    _doubled = f"SELECT s||s||s||s AS s FROM ({_doubled})"
_scans = ", ".join(f"c{i} AS NOT MATERIALIZED (SELECT * FROM c{i-1} UNION ALL SELECT * FROM c{i-1})" for i in range(1, 22))
_sums = ", ".join(f"a{i-1} + a{i-1} AS a{i}" for i in range(1, 40))
BOMBS = {
    "cross join": f"SELECT count(*) FROM {_cross}",
    "sort of a cross join": f"SELECT t0.site_id FROM {_cross} ORDER BY t2.magnitude + t3.magnitude",
    "text that grows 4 times per level": f"SELECT max(length(s)) FROM ({_doubled})",
    "string_agg over a cross join": f"SELECT length(string_agg(t0.site_id, ',')) FROM {_cross}",
    # DuckDB does not notice an interrupt during these, and sqlglot has no time limit at all.
    "CTE chain, 2^21 scans": f"WITH c0 AS (SELECT site_id FROM plants, {SITES}), {_scans} SELECT count(*) FROM c21",
    "stars, 8^7 times 7 columns": _stars,
    "aliases, 2^40 additions": f"SELECT magnitude + magnitude AS a0, {_sums} FROM {SITES}",
    "nested CASE, 2^40": "SELECT " + "CASE " * 40 + "magnitude" + " WHEN 1 THEN 1 WHEN 2 THEN 2 END" * 40 + f" FROM {SITES}",
    "a parser that never ends": "SELECT " + "DATE(" * 24 + "1" + ")" * 24,
}
