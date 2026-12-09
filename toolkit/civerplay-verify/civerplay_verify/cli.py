#!/usr/bin/env python3
"""civerplay-verify — UN SOLO COMANDO para verificar CiverPlay.

  civerplay-verify one --title "Titanic" [--lang whisper]
      Verifica UNA película: plataforma + Drive + idioma + metadatos.
  civerplay-verify one --id <guid-jellyfin>
  civerplay-verify all [--parallel 8] [--limit N] [--only-pending]
      Verifica TODAS en paralelo (ThreadPool; por defecto 8 hilos).
  civerplay-verify worker [--interval 300] [--parallel 4] [--once]
      Servicio continuo en tiempo real (bucle; --once = un solo ciclo).
  civerplay-verify report [--only-bad] [--format table|csv|json]
      Resumen desde la BD (vista v_item_status).
  civerplay-verify query --sql "SELECT ..."
      Consulta SQL de solo lectura (solo SELECT) sobre la BD.
  civerplay-verify init-db [--seed]
      Crea el esquema y, con --seed, importa el snapshot + resultados TMDB
      ya verificados de ~/workspace/jellyfin-verify/.
  civerplay-verify export-manifest --out manifest.csv [--only-need-lang]
      Manifiesto para el análisis GPU en Kaggle/Colab (ver kaggle/).
  civerplay-verify import-gpu-results --csv results.csv
      Fusiona los resultados GPU (idioma) de vuelta en la BD.
  civerplay-verify browser-evidence --id <guid> --file captura.json
      Registra una captura de navegador del agente principal.

Env: JELLYFIN_URL (def. https://civerplay.inea.mx), JELLYFIN_API_KEY,
TMDB_API_KEY, CIVERPLAY_DB, CIVERPLAY_DRIVE_REMOTE. Ninguna clave se imprime.
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from civerplay_verify import db
from civerplay_verify.config import Config
from civerplay_verify.jellyfin_client import JellyfinClient, JellyfinError
from civerplay_verify.platform_check import record_browser_capture
from civerplay_verify.verify import item_from_jellyfin_dict, verify_one
from civerplay_verify.worker import run_cycle, run_worker


def _cfg():
    return Config()


def _con(cfg):
    return db.init_db(cfg.db_path)


def cmd_init_db(args):
    cfg = _cfg()
    con = _con(cfg)
    print(f"BD lista: {cfg.db_path}")
    if args.seed:
        from seed_from_snapshot import seed
        seed(cfg, con)
    print(f"items: {db.count_items(con)}")
    con.close()
    return 0


def _find_item(cfg, con, title=None, item_id=None):
    if item_id:
        row = db.get_item(con, jellyfin_id=item_id)
        if row:
            return dict(row)
    if title:
        rows = db.get_item(con, title=title)
        if not rows:
            print(f"sin coincidencias en la BD para: {title}")
            return None
        if len(rows) > 1:
            print(f"{len(rows)} coincidencias; usa --id para elegir:")
            for r in rows[:20]:
                print(f"  {r['jellyfin_id']}  {r['title']} ({r['year']}) [{r['library']}]")
            return None
        return dict(rows[0])
    return None


def cmd_one(args):
    cfg = _cfg()
    con = _con(cfg)
    item = _find_item(cfg, con, args.title, args.id)
    if item is None:
        return 1
    out = verify_one(cfg, con, item, do_lang=args.lang or "tags")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    con.close()
    return 0


def cmd_all(args):
    cfg = _cfg()
    con = _con(cfg)
    print(f"verificando películas en paralelo ({args.parallel} hilos)"
          + (f" [límite {args.limit}]" if args.limit else "")
          + (" [solo pendientes]" if args.only_pending else " [todas]") + "...")
    res = run_cycle(cfg, con, parallel=args.parallel, limit=args.limit,
                    recheck_hours=24 * 365 if args.only_pending else 0)
    print(res)
    con.close()
    return 0


def cmd_worker(args):
    cfg = _cfg()
    db.init_db(cfg.db_path)
    run_worker(cfg, interval=args.interval, parallel=args.parallel, once=args.once)
    return 0


def cmd_report(args):
    cfg = _cfg()
    con = db.connect(cfg.db_path)
    where = ""
    if args.only_bad:
        where = ("WHERE plataforma_ok = 0 OR drive_ok = 0 "
                 "OR metadata_verdict = 'MISMATCH'")
    rows = con.execute(f"SELECT * FROM v_item_status {where} ORDER BY title").fetchall()
    total = con.execute("SELECT COUNT(*) c FROM v_item_status").fetchone()["c"]
    plat_ok = con.execute("SELECT COUNT(*) c FROM v_item_status WHERE plataforma_ok=1").fetchone()["c"]
    plat_bad = con.execute("SELECT COUNT(*) c FROM v_item_status WHERE plataforma_ok=0").fetchone()["c"]
    drv_ok = con.execute("SELECT COUNT(*) c FROM v_item_status WHERE drive_ok=1").fetchone()["c"]
    drv_bad = con.execute("SELECT COUNT(*) c FROM v_item_status WHERE drive_ok=0").fetchone()["c"]
    print(f"items={total} | plataforma OK={plat_ok} FALLO={plat_bad} "
          f"sin_verificar={total - plat_ok - plat_bad} | "
          f"drive OK={drv_ok} FALLO={drv_bad} sin_verificar={total - drv_ok - drv_bad}")
    if args.format == "json":
        print(json.dumps([dict(r) for r in rows], ensure_ascii=False))
    elif args.format == "csv":
        w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            w.writeheader()
            w.writerows([dict(r) for r in rows])
    else:
        for r in rows:
            p = {1: "OK", 0: "FALLO", None: "?"}.get(r["plataforma_ok"])
            d = {1: "OK", 0: "FALLO", None: "?"}.get(r["drive_ok"])
            print(f"{p:5} {d:5} {(r['idioma'] or '-')}/{r['dialecto'] or '-':18} "
                  f"{r['metadata_verdict'] or '-':9} {r['title']} ({r['year']})")
    con.close()
    return 0


def cmd_query(args):
    sql = args.sql.strip()
    if not sql.lower().startswith("select"):
        print("solo se permiten consultas SELECT (solo lectura)")
        return 1
    cfg = _cfg()
    con = db.connect(cfg.db_path)
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    print("\t".join(cols))
    for row in cur:
        print("\t".join("" if v is None else str(v) for v in row))
    con.close()
    return 0


def cmd_export_manifest(args):
    cfg = _cfg()
    con = db.connect(cfg.db_path)
    q = """SELECT i.jellyfin_id, i.title, i.year, i.path FROM items i
           WHERE NOT EXISTS (SELECT 1 FROM language_checks l
             WHERE l.item_id=i.jellyfin_id AND l.method LIKE 'whisper%' AND l.lang_detected IS NOT NULL)"""
    if not args.only_need_lang:
        q = "SELECT jellyfin_id, title, year, path FROM items"
    rows = con.execute(q).fetchall()
    client = JellyfinClient(cfg.jellyfin_url, cfg.jellyfin_api_key)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["jellyfin_id", "title", "year", "stream_url", "local_path"])
        for r in rows:
            w.writerow([r["jellyfin_id"], r["title"], r["year"],
                        client.stream_url(r["jellyfin_id"]), r["path"]])
    print(f"manifiesto: {len(rows)} películas -> {args.out}")
    con.close()
    return 0


def cmd_import_gpu(args):
    cfg = _cfg()
    con = _con(cfg)
    n = 0
    with open(args.csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r.get("lang_detected"):
                continue
            db.insert_check(con, "language_checks", {
                "item_id": r["jellyfin_id"], "host": r.get("host", "kaggle-gpu"),
                "method": "whisper_large_gpu", "audio_index": None,
                "lang_tag": None, "lang_detected": r["lang_detected"],
                "dialect": r.get("dialect") or None,
                "probability": float(r["probability"]) if r.get("probability") else None,
                "transcript_sample": r.get("transcript_sample"),
                "error": r.get("error") or None,
                "evidence": json.dumps({"gpu": True, "model": r.get("model", "large-v3")},
                                       ensure_ascii=False)})
            n += 1
    con.commit()
    print(f"importados {n} resultados GPU de idioma")
    con.close()
    return 0


def cmd_browser_evidence(args):
    cfg = _cfg()
    con = _con(cfg)
    row = record_browser_capture(args.id, cfg.host, args.file)
    db.insert_check(con, "platform_checks", row)
    con.commit()
    print(json.dumps(row, ensure_ascii=False, indent=1))
    con.close()
    return 0


def main():
    p = argparse.ArgumentParser(prog="civerplay-verify", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init-db"); s.add_argument("--seed", action="store_true")
    s.set_defaults(fn=cmd_init_db)
    s = sub.add_parser("one"); s.add_argument("--title"); s.add_argument("--id")
    s.add_argument("--lang", choices=["tags", "whisper"], default="tags")
    s.set_defaults(fn=cmd_one)
    s = sub.add_parser("all"); s.add_argument("--parallel", type=int, default=8)
    s.add_argument("--limit", type=int); s.add_argument("--only-pending", action="store_true")
    s.set_defaults(fn=cmd_all)
    s = sub.add_parser("worker"); s.add_argument("--interval", type=int, default=300)
    s.add_argument("--parallel", type=int, default=4); s.add_argument("--once", action="store_true")
    s.set_defaults(fn=cmd_worker)
    s = sub.add_parser("report"); s.add_argument("--only-bad", action="store_true")
    s.add_argument("--format", choices=["table", "csv", "json"], default="table")
    s.set_defaults(fn=cmd_report)
    s = sub.add_parser("query"); s.add_argument("--sql", required=True)
    s.set_defaults(fn=cmd_query)
    s = sub.add_parser("export-manifest"); s.add_argument("--out", required=True)
    s.add_argument("--only-need-lang", action="store_true")
    s.set_defaults(fn=cmd_export_manifest)
    s = sub.add_parser("import-gpu-results"); s.add_argument("--csv", required=True)
    s.set_defaults(fn=cmd_import_gpu)
    s = sub.add_parser("browser-evidence"); s.add_argument("--id", required=True)
    s.add_argument("--file", required=True)
    s.set_defaults(fn=cmd_browser_evidence)

    args = p.parse_args()
    try:
        return args.fn(args)
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
