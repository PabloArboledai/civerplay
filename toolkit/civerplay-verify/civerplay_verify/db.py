"""Acceso a la BD SQLite (~/workspace/jellyfin-verify/civerplay.db)."""
import json
import os
import sqlite3

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema.sql")


def connect(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    con = sqlite3.connect(db_path, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_db(db_path):
    con = connect(db_path)
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        con.executescript(f.read())
    con.commit()
    return con


def upsert_item(con, item):
    con.execute(
        """INSERT INTO items (jellyfin_id,title,year,library,path,duration_s,tmdb_id,
               imdb_id,has_poster,has_overview,overview,cast_json,audio_json,subtitles_json,last_seen)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
           ON CONFLICT(jellyfin_id) DO UPDATE SET
             title=excluded.title, year=excluded.year, library=excluded.library,
             path=excluded.path, duration_s=excluded.duration_s, tmdb_id=excluded.tmdb_id,
             imdb_id=excluded.imdb_id, has_poster=excluded.has_poster,
             has_overview=excluded.has_overview, overview=excluded.overview,
             cast_json=excluded.cast_json, audio_json=excluded.audio_json,
             subtitles_json=excluded.subtitles_json, last_seen=datetime('now')""",
        (item["jellyfin_id"], item.get("title"), item.get("year"), item.get("library"),
         item.get("path"), item.get("duration_s"), item.get("tmdb_id"), item.get("imdb_id"),
         item.get("has_poster"), item.get("has_overview"), item.get("overview"),
         json.dumps(item.get("cast") or [], ensure_ascii=False),
         json.dumps(item.get("audio") or [], ensure_ascii=False),
         json.dumps(item.get("subtitles") or [], ensure_ascii=False)),
    )


def insert_check(con, table, row):
    cols = ", ".join(row.keys())
    marks = ", ".join("?" * len(row))
    cur = con.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(row.values()))
    return cur.lastrowid


def get_item(con, jellyfin_id=None, title=None):
    if jellyfin_id:
        return con.execute("SELECT * FROM items WHERE jellyfin_id=?", (jellyfin_id,)).fetchone()
    if title:
        rows = con.execute(
            "SELECT * FROM items WHERE title LIKE ? ORDER BY year LIMIT 20", ("%" + title + "%",)
        ).fetchall()
        return rows
    return None


def count_items(con):
    return con.execute("SELECT COUNT(*) c FROM items").fetchone()["c"]


def pending_items(con, limit=None):
    """Ítems sin verificación de plataforma (o con intento NULL más reciente)."""
    q = """SELECT i.* FROM items i WHERE i.jellyfin_id NOT IN
             (SELECT item_id FROM platform_checks WHERE reproduce_en_plataforma IS NOT NULL)
           ORDER BY i.title"""
    if limit:
        q += f" LIMIT {int(limit)}"
    return con.execute(q).fetchall()
