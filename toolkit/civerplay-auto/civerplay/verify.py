"""Verificacion de UN titulo: nombre/ano/poster/elenco Jellyfin vs TMDB.

Adaptado de verify_tmdb.py (2026-12-09): misma similitud por tokens,
mismos umbrales de poster calibrados (blurhash: <45 OK, 45-60 DUDOSO,
>60 MISMATCH; la misma imagen ya da ~35-39 por lo grueso del blurhash).
Sin PIL, la comparacion de poster se salta (SIN_DATOS) sin fallar.

Veredicto: OK / MISMATCH / SIN_DATOS. Campos FALTA cuando Jellyfin no
tiene poster/elenco/sinopsis y TMDB si: eso es trabajo pendiente, no error.
"""
import io
import math

from .clean import norm, sim, clean_title, title_from_path

_B83 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz#$%*+,-.:;=?@[]^_{|}~"


def _b83_decode(s):
    v = 0
    for ch in s:
        v = v * 83 + _B83.index(ch)
    return v


def _srgb_to_linear(v):
    v = v / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(v):
    v = max(0.0, min(1.0, v))
    return int(round(255 * (v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)))


def blurhash_decode(hash_str, width, height):
    if not hash_str or len(hash_str) < 6:
        return None
    size_flag = _b83_decode(hash_str[0])
    num_y = size_flag // 9 + 1
    num_x = size_flag % 9 + 1
    if len(hash_str) != 4 + 2 * num_x * num_y:
        return None
    max_val = (_b83_decode(hash_str[1]) + 1) / 166.0
    dc = _b83_decode(hash_str[2:6])
    dc_rgb = (_srgb_to_linear(dc >> 16), _srgb_to_linear((dc >> 8) & 255),
              _srgb_to_linear(dc & 255))
    ac = []
    for k in range(num_x * num_y - 1):
        v = _b83_decode(hash_str[6 + 2 * k:8 + 2 * k])
        ac.append((((v // 361) - 9) / 9.0 * max_val,
                   (((v // 19) % 19) - 9) / 9.0 * max_val,
                   ((v % 19) - 9) / 9.0 * max_val))
    pixels = []
    for y in range(height):
        for x in range(width):
            r, g, b = dc_rgb
            for j in range(num_y):
                for i in range(num_x):
                    if i == 0 and j == 0:
                        continue
                    basis = math.cos(math.pi * x * i / width) * math.cos(math.pi * y * j / height)
                    cr, cg, cb = ac[i + j * num_x - 1]
                    r += cr * basis
                    g += cg * basis
                    b += cb * basis
            pixels.append((_linear_to_srgb(r), _linear_to_srgb(g), _linear_to_srgb(b)))
    return pixels


def poster_diff(blurhash_str, img_bytes, w=8, h=6):
    try:
        from PIL import Image
        bh = blurhash_decode(blurhash_str, w, h)
        if bh is None:
            return None
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB").resize((w, h))
        px = list(im.getdata())
        tot = 0
        for (r1, g1, b1), (r2, g2, b2) in zip(bh, px):
            tot += abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2)
        return round(tot / (w * h * 3), 1)
    except Exception:
        return None


def match_tmdb(name, year, tmdb, saved_tmdb_id=None):
    """Devuelve (pelicula_tmdb|None, via). Prioridad: id guardado > semilla > busqueda."""
    if saved_tmdb_id:
        m = tmdb.movie(saved_tmdb_id)
        if m:
            return m, "id_guardado"
    # Semilla de la curacion: titulo ya matcheado, cero llamadas a TMDB.
    seed = None
    if hasattr(tmdb, "seed_lookup"):
        q0, _ = clean_title(name)
        seed = tmdb.seed_lookup(norm(q0)) or tmdb.seed_lookup(norm(name))
    if seed and seed.get("tmdb_id"):
        # La semilla viene de "primer resultado" de la curacion: puede ser
        # un falso positivo. Mismo umbral que la busqueda en vivo (sim>=0.55,
        # +0.15 si coincide el ano); si no pasa, se ignora y decide TMDB.
        s_seed = max(sim(name, seed.get("tmdb_title") or ""),
                     sim(name, seed.get("tmdb_original_title") or ""))
        y_seed = str(seed.get("tmdb_year") or "")
        if y_seed and year and y_seed == str(year):
            s_seed += 0.15
        if s_seed < 0.55:
            return None, ""
        m = tmdb.movie(seed["tmdb_id"])
        if m:
            return m, "semilla+cache"
        # Sin cache del detalle (modo offline): reconstruir minimo desde la semilla.
        y = str(seed.get("tmdb_year") or year or "")
        return {"id": seed["tmdb_id"], "title": seed.get("tmdb_title") or "",
                "original_title": seed.get("tmdb_original_title") or "",
                "release_date": (y + "-01-01") if y else "",
                "poster_path": None}, "semilla"
    if year and year == year:  # busqueda con ano primero (mas precisa)
        pass
    q, qyear = clean_title(name)
    if not q:
        q, qyear = title_from_path(name)
    if not q:
        return None, ""
    for y in ([year, qyear] if year or qyear else [None]):
        if y is None and (year or qyear):
            continue
        results = tmdb.search_movie(q, y)
        best, best_s = None, 0.0
        for cand in results[:5]:
            s = max(sim(name, cand.get("title", "")),
                    sim(name, cand.get("original_title", "")))
            if cand.get("release_date", "")[:4] == str(y or year or qyear):
                s += 0.15
            if s > best_s:
                best, best_s = cand, s
        if best and best_s >= 0.55:
            m = tmdb.movie(best["id"])
            if m:
                return m, "busqueda"
    return None, ""


def verify_one(name, year, tmdb, saved_tmdb_id=None, has_poster=False,
               blurhash=None, cast=None, has_overview=False):
    """Verifica un titulo. Devuelve dict con veredicto y estado por campo."""
    cast = cast or []
    r = {"nombre": name, "ano": year, "veredicto": "SIN_DATOS",
         "nombre_status": "SIN_DATOS", "ano_status": "SIN_DATOS",
         "poster_status": "FALTA" if not has_poster else "SIN_DATOS",
         "elenco_status": "FALTA" if not cast else "SIN_DATOS",
         "sinopsis_status": "FALTA" if not has_overview else "OK",
         "tmdb_id": "", "tmdb_titulo": "", "tmdb_ano": "",
         "tmdb_tiene_poster": "", "tmdb_elenco_top": "",
         "poster_diff": "", "razon": "", "correccion": "",
         "nombre_limpio": "", "nombre_canonico": ""}
    clean, cyear = clean_title(name)
    r["nombre_limpio"] = clean
    y = year or cyear
    r["nombre_canonico"] = ("%s (%d)" % (clean, y)) if (clean and y) else clean

    movie, via = match_tmdb(name, year, tmdb, saved_tmdb_id)
    if not movie:
        r["razon"] = "Sin TmdbId guardado y sin coincidencia en TMDB por titulo/ano"
        r["correccion"] = "Corregir nombre (sugerido: '%s') y re-escanear; o Identify manual" % r["nombre_canonico"]
        return r
    t_title = movie.get("title") or ""
    t_orig = movie.get("original_title") or ""
    t_year = (movie.get("release_date") or "")[:4]
    t_year = int(t_year) if t_year.isdigit() else None
    r["tmdb_id"] = str(movie.get("id"))
    r["tmdb_titulo"] = t_title
    r["tmdb_ano"] = t_year if t_year else ""
    r["tmdb_tiene_poster"] = bool(movie.get("poster_path"))
    problems, fixes = [], []
    s_title = max(sim(name, t_title), sim(name, t_orig))
    if s_title >= 0.55:
        r["nombre_status"] = "OK"
    else:
        r["nombre_status"] = "MISMATCH"
        if year and t_year and year == t_year:
            problems.append("NOMBRE_ALIAS: Jellyfin '%s' vs TMDB '%s' (sim=%.2f); mismo ano %d" % (name, t_title, s_title, year))
            fixes.append("Verificar alias: en TMDB es '%s' (%d)" % (t_title, t_year))
        else:
            problems.append("NOMBRE: Jellyfin '%s' no corresponde a TMDB '%s' (sim=%.2f)" % (name, t_title, s_title))
            fixes.append("Renombrar a '%s'%s" % (t_title, " (%d)" % t_year if t_year else ""))
    if year and t_year:
        if year == t_year:
            r["ano_status"] = "OK"
        else:
            r["ano_status"] = "MISMATCH"
            problems.append("ANO: Jellyfin %d vs TMDB %d" % (year, t_year))
            fixes.append("Corregir ano a %d" % t_year)
    elif year or t_year:
        r["ano_status"] = "FALTA"
    if r["tmdb_tiene_poster"] and not has_poster:
        r["poster_status"] = "FALTA"
    elif r["tmdb_tiene_poster"] and has_poster and blurhash:
        img = tmdb.poster_bytes(movie.get("poster_path"))
        diff = poster_diff(blurhash, img) if img else None
        r["poster_diff"] = diff if diff is not None else ""
        if diff is None:
            r["poster_status"] = "SIN_DATOS"
        elif diff < 45:
            r["poster_status"] = "OK"
        elif diff <= 60:
            r["poster_status"] = "DUDOSO"
            problems.append("POSTER_DUDOSO: caratula difiere del poster TMDB (diff %s/255)" % diff)
            fixes.append("Revisar caratula contra TMDB id %s" % r["tmdb_id"])
        else:
            r["poster_status"] = "MISMATCH"
            problems.append("POSTER: caratula NO corresponde al poster TMDB '%s' (diff %s/255)" % (t_title, diff))
            fixes.append("Borrar caratula y descargar poster de TMDB id %s" % r["tmdb_id"])
    elif r["tmdb_tiene_poster"] and has_poster and not blurhash:
        r["poster_status"] = "SIN_DATOS"
    if cast:
        credits = tmdb.credits(r["tmdb_id"])
        tm_cast = [c.get("name") for c in (credits or {}).get("cast", [])[:10]] if credits else []
        r["tmdb_elenco_top"] = ";".join(tm_cast[:5])
        if not tm_cast:
            r["elenco_status"] = "SIN_DATOS"
        else:
            overlap = len(set(map(norm, cast)) & set(map(norm, tm_cast)))
            if overlap == 0:
                r["elenco_status"] = "MISMATCH"
                problems.append("ELENCO: Jellyfin (%s) no coincide con TMDB (%s)" % (", ".join(cast[:3]), ", ".join(tm_cast[:3])))
                fixes.append("Re-identificar en TMDB id %s y refrescar elenco" % r["tmdb_id"])
            elif overlap < max(1, len(cast) // 2):
                r["elenco_status"] = "DUDOSO"
                problems.append("ELENCO_PARCIAL: solo %d/%d actores coinciden con TMDB" % (overlap, len(cast)))
                fixes.append("Refrescar elenco desde TMDB id %s" % r["tmdb_id"])
            else:
                r["elenco_status"] = "OK"
    if any(s == "MISMATCH" for s in (r["nombre_status"], r["ano_status"],
                                     r["poster_status"], r["elenco_status"])):
        r["veredicto"] = "MISMATCH"
    elif r["nombre_status"] == "OK":
        r["veredicto"] = "OK"
        faltan = [k for k, s in (("poster", r["poster_status"]),
                                 ("elenco", r["elenco_status"]),
                                 ("sinopsis", r["sinopsis_status"])) if s == "FALTA"]
        r["razon"] = "Titulo/ano coinciden con TMDB id %s (via %s)%s" % (
            r["tmdb_id"], via, ("; FALTA en Jellyfin: " + ", ".join(faltan)) if faltan else "")
    else:
        r["veredicto"] = "SIN_DATOS"
        r["razon"] = " | ".join(problems) + " (via TMDB: %s)" % via if problems else r["razon"]
    if problems:
        r["razon"] = " | ".join(problems) + " (via TMDB: %s)" % via
        r["correccion"] = "; ".join(fixes)
    return r
