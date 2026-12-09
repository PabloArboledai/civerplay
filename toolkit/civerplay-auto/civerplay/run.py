"""Runner continuo CiverPlay Auto: snapshot -> pendientes -> TMDB -> verificacion.

Una pasada:
  1. Snapshot de jellyfin.db viva (backup API, solo lectura).
  2. Detecta titulos pendientes (sin TmdbId/poster/sinopsis/elenco, nombre
     sucio, o nuevos desde la ultima pasada segun state.json).
  3. Limpia el nombre, matchea TMDB (semilla curacion + cache + API con
     reintentos), verifica poster/nombre/elenco.
  4. Escribe reportes por pasada (CSV/MD/JSON) + state.json + run.log.
  5. Encola refrescos de Jellyfin para los OK-con-faltantes (la API esta
     bloqueada 2026-12-09: la cola la consume el escaneo de Jellyfin).

Nunca borra nada. Reanudable: --resume salta lo ya procesado en state.json.
Sharding para paralelo: --shards N --shard i procesa solo su rebanada.
"""
import argparse
import csv
import json
import os
import sys
import time
from collections import Counter

from .clean import norm, clean_title, canonical_name
from .jellyfin import (snapshot_db, load_movies, group_unique, JellyfinAPI,
                       queue_refresh, DEFAULT_LIBS)
from .tmdb import TMDBClient, resolve_key
from .verify import verify_one

FIELDS = ["titulo_jellyfin", "ano_jellyfin", "n_archivos", "bibliotecas",
          "tmdb_id_jellyfin", "tiene_poster_jellyfin", "tiene_elenco_jellyfin",
          "veredicto", "nombre_status", "ano_status", "poster_status",
          "elenco_status", "sinopsis_status", "razon", "tmdb_id", "tmdb_titulo",
          "tmdb_ano", "tmdb_tiene_poster", "tmdb_elenco_top", "poster_diff",
          "correccion", "nombre_limpio", "nombre_canonico"]


def log(*a):
    print("[auto]", *a, flush=True)


def default_state_dir():
    if os.name == "nt":
        return r"D:\civer_media\civerplay-auto"
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state")


def load_state(path):
    if os.path.exists(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(path, st):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def write_reports(out_dir, run_id, rows, summary):
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "verification_results_%s.csv" % run_id)
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    mm = [r for r in rows if r["veredicto"] == "MISMATCH"]
    with open(os.path.join(out_dir, "mismatches_%s.md" % run_id), "w", encoding="utf-8") as f:
        f.write("# Mismatches CiverPlay Auto — pasada %s\n\n" % run_id)
        f.write("Verificados: %d | OK: %d | MISMATCH: %d | SIN_DATOS: %d\n\n" % (
            len(rows), summary["OK"], summary["MISMATCH"], summary["SIN_DATOS"]))
        f.write("| # | Titulo Jellyfin | Ano JF | TMDB | Ano TMDB | Que no corresponde | Correccion |\n|---|---|---|---|---|---|---|\n")
        for i, r in enumerate(mm, 1):
            f.write("| %d | %s | %s | %s | %s | %s | %s |\n" % (
                i, r["titulo_jellyfin"].replace("|", "/"), r["ano_jellyfin"],
                (r["tmdb_titulo"] or "—").replace("|", "/"), r["tmdb_ano"] or "—",
                r["razon"].replace("|", "/"), r["correccion"].replace("|", "/")))
    with open(os.path.join(out_dir, "summary_%s.json" % run_id), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return csv_path


def cmd_check(args):
    """Un solo comando, una pelicula: limpia, matchea TMDB, verifica, imprime."""
    key, origin = resolve_key(args.key_file)
    if not key and not args.offline:
        print("FALTA llave TMDB: TMDB_API_KEY o --key-file (Lenovo: D:\\Temp\\tmdb-key.txt)")
        return 2
    if key:
        log("llave TMDB ok (%s, len=%d)" % (origin, len(key)))
    else:
        log("modo OFFLINE: sin llave, solo semilla+cache")
    state_dir = args.state_dir
    os.makedirs(state_dir, exist_ok=True)
    tmdb = TMDBClient(key, os.path.join(state_dir, "tmdb_cache.json"),
                      os.path.join(state_dir, "tmdb_posters"),
                      offline=args.offline)
    if args.seed:
        tmdb.load_seed(args.seed, norm)
    name, year = clean_title(args.title)
    if args.year:
        year = args.year
    r = verify_one(args.title, year, tmdb)
    tmdb.save()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("Titulo original : %s" % args.title)
        print("Nombre limpio   : %s" % r["nombre_limpio"])
        print("Canonico        : %s" % r["nombre_canonico"])
        print("TMDB            : %s (%s) id=%s" % (r["tmdb_titulo"] or "—",
              r["tmdb_ano"] or "—", r["tmdb_id"] or "—"))
        print("Veredicto       : %s" % r["veredicto"])
        print("  nombre=%s ano=%s poster=%s elenco=%s sinopsis=%s" % (
            r["nombre_status"], r["ano_status"], r["poster_status"],
            r["elenco_status"], r["sinopsis_status"]))
        print("Razon           : %s" % (r["razon"] or "—"))
        print("Correccion      : %s" % (r["correccion"] or "—"))
        print("TMDB llamadas=%d cache=%d semilla=%d" % (tmdb.calls, tmdb.cache_hits, tmdb.seed_hits))
    return 0 if r["veredicto"] == "OK" else 1


def cmd_verify_all(args):
    t0 = time.time()
    run_id = time.strftime("%Y%m%d-%H%M%S")
    state_dir = args.state_dir
    os.makedirs(state_dir, exist_ok=True)
    runs_dir = os.path.join(state_dir, "runs")
    os.makedirs(runs_dir, exist_ok=True)
    log("pasada %s | state=%s" % (run_id, state_dir))

    key, origin = resolve_key(args.key_file)
    if not key and not args.offline:
        log("FALTA llave TMDB: TMDB_API_KEY o --key-file")
        return 2
    if key:
        log("llave TMDB ok (%s, len=%d)" % (origin, len(key)))
    else:
        log("modo OFFLINE: sin llave, solo semilla+cache")

    # 1. Snapshot (si hay BD viva; si no, usar --movies-json / --db).
    db_path = args.db
    if args.live_db and os.path.exists(args.live_db):
        snap = os.path.join(state_dir, "jellyfin-snap.db")
        size = snapshot_db(args.live_db, snap)
        db_path = snap
        log("snapshot BD viva: %d bytes -> %s" % (size, snap))
    if args.movies_json:
        movies = json.load(open(args.movies_json, encoding="utf-8"))["movies"]
        libs = sorted({m["library"] for m in movies if m["library"]})
        log("movies desde JSON: %d" % len(movies))
        movies = [m for m in movies if m["library"] in args.libs]
    else:
        movies, libs = load_movies(db_path, args.libs)
        log("peliculas en BD: %d bibliotecas=%s" % (len(movies), libs))
    groups = group_unique(movies)
    pending = [g for g in groups if g["pending"]]
    log("titulos unicos=%d pendientes=%d" % (len(groups), len(pending)))

    # 2. Estado: saltar lo ya procesado salvo --recheck.
    st = load_state(os.path.join(state_dir, "state.json"))
    done = set(st.get("done_keys", []))
    if args.resume and done:
        before = len(pending)
        pending = [g for g in pending
                   if "%s|%s" % (g["key_name"], g["year"]) not in done]
        log("resume: %d ya procesados, quedan %d" % (before - len(pending), len(pending)))
    # 3. Sharding para paralelo (Kaggle/Colab/threads por proceso).
    if args.shards > 1:
        pending = [g for i, g in enumerate(sorted(
            pending, key=lambda x: (x["key_name"], x["year"] or 0)))
            if i % args.shards == args.shard]
        log("shard %d/%d: %d titulos" % (args.shard, args.shards, len(pending)))
    else:
        pending = sorted(pending, key=lambda x: (x["key_name"], x["year"] or 0))
    if args.limit:
        pending = pending[:args.limit]
        log("limit=%d" % args.limit)
    if not pending:
        log("NADA PENDIENTE: 0 titulos")
        return 0

    tmdb = TMDBClient(key, os.path.join(state_dir, "tmdb_cache.json"),
                      os.path.join(state_dir, "tmdb_posters"),
                      offline=args.offline)
    if args.seed:
        tmdb.load_seed(args.seed, norm)
    api = JellyfinAPI(key_file=args.jellyfin_key_file)
    api_ok = False
    if args.jellyfin_key_file:
        api_ok, status, err = api.probe()
        log("Jellyfin API probe: ok=%s status=%s %s" % (api_ok, status, err))
    else:
        log("Jellyfin API: sin llave -> refrescos a cola (escaneo Jellyfin)")

    rows, counts = [], Counter()
    queue_path = os.path.join(state_dir, "refresh_queue.jsonl")
    refreshed, queued = 0, 0
    for i, g in enumerate(pending, 1):
        rep = g["rep"]
        try:
            r = verify_one(rep["name"], g["year"], tmdb,
                           saved_tmdb_id=g["tmdb_ids"][0] if g["tmdb_ids"] else None,
                           has_poster=not g["missing_poster"],
                           blurhash=rep["blurhash"],
                           cast=sorted({c for it in g["items"] for c in it["cast"]}),
                           has_overview=not g["missing_overview"])
        except Exception as e:
            if "TMDB_TRANSPORTE_FALLO" in str(e):
                tmdb.save()
                save_state(os.path.join(state_dir, "state.json"), st)
                log("ABORTO transporte TMDB tras %d/%d; cache+estado guardados, reanudar con --resume" % (i, len(pending)))
                return 3
            r = {"titulo_jellyfin": rep["name"], "ano_jellyfin": g["year"],
                 "veredicto": "ERROR", "razon": "ERROR: %s" % e,
                 "nombre_status": "SIN_DATOS", "ano_status": "SIN_DATOS",
                 "poster_status": "SIN_DATOS", "elenco_status": "SIN_DATOS",
                 "sinopsis_status": "SIN_DATOS", "tmdb_id": "", "tmdb_titulo": "",
                 "tmdb_ano": "", "tmdb_tiene_poster": "", "tmdb_elenco_top": "",
                 "poster_diff": "", "correccion": "", "nombre_limpio": "",
                 "nombre_canonico": canonical_name(rep["name"], g["year"])}
        r["titulo_jellyfin"] = rep["name"]
        r["ano_jellyfin"] = g["year"]
        r["n_archivos"] = g["n_files"]
        r["bibliotecas"] = ";".join(sorted(g["libraries"]))
        r["tmdb_id_jellyfin"] = ";".join(g["tmdb_ids"])
        r["tiene_poster_jellyfin"] = not g["missing_poster"]
        r["tiene_elenco_jellyfin"] = ";".join(sorted({c for it in g["items"] for c in it["cast"]})[:5])
        rows.append(r)
        counts[r["veredicto"]] += 1
        done.add("%s|%s" % (g["key_name"], g["year"]))
        # Refresco: OK pero con faltantes -> Jellyfin debe traer poster/sinopsis/elenco.
        if r["veredicto"] == "OK" and ("FALTA" in (r["poster_status"], r["elenco_status"], r["sinopsis_status"])):
            if api_ok:
                ok, _, _ = api.refresh_item(rep["id"])
                refreshed += 1 if ok else 0
                if not ok:
                    queue_refresh(queue_path, rep["id"], rep["name"], r["razon"])
                    queued += 1
            else:
                queue_refresh(queue_path, rep["id"], rep["name"], r["razon"])
                queued += 1
        if i % 100 == 0:
            tmdb.save()
            st["done_keys"] = sorted(done)
            st["last_run"] = run_id
            save_state(os.path.join(state_dir, "state.json"), st)
            log("progreso %d/%d OK=%d MISMATCH=%d SIN_DATOS=%d ERROR=%d "
                "tmdb_llamadas=%d cache=%d semilla=%d %.0fs" % (
                    i, len(pending), counts["OK"], counts["MISMATCH"],
                    counts["SIN_DATOS"], counts["ERROR"], tmdb.calls,
                    tmdb.cache_hits, tmdb.seed_hits, time.time() - t0))
    tmdb.save()
    st["done_keys"] = sorted(done)
    st["last_run"] = run_id
    save_state(os.path.join(state_dir, "state.json"), st)
    summary = {"pasada": run_id, "generado": time.strftime("%Y-%m-%d %H:%M:%S"),
               "titulos_unicos": len(groups), "pendientes_al_inicio": len(pending),
               "verificados": len(rows), "OK": counts["OK"], "MISMATCH": counts["MISMATCH"],
               "SIN_DATOS": counts["SIN_DATOS"], "ERROR": counts["ERROR"],
               "refrescos_api": refreshed, "refrescos_en_cola": queued,
               "llamadas_tmdb": tmdb.calls, "cache_hits": tmdb.cache_hits,
               "seed_hits": tmdb.seed_hits, "segundos": round(time.time() - t0, 1)}
    csv_path = write_reports(runs_dir, run_id, rows, summary)
    with open(os.path.join(state_dir, "last_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log("RESUMEN %s" % json.dumps(summary, ensure_ascii=False))
    log("reportes en %s" % runs_dir)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="civerplay",
                                description="CiverPlay Auto: un comando por pelicula, verificacion continua.")
    p.add_argument("--state-dir", default=default_state_dir(),
                   help="donde viven cache/estado/reportes (def: D:\\civer_media\\civerplay-auto en Lenovo)")
    p.add_argument("--key-file", default=None, help="archivo con la llave TMDB")
    p.add_argument("--seed", default=None,
                   help="tmdb-resultados*.jsonl de la curacion (semilla, evita re-consultar)")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="analiza UNA pelicula: limpia, matchea TMDB, verifica")
    c.add_argument("title", help='titulo, p. ej. "Titanic (1997)" o "0bl!v!on"')
    c.add_argument("--year", type=int, default=None)
    c.add_argument("--json", action="store_true")
    c.add_argument("--offline", action="store_true",
                   help="sin red: solo semilla+cache, nunca llama a TMDB")
    c.set_defaults(fn=cmd_check)
    v = sub.add_parser("verify-all", help="pasada sobre todos los pendientes (reanudable, shardable)")
    v.add_argument("--live-db", default=r"D:\civer_media\data\data\jellyfin.db")
    v.add_argument("--db", default="", help="copia de jellyfin.db (si no hay --live-db)")
    v.add_argument("--movies-json", default="", help="en vez de BD, movies.json")
    v.add_argument("--libs", nargs="+", default=list(DEFAULT_LIBS))
    v.add_argument("--limit", type=int, default=0)
    v.add_argument("--resume", action="store_true")
    v.add_argument("--shards", type=int, default=1)
    v.add_argument("--shard", type=int, default=0)
    v.add_argument("--jellyfin-key-file", default=None)
    v.add_argument("--offline", action="store_true",
                   help="sin red: solo semilla+cache, nunca llama a TMDB")
    v.set_defaults(fn=cmd_verify_all)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
