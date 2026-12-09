#!/usr/bin/env python3
"""Verificacion masiva en la nube — CiverPlay Auto (Kaggle / Colab / VM).

Corre en CUALQUIER parte con Python 3.10+ y stdlib (Pillow opcional):
  - Kaggle kernel (GPU T4/P100 gratis): sube el snapshot como dataset de
    entrada, corre un shard por kernel en paralelo, baja los CSV.
  - Google Colab (GPU T4 gratis): mismo comando, monta Drive o sube el snapshot.
  - Esta VM / Lenovo: mismo comando, --shards 1.

La nube NO acelera TMDB (la API es el cuello de botella: ~40 req/10 s por
llave). Lo que acelera es: (a) fan-out por shards/procesos con la cache y la
semilla compartidas — cero llamadas repetidas; (b) GPU para la comparacion
de posters por embeddings (fase 2, ver ARCHITECTURE_GPU.md).

Entrada: un snapshot de peliculas (movies.json exportado de la copia de
jellyfin.db) + la semilla de curacion (tmdb-resultados3.jsonl) + cache TMDB.
Salida: verification_results_<shard>.csv + summary_<shard>.json en --out.

  Kaggle:  python3 verify_all_cloud.py --movies-json /kaggle/input/civerplay-snap/movies.json \
             --seed /kaggle/input/civerplay-snap/tmdb-resultados3.jsonl \
             --cache /kaggle/input/civerplay-snap/tmdb_cache.json \
             --shards 8 --shard $SHARD --out /kaggle/working/out
  Colab:   !python3 verify_all_cloud.py --movies-json /content/movies.json \
             --seed /content/tmdb-resultados3.jsonl --shards 8 --shard 0 --out /content/out
"""
import argparse
import csv
import json
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from civerplay.clean import norm
from civerplay.jellyfin import group_unique
from civerplay.run import FIELDS
from civerplay.tmdb import TMDBClient, resolve_key
from civerplay.verify import verify_one


def log(*a):
    print("[cloud]", *a, flush=True)


def main():
    ap = argparse.ArgumentParser(description="Verificacion masiva CiverPlay en la nube")
    ap.add_argument("--movies-json", required=True)
    ap.add_argument("--seed", default=None)
    ap.add_argument("--cache", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--key-file", default=None)
    args = ap.parse_args()

    key, origin = resolve_key(args.key_file)
    if not key:
        log("FALTA llave TMDB: env TMDB_API_KEY o --key-file")
        return 2
    log("llave TMDB ok (%s, len=%d)" % (origin, len(key)))
    t0 = time.time()
    os.makedirs(args.out, exist_ok=True)
    movies = json.load(open(args.movies_json, encoding="utf-8"))["movies"]
    groups = group_unique(movies)
    pending = sorted([g for g in groups if g["pending"]],
                     key=lambda x: (x["key_name"], x["year"] or 0))
    log("titulos=%d pendientes=%d" % (len(groups), len(pending)))
    if args.shards > 1:
        pending = [g for i, g in enumerate(pending) if i % args.shards == args.shard]
        log("shard %d/%d: %d titulos" % (args.shard, args.shards, len(pending)))
    if args.limit:
        pending = pending[:args.limit]
    cache_path = args.cache or os.path.join(args.out, "tmdb_cache_shard%d.json" % args.shard)
    tmdb = TMDBClient(key, cache_path, os.path.join(args.out, "tmdb_posters"))
    if args.seed:
        tmdb.load_seed(args.seed, norm)
    rows, counts = [], Counter()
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
                log("ABORTO transporte TMDB tras %d/%d; reanudar mismo shard" % (i, len(pending)))
                return 3
            r = {"veredicto": "ERROR", "razon": "ERROR: %s" % e}
        r.update({"titulo_jellyfin": rep["name"], "ano_jellyfin": g["year"],
                  "n_archivos": g["n_files"],
                  "bibliotecas": ";".join(sorted(g["libraries"])),
                  "tmdb_id_jellyfin": ";".join(g["tmdb_ids"]),
                  "tiene_poster_jellyfin": not g["missing_poster"],
                  "tiene_elenco_jellyfin": ";".join(sorted({c for it in g["items"] for c in it["cast"]})[:5])})
        rows.append(r)
        counts[r["veredicto"]] += 1
        if i % 200 == 0:
            tmdb.save()
            log("progreso %d/%d OK=%d MISMATCH=%d SIN_DATOS=%d %.0fs" % (
                i, len(pending), counts["OK"], counts["MISMATCH"],
                counts["SIN_DATOS"], time.time() - t0))
    tmdb.save()
    tag = "shard%d" % args.shard if args.shards > 1 else "all"
    with open(os.path.join(args.out, "verification_results_%s.csv" % tag), "w",
              newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})
    summary = {"shard": args.shard, "shards": args.shards,
               "verificados": len(rows), "OK": counts["OK"],
               "MISMATCH": counts["MISMATCH"], "SIN_DATOS": counts["SIN_DATOS"],
               "ERROR": counts["ERROR"], "llamadas_tmdb": tmdb.calls,
               "cache_hits": tmdb.cache_hits, "seed_hits": tmdb.seed_hits,
               "segundos": round(time.time() - t0, 1)}
    with open(os.path.join(args.out, "summary_%s.json" % tag), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log("RESUMEN %s" % json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
