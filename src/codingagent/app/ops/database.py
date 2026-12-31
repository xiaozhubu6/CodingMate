"""MySQL / PostgreSQL 会话：库表浏览 + SQL 执行（结果限行，写语句需显式放行）。"""

from __future__ import annotations

import datetime
import decimal
import json
import re

from codingagent.app import ops
from codingagent.app.ops.store import ConnectionProfile

CONNECT_TIMEOUT = 10
QUERY_LIMIT = 200

# 语句开头的动词：这些不可能改数据。
READ_STATEMENTS = {"select", "show", "desc", "describe", "explain", "with"}
# 挂在只读语句里的写形状：建表/变量、加锁、落盘到服务器文件。
READ_SHAPE_WRITES = (
    # Postgres ``SELECT … INTO table`` / MySQL ``SELECT … INTO @var`` 都会改状态；
    # ``INTO OUTFILE/DUMPFILE`` 也一并覆盖。
    re.compile(r"\binto\b", re.IGNORECASE),
    re.compile(r"\bfor\s+update\b", re.IGNORECASE),
    re.compile(r"\block\s+in\s+share\s+mode\b", re.IGNORECASE),
)
# `WITH … INSERT/UPDATE/DELETE`（Postgres）与 `EXPLAIN ANALYZE DELETE`（MySQL）会真的执行。
EMBEDDED_MUTATION = re.compile(r"\b(?:insert|update|delete|merge)\b", re.IGNORECASE)
# 表面上是 SELECT，实际读写数据库主机上的文件。
SERVER_FILE_ACCESS = re.compile(
    r"\b(?:load_file|pg_read_file|pg_read_binary_file|pg_ls_dir|pg_stat_file|"
    r"lo_import|lo_export|lo_unlink|pg_file_write|pg_file_rename|pg_file_unlink)\s*\(",
    re.IGNORECASE,
)
# MySQL 版本条件注释会在服务端展开，分类前剥普通注释会漏掉。
MYSQL_CONDITIONAL_COMMENT = re.compile(r"/\*!")
LINE_COMMENT = re.compile(r"--[^\n]*")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
STRING_LITERAL = re.compile(
    r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\""
)


def _bare(sql: str) -> str:
    """Statement without comments and literals: what the verbs actually are."""
    body = BLOCK_COMMENT.sub(" ", sql)
    body = LINE_COMMENT.sub(" ", body)
    return STRING_LITERAL.sub("''", body).strip().rstrip(";").strip()


def statement_kind(sql: str) -> str:
    """``"read"`` or ``"write"``; anything we cannot classify counts as a write.

    Comments and literals are stripped first, so ``WHERE note LIKE '%update%'``
    stays a read while ``UPDATE`` cannot hide behind a comment.
    """
    if MYSQL_CONDITIONAL_COMMENT.search(sql):
        return "write"
    body = _bare(sql)
    if not body:
        raise ValueError("SQL 不能为空")
    if ";" in body:
        raise ValueError("一次只能执行一条语句")
    head = body.split(None, 1)[0].lower()
    if head not in READ_STATEMENTS:
        return "write"
    if head in ("with", "explain") and EMBEDDED_MUTATION.search(body):
        return "write"
    if SERVER_FILE_ACCESS.search(body):
        return "write"
    return "write" if any(p.search(body) for p in READ_SHAPE_WRITES) else "read"


def _display(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def quote_ident(kind: str, name: str) -> str:
    if kind == "mysql":
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


class DbSession:
    def __init__(self, profile: ConnectionProfile):
        if profile.kind not in ("mysql", "postgres"):
            raise ValueError(f"不支持的数据库类型：{profile.kind}")
        self.profile = profile
        self.kind = profile.kind
        self._conn = None
        self.database = profile.database

    @property
    def connected(self) -> bool:
        return self._conn is not None

    def _connect_raw(self, database: str):
        if self.kind == "mysql":
            try:
                import pymysql
            except ImportError as exc:
                raise RuntimeError("缺少 pymysql，请先安装：pip install pymysql") from exc
            return pymysql.connect(
                host=self.profile.host,
                port=self.profile.effective_port,
                user=self.profile.username or "root",
                password=self.profile.password,
                database=database or None,
                charset="utf8mb4",
                autocommit=True,
                connect_timeout=CONNECT_TIMEOUT,
                read_timeout=60,
                write_timeout=60,
            )
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("缺少 psycopg，请先安装：pip install 'psycopg[binary]'") from exc
        return psycopg.connect(
            host=self.profile.host,
            port=self.profile.effective_port,
            user=self.profile.username or "postgres",
            password=self.profile.password,
            dbname=database or "postgres",
            autocommit=True,
            connect_timeout=CONNECT_TIMEOUT,
        )

    def connect(self, database: str = "") -> None:
        self._conn = self._connect_raw(database or self.profile.database)
        self.database = database or self.profile.database
        ops.track(self)

    def _rows(self, sql: str, params=None) -> list[tuple]:
        if self._conn is None:
            raise RuntimeError("数据库未连接")
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def databases(self) -> list[str]:
        if self.kind == "mysql":
            return [row[0] for row in self._rows("SHOW DATABASES")]
        return [
            row[0]
            for row in self._rows(
                "SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname"
            )
        ]

    def tables(self) -> list[str]:
        if self.kind == "mysql":
            return [row[0] for row in self._rows("SHOW TABLES")]
        return [
            row[0]
            for row in self._rows(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
            )
        ]

    def columns(self, table: str) -> list[dict]:
        if self.kind == "mysql":
            rows = self._rows(f"SHOW COLUMNS FROM {quote_ident('mysql', table)}")
            return [
                {"name": r[0], "type": r[1], "nullable": r[2] == "YES", "key": r[3]}
                for r in rows
            ]
        rows = self._rows(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
            (table,),
        )
        return [
            {"name": r[0], "type": r[1], "nullable": r[2] == "YES", "key": ""}
            for r in rows
        ]

    def switch_database(self, name: str) -> None:
        if self.kind == "mysql":
            if self._conn is None:
                raise RuntimeError("数据库未连接")
            self._conn.select_db(name)
        else:
            if self._conn is not None:
                self._conn.close()
            self._conn = self._connect_raw(name)
        self.database = name

    def query(self, sql: str, limit: int = QUERY_LIMIT, *, allow_write: bool = False) -> dict:
        """Run one statement. Writes need ``allow_write`` because the connection autocommits."""
        if self._conn is None:
            raise RuntimeError("数据库未连接")
        if statement_kind(sql) == "write" and not allow_write:
            raise RuntimeError("该语句会改动数据，需先经批准再以 allow_write 执行")
        with self._conn.cursor() as cur:
            cur.execute(sql)
            if cur.description is None:
                return {
                    "columns": [],
                    "rows": [],
                    "rowcount": cur.rowcount,
                    "truncated": False,
                }
            columns = [d[0] for d in cur.description]
            fetched = cur.fetchmany(limit + 1)
            truncated = len(fetched) > limit
            rows = [[_display(v) for v in row] for row in fetched[:limit]]
            return {
                "columns": columns,
                "rows": rows,
                "rowcount": len(rows),
                "truncated": truncated,
            }

    def close(self) -> None:
        ops.untrack(self)
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None