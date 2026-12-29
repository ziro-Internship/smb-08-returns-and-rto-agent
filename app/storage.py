"""Storage (Day 16): keep chats, logins, bookings and waiting approvals when the program restarts.

With DATABASE_URL in the settings everything is saved in one Postgres database.
Without it everything stays in RAM, like before. The tests and evals work that way.

Two kinds of data are saved:
1. The conversations: LangGraph's PostgresSaver does this for us (open_checkpointer).
2. Our own small tables: SavedDict is a normal dict that also writes each change to the database.
"""
from __future__ import annotations

import os

from langgraph.checkpoint.memory import MemorySaver

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS saved_items (
    dict_name TEXT NOT NULL,
    item_key TEXT NOT NULL,
    item_value JSONB NOT NULL,
    PRIMARY KEY (dict_name, item_key)
)
"""
SAVE_ITEM = """
INSERT INTO saved_items (dict_name, item_key, item_value) VALUES (%s, %s, %s)
ON CONFLICT (dict_name, item_key) DO UPDATE SET item_value = EXCLUDED.item_value
"""
DELETE_ITEM = "DELETE FROM saved_items WHERE dict_name = %s AND item_key = %s"
LOAD_ITEMS = "SELECT item_key, item_value FROM saved_items WHERE dict_name = %s"

_open_pools = []  # holds the one connection pool after open_checkpointer()
_saved_dicts = []  # every SavedDict in the program, so we can fill them at the start


class SavedDict(dict):
    """A dict that also saves its items in the database. Use only d[key] = value, pop() and clear() to change it."""

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        _saved_dicts.append(self)

    def __setitem__(self, key: str, value) -> None:
        if _open_pools:
            from psycopg.types.json import Jsonb

            run_sql(SAVE_ITEM, (self.name, key, Jsonb(value)))  # database first: if it fails, RAM stays unchanged
        super().__setitem__(key, value)

    def pop(self, key: str, default=None):
        if _open_pools:
            run_sql(DELETE_ITEM, (self.name, key))
        return super().pop(key, default)

    def load(self) -> None:
        """Copy the saved items from the database into this dict."""
        super().clear()
        for row in run_sql(LOAD_ITEMS, (self.name,)):
            super().__setitem__(row["item_key"], row["item_value"])

    def clear(self) -> None:
        for key in list(self):
            self.pop(key)


def run_sql(sql: str, values: tuple = ()) -> list[dict]:
    """Run one SQL command and return its rows (an empty list if it has none)."""
    with _open_pools[0].connection() as connection:
        cursor = connection.execute(sql, values)
        if cursor.description is None:
            return []
        return cursor.fetchall()


def open_checkpointer():
    """Return the memory for the graph: Postgres if DATABASE_URL is set, otherwise RAM."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return MemorySaver()

    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    if not _open_pools:
        pool = ConnectionPool(
            url,
            min_size=1,
            max_size=5,
            check=ConnectionPool.check_connection,  # replace connections that the database closed while idle
            kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": None},
            open=True,
        )
        pool.wait(timeout=60)
        _open_pools.append(pool)
        run_sql(CREATE_TABLE)
        for saved_dict in _saved_dicts:
            saved_dict.load()

    checkpointer = PostgresSaver(_open_pools[0])
    checkpointer.setup()  # creates LangGraph's own tables the first time
    return checkpointer


def close_storage() -> None:
    """Close the database connections."""
    if _open_pools:
        _open_pools.pop().close()


def database_is_ok() -> bool:
    """For the health check: True if we use RAM, or if the database answers."""
    if not _open_pools:
        return True
    try:
        run_sql("SELECT 1")
    except Exception:  # any database problem means "not healthy"
        return False
    return True
