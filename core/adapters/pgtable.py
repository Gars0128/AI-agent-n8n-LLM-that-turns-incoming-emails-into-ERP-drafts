"""Target adapter: one row per document in a Postgres table (the same database as the email log).

Stands in for "a spreadsheet the client already uses": columns = the keys of the capsule's map, all text.
"""
import re

from core.n8n import CONTINUE, pg, psql

IDENT = re.compile(r"[a-z_][a-z0-9_]*")


def _cols(act_cfg):
    cols = list(act_cfg["map"])
    bad = [c for c in [act_cfg["table"], *cols] if not IDENT.fullmatch(c)]
    assert not bad, f"pgtable: table and column names must be lower_snake_case: {bad}"
    return cols


def act(lane, label, act_cfg, t, prepare):
    cols = _cols(act_cfg)
    params = ", ".join(f"$('{prepare}').first().json.doc[{c!r}] ?? null" for c in cols)
    insert = lane.put(pg(f"{label} · insert row", f"insert into {act_cfg['table']} ({', '.join(cols)}) "
                         f"values ({', '.join(f'${i + 1}' for i in range(len(cols)))}) returning id",
                         f"={{{{ [{params}] }}}}", **CONTINUE))
    lane.g.link(prepare, insert)
    return [(insert, 0)], {"doc_label": f"row {act_cfg['table']}", "id_path": "id", "nodes": {"prepare": prepare, "create": insert}}


def _tables(c, t):
    return {a["act"]["table"]: _cols(a["act"]) for a in c["types"].values() if c["targets"][a["act"]["target"]] is t}


def seed(c, t, seed_data, env_file):
    for table, cols in _tables(c, t).items():
        psql(f"create table if not exists {table} (id serial primary key, created_at timestamptz not null default now(), "
              + ", ".join(f"{col} text" for col in cols) + ");\n"
              + "".join(f"alter table {table} add column if not exists {col} text;\n" for col in cols))
        print(f"  table {table} ready")


def credential(t, env):
    return None  # uses the Postgres log credential


def reset(c, t):
    for table in _tables(c, t):
        psql(f"truncate {table} restart identity;")
        print(f"  truncated {table}")
