"""Servicio continuo (worker): verifica en tiempo real, en bucle.

Cada ciclo: toma los ítems pendientes (sin veredicto de plataforma) y los
que llevan más de --recheck-hours sin re-verificar, los verifica en
paralelo con ThreadPoolExecutor y escribe en la BD. No toca Jellyfin
(solo lectura por API) ni las bibliotecas. Pensado para correr en Lenovo
(donde la plataforma y H:\\ son locales) o en esta VM (modo snapshot +
plataforma por API pública).

Uso:  civerplay-verify worker [--interval 300] [--parallel 4] [--once]
Logs: ~/workspace/civerplay-verify/logs/worker.log
"""
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import db
from .config import Config
from .verify import verify_one

LOGDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")


def setup_logging():
    os.makedirs(LOGDIR, exist_ok=True)
    logging.basicConfig(
        filename=os.path.join(LOGDIR, "worker.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s")
    return logging.getLogger("civerplay-worker")


def run_cycle(cfg, con, parallel=4, limit=None, recheck_hours=24):
    """Un ciclo: verifica pendientes + re-verifica los viejos. Devuelve conteo."""
    log = logging.getLogger("civerplay-worker")
    rows = con.execute(
        """SELECT i.* FROM items i
           WHERE NOT EXISTS (SELECT 1 FROM platform_checks p WHERE p.item_id=i.jellyfin_id
                             AND p.reproduce_en_plataforma IS NOT NULL)
              OR (SELECT MAX(checked_at) FROM platform_checks p WHERE p.item_id=i.jellyfin_id)
                 < datetime('now', ?)
           ORDER BY i.title""", (f"-{recheck_hours} hours",)).fetchall()
    if limit:
        rows = rows[:limit]
    log.info("ciclo: %d items a verificar", len(rows))
    ok = fail = unknown = 0
    # Cada hilo abre su propia conexión (SQLite no comparte conexiones entre hilos).
    def work(row):
        c = db.connect(cfg.db_path)
        try:
            return verify_one(cfg, c, row)
        finally:
            c.close()
    with ThreadPoolExecutor(max_workers=parallel) as ex:
        for out in as_completed([ex.submit(work, r) for r in rows]):
            try:
                r = out.result()
            except Exception as e:
                log.exception("error verificando item: %s", e)
                fail += 1
                continue
            if r.get("plataforma") == 1:
                ok += 1
            elif r.get("plataforma") == 0:
                fail += 1
            else:
                unknown += 1
    log.info("ciclo terminado: plataforma OK=%d FALLO=%d SIN_VERIFICAR=%d", ok, fail, unknown)
    return {"total": len(rows), "ok": ok, "fail": fail, "unknown": unknown}


def run_worker(cfg, interval=300, parallel=4, once=False, recheck_hours=24):
    log = setup_logging()
    log.info("worker arranca host=%s db=%s intervalo=%ss paralelo=%d",
             cfg.host, cfg.db_path, interval, parallel)
    while True:
        con = db.connect(cfg.db_path)
        try:
            run_cycle(cfg, con, parallel=parallel, recheck_hours=recheck_hours)
        except Exception:
            log.exception("ciclo falló")
        finally:
            con.close()
        if once:
            break
        time.sleep(interval)
