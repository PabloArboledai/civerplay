"""Limpieza canonica de nombres de peliculas — CiverPlay Auto.

Reglas (orden Rubén 2026-12-09): cada pelicula debe tener nombre correcto,
sin caracteres raros, sin empezar con numeros, y en forma "Nombre (Ano)".
La limpieza es SOLO en memoria / en reportes: nunca renombra archivos ni
toca la BD viva. El nombre limpio es la llave para el match TMDB.

Hereda y unifica la limpieza de la curacion 2026-12-09 (tmdb_pass2/3_lenovo.py)
y de verify_tmdb.py (norm/title_from_path).
"""
import re
import unicodedata

QUALITY = (
    r"1080p|720p|2160p|4k|480p|dvdrip|bluray|brrip|web-?dl|webrip|hdtv|hevc|"
    r"x264|x265|dvd|mp4|hdr|atmos|truehd|dts|aac|extended|unrated|remastered|"
    r"directors cut|latino|castellano|subtitulada|dual"
)
JUNK_TAIL = (
    r"online\s+gratis.*$|cuevana.*$|ver\s+.*online.*$|"
    r"pelicula\s+completa.*$|peliculas?\s+(cristianas|complet[ao]s?).*"
)
LEADING_NUM = re.compile(r"^(\d{1,4}[\s\-._]+)+")
CATALOG_PREFIX = re.compile(r"^(umc|upc|vol\.?|n\.?o\.?|no\.?)\s*\d+\s+", re.I)


def _strip_accents(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def norm(s):
    """Normalizacion para comparar/matchear (conserva unicode: cirilico, CJK)."""
    if not s:
        return ""
    s = _strip_accents(s).lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\[.*?\]", " ", s)
    s = re.sub(r"[^\w ]", " ", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(
        r"\b(1080p|720p|2160p|4k|bluray|brrip|webrip|web-dl|hdr|extended|"
        r"unrated|directors cut|remastered|latino|castellano|subtitulada|dual)\b",
        " ", s)
    return re.sub(r"\s+", " ", s).strip()


def sim(a, b):
    """Similitud por tokens 0..1 (misma formula que verify_tmdb.py)."""
    ta, tb = set(norm(a).split()), set(norm(b).split())
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    j = inter / len(ta | tb)
    c = inter / min(len(ta), len(tb))
    return max(j, 0.7 * c + 0.3 * j)


def clean_title(raw):
    """Devuelve (nombre_limpio, ano|None).

    - Quita ✔/✅, puntos/guiones bajos como separadores, "0" como separador.
    - Quita prefijo numerico / de catalogo / guion / punto inicial.
    - Quita colas de basura ("Ver ... Online Gratis", "Cuevana", "Parte N").
    - Quita tags de calidad/idioma y leetspeak ("0bl!v!on" -> "Oblivion").
    - Extrae el ano (19xx/20xx) y lo deja fuera del nombre.
    """
    s = raw or ""
    s = s.replace("✔", " ").replace("✅", " ")
    s = s.replace(".", " ").replace("_", " ")
    # Ano PRIMERO: los paréntesis se quitan después y "(1997)" se perdería.
    m = re.search(r"\b(19\d{2}|20\d{2})\b", s)
    year = int(m.group(1)) if m else None
    if m:
        s = s[:m.start()].rstrip()
        if s.endswith("("):  # ano dentro de paréntesis: "Titanic (1997)"
            s = s[:-1].rstrip()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"\s+-\s+", " ", s)  # guion separador (no intra-palabra)
    s = re.sub(r"^[\-\s'\"\.]+", "", s)
    s = re.sub(r"^ver\s+", "", s, flags=re.I)
    s = re.sub(JUNK_TAIL, "", s, flags=re.I)
    s = CATALOG_PREFIX.sub("", s)
    s = LEADING_NUM.sub("", s)
    # Leetspeak y "0" separador: si tras el 0 vienen DOS consonantes, el 0
    # es una O ("0bl!v!on" -> "oblivion"); si no, es separador y se tira
    # ("0guardianes" -> "guardianes", "0de" -> "de", "0la" -> "la").
    toks = []
    for t in s.split():
        if t == "0":
            continue
        if re.match(r"^0[^aeiouAEIOU][^aeiouAEIOU]", t):
            t = "o" + t[1:]
        elif t.startswith("0") and len(t) > 1:
            t = t[1:]
        if "!" in t and re.search(r"[a-z]![a-z]", t, re.I):
            t = t.replace("!", "i")
        toks.append(t)
    s = " ".join(toks)
    s = re.sub(r"\s+parte\s+\d+\s*$", "", s, flags=re.I)
    s = re.sub(r"\b(%s)\b" % QUALITY, " ", s, flags=re.I)
    s = re.sub(r"\blatino$", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -.:")
    s = re.sub(r"^[\-\s'\"\.]+", "", s)
    return s, year


def canonical_name(name, year):
    """Forma canonica 'Nombre (Ano)' — sin prefijo numerico ni caracteres raros."""
    n, y = clean_title(name)
    if year and not y:
        y = year
    if not n:
        return ""
    return "%s (%d)" % (n, y) if y else n


def title_from_path(path):
    """Nombre + ano desde la ruta del archivo (fallback si la BD no da nombre)."""
    import os
    base = os.path.basename(path or "")
    base = re.sub(r"\.[^.]{2,4}$", "", base)
    return clean_title(base)


def is_dirty(name):
    """True si el nombre en Jellyfin viola las reglas (numero inicial, raro)."""
    if not name:
        return True
    if re.match(r"^[\d\-._\s]", name):
        return True
    if any(ch in name for ch in "✔✅"):
        return True
    if re.search(r"\b(ver\b.*online|cuevana|online gratis)\b", name, re.I):
        return True
    if re.search(r"\.(mp4|mkv|avi)\b", name, re.I):
        return True
    if re.search(r"\b(1080p|720p|2160p|4k|bluray|web-dl)\b", name, re.I):
        return True
    return False
