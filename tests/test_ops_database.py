from __future__ import annotations

import datetime
from decimal import Decimal

import pytest

from codingagent.app.ops.database import (
    DbSession,
    _display,
    quote_ident,
    statement_kind,
)
from codingagent.app.ops.store import ConnectionProfile


class FakeCursor:
    def __init__(self, conn: "FakeConn"):
        self.conn = conn
        self.description = None
        self.rowcount = 0
        self._rows: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.executed.append((sql, params))
        rows, description, rowcount = self.conn.responder(sql, params)
        self._rows = rows
        self.description = description
        self.rowcount = rowcount

    def fetchall(self):
        return self._rows

    def fetchmany(self, n):
        return self._rows[:n]


class FakeConn:
    def __init__(self, responder):
        self.responder = responder
        self.executed: list[tuple] = []
        self.selected: list[str] = []
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def select_db(self, name):
        self.selected.append(name)

    def close(self):
        self.closed = True


def make_session(kind: str, responder) -> DbSession:
    profile = ConnectionProfile(id="t", kind=kind, name="db", database="app")
    session = DbSession(profile)
    conn = FakeConn(responder)
    session._connect_raw = lambda database: conn
    session.connect()
    return session


def test_mysql_browse_and_query() -> None:
    def responder(sql, params):
        if sql == "SHOW DATABASES":
            return [("app",), ("mysql",)], [("Database",)], 2
        if sql == "SHOW TABLES":
            return [("users",)], [("Tables_in_app",)], 1
        if sql.startswith("SHOW COLUMNS"):
            return [("id", "int", "NO", "PRI", None, "")], None, 1
        if sql == "SELECT 1":
            return [(1,)], [("1",)], 1
        return [], None, 3

    session = make_session("mysql", responder)
    assert session.databases() == ["app", "mysql"]
    assert session.tables() == ["users"]
    cols = session.columns("users")
    assert cols[0] == {"name": "id", "type": "int", "nullable": False, "key": "PRI"}
    result = session.query("SELECT 1")
    assert result["columns"] == ["1"] and result["rows"] == [["1"]]
    result = session.query("UPDATE users SET x=1", allow_write=True)
    assert result["columns"] == [] and result["rowcount"] == 3
    session.switch_database("other")
    assert session.database == "other"
    session.close()
    assert not session.connected


def test_query_truncation() -> None:
    def responder(sql, params):
        return [(i,) for i in range(10)], [("n",)], 10

    session = make_session("mysql", responder)
    result = session.query("SELECT n FROM t", limit=5)
    assert result["truncated"] and len(result["rows"]) == 5
    session.close()


def test_postgres_switch_reconnects() -> None:
    def responder(sql, params):
        if "pg_database" in sql:
            return [("app",), ("postgres",)], None, 2
        if "pg_tables" in sql:
            return [("t1",)], None, 1
        if "information_schema" in sql:
            assert params == ("t1",)
            return [("id", "integer", "NO")], None, 1
        return [], None, 0

    profile = ConnectionProfile(id="t", kind="postgres", name="pg", database="app")
    session = DbSession(profile)
    conns: list[FakeConn] = []

    def connect_raw(database):
        conn = FakeConn(responder)
        conns.append(conn)
        return conn

    session._connect_raw = connect_raw
    session.connect()
    assert session.databases() == ["app", "postgres"]
    assert session.tables() == ["t1"]
    assert session.columns("t1")[0]["type"] == "integer"
    session.switch_database("postgres")
    assert len(conns) == 2 and conns[0].closed
    assert session.database == "postgres"
    session.close()


def test_display_and_quoting() -> None:
    assert _display(None) == "NULL"
    assert _display(Decimal("1.5")) == "1.5"
    assert _display(datetime.date(2026, 1, 2)) == "2026-01-02"
    assert _display(b"hi") == "hi"
    assert _display({"a": 1}) == '{"a": 1}'
    assert quote_ident("mysql", "we`ird") == "`we``ird`"
    assert quote_ident("postgres", 'we"ird') == '"we""ird"'
    with pytest.raises(ValueError):
        DbSession(ConnectionProfile(id="t", kind="redis", name="x"))

def test_statement_kind_splits_read_from_write() -> None:
    assert statement_kind("SELECT 1") == "read"
    assert statement_kind("  show tables ; ") == "read"
    assert statement_kind("/* c */ EXPLAIN SELECT 1") == "read"
    assert statement_kind("SHOW CREATE TABLE users") == "read"
    assert statement_kind("SELECT * FROM t WHERE note LIKE '%update%'") == "read"

    assert statement_kind("UPDATE t SET a=1") == "write"
    assert statement_kind("SELECT 1 FOR UPDATE") == "write"
    assert statement_kind("SELECT id INTO OUTFILE '/tmp/x' FROM t") == "write"
    assert statement_kind("SELECT * INTO backup FROM users") == "write"
    assert statement_kind("SELECT id INTO @x FROM t LIMIT 1") == "write"
    assert statement_kind("SELECT load_file('/etc/passwd')") == "write"
    assert statement_kind("SELECT pg_read_file('/etc/passwd')") == "write"
    assert statement_kind("SELECT 1 /*!50000 ; DROP TABLE users */") == "write"
    assert statement_kind("EXPLAIN ANALYZE DELETE FROM t") == "write"
    assert statement_kind("WITH d AS (DELETE FROM t RETURNING id) SELECT * FROM d") == "write"


def test_statement_kind_rejects_unsafe_shapes() -> None:
    with pytest.raises(ValueError, match="一条语句"):
        statement_kind("SELECT 1; DROP TABLE t")
    with pytest.raises(ValueError, match="为空"):
        statement_kind("-- 只有注释\n")


def test_query_blocks_writes_without_allow_write() -> None:
    def responder(sql, params):
        return [], None, 1

    session = make_session("mysql", responder)
    with pytest.raises(RuntimeError, match="改动数据"):
        session.query("DELETE FROM t")
    assert session._conn.executed == []
    assert session.query("DELETE FROM t", allow_write=True)["rowcount"] == 1
    with pytest.raises(ValueError, match="一条语句"):
        session.query("SELECT 1; SELECT 2")
    session.close()
