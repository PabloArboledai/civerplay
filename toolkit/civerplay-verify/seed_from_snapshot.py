#!/usr/bin/env python3
"""Siembra la BD desde el snapshot + resultados TMDB ya verificados.

  python3 seed_from_snapshot.py [--db ruta] [--movies-json ruta] [--results-csv ruta]

Importa:
  * items: las 5.737 películas de movies.json (snapshot jellyfin.db 2026-12-09 03:16 MST)
  * metadata_checks: los veredictos por título único de verification_results.csv
    (corrida TMDB 2026-12-09 05:30 MST, 4.093 títulos; method=tmdb_es).
    Se casan con los items por título normalizado + año.
No toca plataforma ni Drive: esas patas quedan PENDIENTES (NULL) hasta que
corra la verificación real (en Lenovo o donde la plataforma responda).
"""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from civerplay_verify import db  # noqa: E402

VERIFY_DIR = os.path.expanduser("~/workspace/jellyfin-verify")
DEFAULT_DB = os.path.join(VERIFY_DIR, "civerplay.db")
DEFAULT_MOVIES = os.path.join(VERIFY_DIR, "movies.json")
DEFAULT_RESULTS = os.path.join(VERIFY_DIR, "results", "verification_results.csv")
SNAPSHOT_AT = "2026-12-09 05:30:32"  # generado en summary.json de la corrida TMDB


def norm(s):
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s)
                if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def seed(cfg, con, movies_json=DEFAULT_MOVIES, results_csv=DEFAULT_RESULTS):
    with open(movies_json, encoding="utf-8") as f:
        snap = json.load(f)
    movies = snap["movies"]
    n_items = 0
    for m in movies:
        db.upsert_item(con, {
            "jellyfin_id": m["id"], "title": m["name"], "year": m.get("year"),
            "library": m.get("library"), "path": m.get("path"),
            "duration_s": None, "tmdb_id": m.get("tmdb_id"),
            "imdb_id": m.get("imdb_id"), "has_poster": 1 if m.get("has_poster") else 0,
            "has_overview": 1 if m.get("has_overview") else 0,
            "overview": None, "cast": m.get("cast") or [],
            "audio": [], "subtitles": []})
        n_items += 1
    con.commit()
    print(f"items importados: {n_items}")

    # Índice título normalizado + año -> jellyfin_ids
    by_key = {}
    for m in movies:
        by_key.setdefault((norm(m["name"]), m.get("year")), []).append(m["id"])

    n_meta = n_nomatch = 0
    if os.path.exists(results_csv):
        with open(results_csv, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                ids = by_key.get((norm(r["titulo_jellyfin"]), int(r["ano_jellyfin"] or 0) or None))
                if not ids:
                    n_nomatch += 1
                    continue
                for jid in ids:
                    db.insert_check(con, "metadata_checks", {
                        "item_id": jid, "checked_at": SNAPSHOT_AT, "host": "lenovo-tmdb-run",
                        "method": "tmdb_es",
                        "nombre_ok": {"OK": 1, "MISMATCH": 0}.get(r["nombre_status"]),
                        "ano_ok": {"OK": 1, "MISMATCH": 0}.get(r["ano_status"]),
                        "poster_ok": 1 if r["poster_status"] == "OK" else
                                     (0 if r["poster_status"] == "MISMATCH" else None),
                        "poster_status": r["poster_status"] or None,
                        "elenco_ok": 1 if r["elenco_status"] == "OK" else
                                     (0 if r["elenco_status"] == "MISMATCH" else None),
                        "overview_es": None, "overview_lang": None,
                        "tmdb_id": int(r["tmdb_id"]) if r["tmdb_id"] else None,
                        "tmdb_title": r["tmdb_titulo"] or None,
                        "tmdb_year": int(r["tmdb_ano"]) if r["tmdb_ano"] else None,
                        "verdict": r["veredicto"],
                        "reason": r["razon"],
                        "evidence": json.dumps(
                            {"poster_diff": r["poster_diff"], "correccion": r["correccion"],
                             "origen": "verify_tmdb.py 2026-12-09"}, ensure_ascii=False)})
                    n_meta += 1
        con.commit()
    print(f"metadata_checks importados: {n_meta} (títulos CSV sin match: {n_nomatch})")
    return n_items, n_meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--movies-json", default=DEFAULT_MOVIES)
    ap.add_argument("--results-csv", default=DEFAULT_RESULTS)
    a = ap.parse_args()
    from civerplay_verify.config import Config
    cfg = Config()
    cfg.db_path = a.db
    con = db.init_db(a.db)
    seed(cfg, con, a.movies_json, a.results_csv)
    print(f"items en BD: {db.count_items(con)}")
    con.close()


if __name__ == "__main__":
    main()
