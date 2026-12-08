import re
import sys
sys.dont_write_bytecode = True
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import mysql.connector

DB_NAME = "ctgov_project"
ROOT = Path(__file__).resolve().parents[1]


QUOTED = r"""'(?:''|\\.|[^'\\])*'|"(?:""|\\.|[^"\\])*"|`(?:``|[^`])*`|/\*[!+].*?\*/"""
TOKENS = re.compile(
    QUOTED + r"|(?P<comment>--(?=\s|$)[^\r\n]*|\#[^\r\n]*|/\*.*?\*/)|@?[\w$]+|\s+|.",
    re.DOTALL,
)


def first_keyword(sql):
    for token in TOKENS.finditer(sql):
        if token.lastgroup != "comment" and not token[0].isspace():
            return token[0].upper()
    return ""


@lru_cache
def statements(question):
    source = (ROOT / "sql" / f"q{question}.sql").read_text(encoding="utf-8-sig")
    reads = []
    parts = []
    for token in TOKENS.finditer(source + "\n;"):
        if token[0] == ";":
            sql = "".join(parts).strip()
            if first_keyword(sql) in ("WITH", "SELECT"):
                reads.append(sql)
            parts.clear()
        else:
            parts.append(" " if token.lastgroup == "comment" else token[0])
    return reads


def find_token(sql, word, depth):
    word = word.casefold()
    level = 0
    for token in TOKENS.finditer(sql):
        value = token[0]
        if value == ")":
            level -= 1
        if level == depth and value.casefold() == word:
            return token
        if value == "(":
            level += 1
    raise RuntimeError(f"Could not locate {word!r} in the project query.")


def prepend_ctes(prefix, sql):
    if not prefix:
        return sql
    opening = re.match(r"WITH\b\s*", sql, re.IGNORECASE)
    if opening:
        return prefix.rstrip() + ", " + sql[opening.end():]
    return prefix.rstrip() + "\n" + sql


def replace_code(sql, pattern, replacement):
    return re.sub(QUOTED + "|(?P<target>" + pattern + ")",
                  lambda m: replacement(m[0]) if m.lastgroup == "target" else m[0],
                  sql, flags=re.DOTALL)


def vns_sections():
    sql = statements(1)[1]
    start = find_token(sql, "condition_counts", depth=0).start()
    return sql[:start].rstrip().removesuffix(",").rstrip(), sql[start:]


def vns_cte():
    return vns_sections()[0]


def query(connection, sql, params=()):
    if first_keyword(sql) not in ("SELECT", "WITH", "SHOW"):
        raise ValueError("Only read-only application queries are allowed.")
    with connection.cursor(dictionary=True, buffered=True) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()

def connect(user, password, *, host="127.0.0.1", port=13327):
    connection = mysql.connector.connect(
        host=host, port=port, database=DB_NAME, user=user, password=password,
        charset="utf8mb4", collation="utf8mb4_0900_bin", autocommit=False,
        connection_timeout=10, read_timeout=60, write_timeout=60,
        allow_local_infile=False, ssl_disabled=False, use_pure=False,
        init_command="SET SESSION TRANSACTION READ ONLY",
    )
    try:
        connection.start_transaction(consistent_snapshot=True, isolation_level="REPEATABLE READ", readonly=True)
        return connection
    except BaseException:
        connection.close()
        raise

@contextmanager
def session(factory):
    connection = factory()
    try:
        yield connection
    finally:
        try:
            connection.rollback()
        finally:
            connection.close()
