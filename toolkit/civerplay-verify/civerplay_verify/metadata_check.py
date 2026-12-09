"""Verificación de METADATOS: nombre/año/póster/elenco correctos y en español.

Reutiliza la verificación TMDB ya hecha en ~/workspace/jellyfin-verify/
(verify_tmdb.py, corrida 2026-12-09: 4.093 títulos únicos, OK 1.074,
MISMATCH 174, SIN_DATOS 2.845) — sus resultados se importan con
`civerplay-verify seed`. La verificación EN VIVO aquí es ligera:
  * nombre/año: Jellyfin vs TMDB search con language=es-MX.
  * póster: ¿tiene carátula? ¿es póster 2:3 o fotograma 16:9?
  * elenco: ¿hay actores guardados?
  * overview_es: ¿la sinopsis está en español? (heurística de stopwords;
    TMDB es-MX devuelve overview en español cuando existe).
La comparación fina por blurhash vive en verify_tmdb.py y no se duplica.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

TMDB = "https://api.themoviedb.org/3"

ES_STOPWORDS = set("""el la los las de en y a un una es que por para con no se su al lo
como más pero sus le ya o esto mi qué sin sobre también me hasta donde quien
desde todo nos durante uno les ni contra eso ante ellos e esto mi antes
algunos qué yo otro otras otra él tanto esa estos mucho quienes nada muchos
cual poco ella estar estas algunas algo nosotros mi mis tu te ti tu tus te
se si sí""".split())


def overview_is_spanish(text):
    if not text or len(text) < 20:
        return None, None
    words = re.findall(r"[a-záéíóúñü]+", text.lower())
    if len(words) < 5:
        return None, None
    hits = sum(1 for w in words if w in ES_STOPWORDS)
    ratio = hits / len(words)
    return (1 if ratio >= 0.15 else 0), round(ratio, 3)


def tmdb_search(api_key, title, year=None, lang="es-MX"):
    params = {"api_key": api_key, "query": title, "language": lang,
              "include_adult": "false"}
    if year:
        params["year"] = year
    url = TMDB + "/search/movie?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}"}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def check_metadata(cfg, item):
    """Devuelve dict para metadata_checks. Sin TMDB_API_KEY solo verifica
    lo que Jellyfin ya guarda (póster/elenco/overview en español)."""
    row = {"item_id": item["jellyfin_id"], "host": cfg.host, "method": "jellyfin_snapshot",
           "nombre_ok": None, "ano_ok": None, "poster_ok": None, "poster_status": None,
           "elenco_ok": None, "overview_es": None, "overview_lang": None,
           "tmdb_id": item.get("tmdb_id"), "tmdb_title": None, "tmdb_year": None,
           "verdict": "SIN_DATOS", "reason": None, "evidence": None}
    ev = {}
    # Póster: ¿tiene? (la distinción póster-vs-fotograma está en verify_tmdb.py)
    row["poster_ok"] = 1 if item.get("has_poster") else 0
    row["poster_status"] = "OK" if item.get("has_poster") else "FALTA"
    # Elenco
    cast = item.get("cast") or []
    row["elenco_ok"] = 1 if cast else 0
    # Overview en español
    ov = item.get("overview")
    es, ratio = overview_is_spanish(ov or "")
    row["overview_es"] = es
    row["overview_lang"] = "es" if es == 1 else ("otro" if es == 0 else None)
    ev["overview_ratio_es"] = ratio
    ev["cast_n"] = len(cast)

    if cfg.tmdb_api_key and item.get("title"):
        data = tmdb_search(cfg.tmdb_api_key, item["title"], item.get("year"))
        if "error" in data:
            row.update(verdict="ERROR", reason=f"TMDB: {data['error']}")
        elif data.get("results"):
            best = data["results"][0]
            row["method"] = "tmdb_es"
            row["tmdb_id"] = best.get("id")
            row["tmdb_title"] = best.get("title")
            row["tmdb_year"] = int((best.get("release_date") or "0")[:4] or 0) or None
            row["nombre_ok"] = 1 if _similar(item["title"], best.get("title", "")) else 0
            row["ano_ok"] = 1 if (not item.get("year") or not row["tmdb_year"]
                                  or item["year"] == row["tmdb_year"]) else 0
            tmdb_ov_es, _ = overview_is_spanish(best.get("overview") or "")
            if tmdb_ov_es == 1:
                row["overview_es"] = 1
                row["overview_lang"] = "es"
            ev["tmdb_overview"] = (best.get("overview") or "")[:120]
            bad = [k for k in ("nombre_ok", "ano_ok") if row[k] == 0]
            row["verdict"] = "MISMATCH" if bad else "OK"
            row["reason"] = ("TMDB es-MX: " + (", ".join(bad) if bad else "título/año coinciden"))
        else:
            row.update(verdict="SIN_DATOS",
                       reason="TMDB no devuelve nada fiable por ese título/año")
    else:
        row["reason"] = ("sin TMDB_API_KEY: solo póster/elenco/overview local; "
                         "veredicto fino en ~/workspace/jellyfin-verify/results/")
    row["evidence"] = json.dumps(ev, ensure_ascii=False)
    return row


def _similar(a, b):
    def toks(s):
        return set(re.findall(r"[a-z0-9áéíóúñü]+", (s or "").lower()))
    ta, tb = toks(a), toks(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / max(len(ta), len(tb)) >= 0.5
