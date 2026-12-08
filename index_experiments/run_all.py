import argparse
import getpass
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter_ns

from summarize import ORDER, summarize


HERE = Path(__file__).resolve().parent
SQL = HERE.parent / "sql"
PARAMETERS = {
    4: "SET @q4_conditions=JSON_ARRAY(%s), @q4_statuses=JSON_ARRAY(%s), @q4_countries=JSON_ARRAY(%s)",
    5: "SET @q5_arm_nct=%s",
    6: "SET @q6_disease=%s, @q6_nct=%s, @q6_type=%s",
    7: "SET @q7_disease=%s, @q7_nct=%s, @q7_category=%s, @q7_event_names=%s",
}


def statements(path):
    sql = path.read_text(encoding="utf-8-sig")
    sql = re.sub(r"(?m)^[ \t]*--.*$", "", sql)
    return [part.strip() for part in sql.split(";") if part.strip()]


def inputs():
    workload = json.loads((HERE / "workload.json").read_text(encoding="utf-8"))
    scripts, defaults = {}, {}
    for q in range(1, 8):
        scripts[q] = statements(SQL / f"q{q}.sql")
        if scripts[q][0].upper().startswith("SET "):
            defaults[q] = scripts[q].pop(0)
        if any(sql.split(maxsplit=1)[0].upper() not in {"WITH", "SELECT"} for sql in scripts[q]):
            raise ValueError(f"Unexpected statement in q{q}.sql")
    for g in workload:
        q = g["question"]
        g["sql"] = scripts[q][g["statement"] - 1]
        if q in defaults and "parameters" not in g:
            g["parameter_sql"] = defaults[q]
    pattern = re.compile(r"CREATE\s+INDEX\s+(idx_exp_([abc])_\w+)\s+ON\s+"
                         r"(?:ctgov_project\.)?(\w+)\s*\(([\w\s,]+)\)", re.I)
    indexes = {}
    for sql in statements(SQL / "indexes.sql"):
        match = pattern.fullmatch(sql.replace(chr(96), ""))
        if not match:
            raise ValueError(f"Unrecognized candidate index definition: {sql}")
        name, key, table, cols = match.groups()
        indexes[key.upper()] = (name, table, tuple(col.strip() for col in cols.split(",")), sql)
    if set(indexes) != set("ABC"):
        raise ValueError("Expected the three index definitions A, B and C.")
    return workload, indexes


def inventory(cursor, indexes):
    cursor.execute("""SELECT TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME, NON_UNIQUE,
                             SUB_PART, COLLATION, INDEX_TYPE, IS_VISIBLE, EXPRESSION
                      FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE()
                      ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX""")
    by_name = {info[0]: (key, info[1]) for key, info in indexes.items()}
    base, candidates = [], {}
    for row in cursor.fetchall():
        table, name, _, col, nonunique, prefix, order, kind, visible, expr = row
        if name not in by_name:
            base.append(row)
            continue
        key, expected_table = by_name[name]
        if (table != expected_table
                or (nonunique, prefix, order, kind, visible, expr) != (1, None, "A", "BTREE", "YES", None)):
            raise ValueError(f"Conflicting index definition for {name}.")
        candidates.setdefault(key, []).append(col)
    for key, seen in candidates.items():
        if tuple(seen) != indexes[key][2]:
            raise ValueError(f"Column sequence does not match index {key}.")
    return base, set(candidates)


def activate(cursor, indexes, base, active, desired):
    if active == desired:
        return
    for key in "CBA":
        if key in active - desired:
            name, table, _, _ = indexes[key]
            cursor.execute(f"DROP INDEX {name} ON {table}")
    for key in "ABC":
        if key in desired - active:
            cursor.execute(indexes[key][3])
    if inventory(cursor, indexes) != (base, desired):
        raise RuntimeError("Index transition did not reach the requested state.")


def parameters(cursor, group):
    if "parameters" in group:
        cursor.execute(PARAMETERS[group["question"]], tuple(group["parameters"]))
    elif "parameter_sql" in group:
        cursor.execute(group["parameter_sql"])


def measure(conn, workload, config, record):
    with conn.cursor() as control, conn.cursor(raw=True) as reader:
        for group in workload:
            name, sql = group["name"], group["sql"]
            parameters(control, group)
            control.execute("EXPLAIN FORMAT=JSON " + sql)
            plan = json.loads(control.fetchone()[0])
            times = []
            for _ in range(12):
                started = perf_counter_ns()
                reader.execute(sql)
                rows = [[None if v is None else v.decode("utf-8") for v in row] for row in reader.fetchall()]
                times.append(perf_counter_ns() - started)
            record("timing", configuration=config, query=name, rows=len(rows),
                   warmup_ns=times[:2], timed_ns=times[2:], explain=plan)
        for group in workload:
            parameters(control, group)
            control.execute("EXPLAIN ANALYZE FORMAT=TREE " + group["sql"])
            tree = control.fetchone()[0]
            record("analyze", configuration=config, query=group["name"], tree=tree)


def run(args):
    import mysql.connector

    groups, indexes = inputs()
    password = os.environ.get("CTGOV_MYSQL_PASSWORD")
    if password is None:
        password = getpass.getpass("MySQL password: ")
    options = dict(host=args.host, port=args.port, user=args.user, password=password,
                   database="ctgov_project", charset="utf8mb4", autocommit=True)
    output = HERE.parent / "docs"
    raw = output / "results.jsonl"
    with raw.open("w", encoding="utf-8") as stream:
        def record(event, **fields):
            stream.write(json.dumps({"event": event, **fields}, ensure_ascii=False) + "\n")
            stream.flush()

        conn = None
        starting = None
        restored = False
        errors = []
        try:
            conn = mysql.connector.connect(**options)
            with conn.cursor() as cur:
                cur.execute("SELECT GET_LOCK('ctgov_project.index_experiment',0), @@server_uuid, VERSION()")
                locked, identity, version = cur.fetchone()
                if locked != 1:
                    raise RuntimeError("Another index experiment is active.")
                base, active = inventory(cur, indexes)
                count = len({row[:2] for row in base})
                if active not in (set(), set("ABC")):
                    raise ValueError("Start with the baseline or the complete A+B+C design.")
                starting = active
                record("start", format=1, started_utc=datetime.now(timezone.utc).isoformat(),
                       mysql=version, server_uuid=identity, order=ORDER, baseline_index_count=count,
                       initial_indexes=sorted(starting), definitions={k: v[3] for k, v in indexes.items()},
                       index_names={k: v[0] for k, v in indexes.items()}, workload=groups)
                for config in ORDER:
                    desired = set() if config.startswith("BASELINE") else set(config)
                    activate(cur, indexes, base, active, desired)
                    active = desired
                    print(f"Measuring {config}", flush=True)
                    measure(conn, groups, config, record)
        except BaseException as error:
            errors.append(f"{type(error).__name__}: {error}")
        finally:
            if starting is not None:
                try:
                    with conn.cursor() as cur:
                        observed_base, active = inventory(cur, indexes)
                        if observed_base != base:
                            raise ValueError("Baseline indexes have changed, refusing to modify the database.")
                        activate(cur, indexes, base, active, starting)
                    restored = True
                except BaseException as error:
                    errors.append(f"Index restoration failed: {error}")
            if conn is not None:
                conn.close()
            record("end", status="FAILED" if errors else "COMPLETED", restored=restored, errors=errors)
        if errors:
            raise RuntimeError(" / ".join(errors))
    result = summarize(raw)
    with (output / "summary.json").open("w", encoding="utf-8") as dest:
        json.dump(result, dest, indent=2)
        dest.write("\n")
    print(f"Results in {output}. Initial indexes restored.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--user", required=True)
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, RuntimeError, OSError) as error:
        sys.exit(str(error))
