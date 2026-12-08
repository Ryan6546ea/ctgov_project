import argparse
from collections import defaultdict
from functools import lru_cache
from getpass import getpass
from graphlib import TopologicalSorter
import os
from pathlib import Path
import re
import sys

import mysql.connector

from parse_study import Row, parse_study


DEFAULT_DATA = Path(__file__).resolve().parents[1] / "data" / "studies"
FILENAME = re.compile(r"(NCT[0-9]{8})(?:_snapshot_[0-9]+)?\.json")


def data_files(folder):
    files = {}
    for path in folder.iterdir():
        if path.suffix.lower() != ".json":
            continue
        match = FILENAME.fullmatch(path.name)
        if not path.is_file() or match is None:
            raise ValueError(f"Unexpected study file: {path.name}")
        nct_id = match[1]
        if nct_id in files:
            raise ValueError(f"Duplicate JSON file for {nct_id}")
        files[nct_id] = path
    if not files:
        raise ValueError(f"No study JSON files found in {folder}")
    return files


def quoted(name):
    return "`" + name.replace("`", "``") + "`"


def database_layout(cursor):
    cursor.execute("SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
                   "WHERE TABLE_SCHEMA = DATABASE() AND EXTRA LIKE '%auto_increment%'")
    generated = dict(cursor.fetchall())
    cursor.execute("SELECT TABLE_NAME, REFERENCED_TABLE_NAME "
                   "FROM information_schema.KEY_COLUMN_USAGE "
                   "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL")
    graph = TopologicalSorter()
    for child, parent in cursor.fetchall():
        graph.add(child, parent)
    table_order = tuple(graph.static_order())
    next_id = {}
    for table, column in generated.items():
        cursor.execute(f"SELECT COALESCE(MAX({quoted(column)}), 0) + 1 FROM {quoted(table)}")
        next_id[table] = int(cursor.fetchone()[0])
    return table_order, generated, next_id


@lru_cache(maxsize=128)
def insert_statement(table, columns):
    names = ", ".join(quoted(column) for column in columns)
    parameters = ", ".join(["%s"] * len(columns))
    return f"INSERT INTO {quoted(table)} ({names}) VALUES ({parameters})"


def insert_study(cursor, study, table_order, generated, next_id):
    identifiers = {}
    records = defaultdict(list)
    columns = {}
    for row in study.rows:
        values = {key: identifiers[value] if isinstance(value, Row) else value
                  for key, value in row.values.items()}
        if row.table in generated:
            row_id = next_id[row.table]
            identifiers[row] = row_id
            values[generated[row.table]] = row_id
            next_id[row.table] += 1
        if row.table not in columns:
            columns[row.table] = tuple(values)
        records[row.table].append(tuple(values[name] for name in columns[row.table]))
    for table in table_order:
        batch = records.pop(table, None)
        if batch:
            statement = insert_statement(table, columns[table])
            for start in range(0, len(batch), 100):
                cursor.executemany(statement, batch[start:start + 100])
    if records:
        raise ValueError(f"Tables missing from the schema: {', '.join(sorted(records))}")


def load(connection, files):
    with connection.cursor(buffered=True) as cursor:
        cursor.execute("SELECT GET_LOCK(CONCAT(DATABASE(), '.load_studies'), 0)")
        if cursor.fetchone()[0] != 1:
            raise RuntimeError("Another loader is already using this database.")
        cursor.execute("SELECT nct_id FROM study")
        committed = {row[0] for row in cursor}
        if extra := committed - files.keys():
            raise ValueError(f"The target contains studies outside this release, including {min(extra)}.")
        pending = sorted(files.keys() - committed)
        print(f"{len(pending)} studies to load; {len(committed)} already committed.", flush=True)
        if pending:
            table_order, generated, next_id = database_layout(cursor)
        for index, nct_id in enumerate(pending, start=1):
            try:
                study = parse_study(files[nct_id].read_bytes())
                if study.nct_id != nct_id:
                    raise ValueError(f"JSON contains {study.nct_id} but filename identifies {nct_id}")
                connection.start_transaction()
                insert_study(cursor, study, table_order, generated, next_id)
                connection.commit()
            except BaseException:
                try:
                    connection.rollback()
                except Exception:
                    pass
                print(f"Stopped at {nct_id}. Rerun with the same JSON files to resume.", file=sys.stderr)
                raise
            if index % 1000 == 0:
                print(f"Committed {index} / {len(pending)}", flush=True)
        print(f"Committed {len(pending)} studies.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=13327)
    parser.add_argument("--user", default="root")
    parser.add_argument("--database", default="ctgov_project")
    args = parser.parse_args()
    try:
        files = data_files(args.data)
        password = os.environ.get("CTGOV_MYSQL_PASSWORD")
        if password is None:
            password = getpass(f"MySQL password for {args.user}@{args.host}: ")
        with mysql.connector.connect(host=args.host, port=args.port, user=args.user,
                                    password=password, database=args.database, charset="utf8mb4",
                                    autocommit=True, sql_mode="STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION") as connection:
            load(connection, files)
    except (OSError, ValueError, KeyError, RuntimeError, mysql.connector.Error) as error:
        parser.exit(1, f"Load failed: {error}\n")


if __name__ == "__main__":
    main()
