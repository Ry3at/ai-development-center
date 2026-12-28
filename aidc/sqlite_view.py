"""Fixed SQLite reader. Executed only in a disposable, offline Bubblewrap process."""
import json
from pathlib import Path
import resource
import sqlite3
import sys


def display(value):
    if isinstance(value, bytes):
        return f"[{len(value)} bytes]"
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= 160 else text[:159] + "…"


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


def read(table, offset):
    db = sqlite3.connect("file:/work/snapshot?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4*1024**2)
    tables = sorted(row[1] for row in db.execute("PRAGMA main.table_list")
                    if row[2] == "table" and not row[1].lower().startswith("sqlite_"))
    if len(tables) > 256 or any(len(name) > 128 for name in tables):
        raise ValueError("Unsupported schema size")
    if not tables and table is None:
        return dict(tables=[], table=None, columns=[], rows=[], offset=0, more=False, wide=False)
    if table is None:
        table = tables[0]
    if table not in tables:
        raise ValueError("Unknown table")
    names = [row[1] for row in db.execute("SELECT * FROM pragma_table_xinfo(?)", (table,)) if row[6] == 0]
    columns = names[:20]
    if not columns or any(len(c) > 128 for c in columns):
        raise ValueError("Unsupported columns")
    query = "SELECT " + ",".join(map(identifier, columns)) + " FROM main." + identifier(table)
    rows = []
    for row in db.execute(query + " LIMIT 26 OFFSET ?", (offset,)):
        rows.append([display(value) for value in row])
    return dict(tables=tables, table=table, columns=columns, rows=rows[:25],
                offset=offset, more=len(rows)>25, wide=len(names)>20)


if __name__ == "__main__":
    for key, limit in ((resource.RLIMIT_AS, 192*1024**2), (resource.RLIMIT_CPU, 3),
                       (resource.RLIMIT_FSIZE, 2*1024**2), (resource.RLIMIT_CORE, 0),
                       (resource.RLIMIT_NPROC, 0), (resource.RLIMIT_NOFILE, 24)):
        resource.setrlimit(key, (limit, limit))
    Path("/result").write_text(json.dumps(read(*json.loads(sys.argv[1]))))
