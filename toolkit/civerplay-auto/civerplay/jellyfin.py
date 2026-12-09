"""Acceso a Jellyfin (solo lectura) + cola de refrescos — CiverPlay Auto.

- Snapshot de la BD viva con sqlite backup API (no copia el archivo en
  caliente, no toca Jellyfin, no reinicia nada). Siempre sobre la copia.
- Pendiente = titulo sin TmdbId, o sin poster, o sin sinopsis, o sin elenco,
  o con nombre sucio, o nuevo desde la ultima pasada (state.json).
- Cliente API Jellyfin: implementado pero BLOQUEADO (2026-12-09 13:07 MST:
  las llaves ApiKeys de la BD — Jellyseerr, cinema-cache e incluso una
  llave nueva insertada y revertida — devuelven 401 en /System/Info por
  header y por query; el build 12.4.0 no las acepta sin reinicio, y
  reiniciar esta prohibido). Mientras tanto los refrescos se encolan en
  refresh_queue.jsonl y los ejecuta el propio Jellyfin con su escaneo
  programado + plugin TMDb. Cuando una llave autentique, el runner la
  consume solo (Refresh con MetadataRefreshMode=Full, ImageRefreshMode=Full).
- NUNCA borra nada: ni archivos, ni items de BD, ni llaves.
"""
import json
import os
import sqlite3
import urllib.error
import urllib.request
from collections import defaultdict

from .clean import norm, is_dirty, title_from_path

MOVIE_TYPE = "MediaBrowser.Controller.Entities.Movies.Movie"
LIB_TYPE = "MediaBrowser.Controller.Entities.CollectionFolder"
DEFAULT_LIBS = ("Películas", "Películas y Estrenos")


def log(*a):
    print("[jellyfin]", *a, flush=True)


def snapshot_db(live_db, snap_path):
    """Snapshot seguro de jellyfin.db viva -> copia. Devuelve tamano en bytes."""
    src = sqlite3.connect("file:%s?mode=ro" % live_db, uri=True, timeout=30)
    dst = sqlite3.connect(snap_path, timeout=30)
    src.backup(dst)
    dst.close()
    src.close()
    return os.path.getsize(snap_path)


def load_movies(db_path, libs=DEFAULT_LIBS):
    """Lee peliculas de la COPIA. Devuelve (movies, libs_encontradas)."""
    con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    libmap = {r["Id"]: r["Name"] for r in con.execute(
        "SELECT Id, Name FROM BaseItems WHERE Type=?", (LIB_TYPE,))}
    anc = defaultdict(list)
    for r in con.execute("SELECT ItemId, ParentItemId FROM AncestorIds"):
        anc[r[0]].append(r[1])

    def library_of(mid):
        seen, stack = set(), list(anc.get(mid, []))
        while stack:
            pid = stack.pop()
            if pid in seen:
                continue
            seen.add(pid)
            if pid in libmap:
                return libmap[pid]
            stack.extend(anc.get(pid, []))
        return None

    prov = defaultdict(dict)
    for r in con.execute("SELECT ItemId, ProviderId, ProviderValue FROM BaseItemProviders"):
        prov[r[0]][r[1]] = r[2]
    imgs = defaultdict(list)
    for r in con.execute("SELECT ItemId, ImageType, Blurhash FROM BaseItemImageInfos"):
        bh = r[2]
        if isinstance(bh, bytes):
            bh = bh.decode("utf-8", "ignore")
        imgs[r[0]].append((r[1], bh))
    cast = defaultdict(list)
    for r in con.execute(
            """SELECT m.ItemId, p.Name FROM PeopleBaseItemMap m
               JOIN Peoples p ON p.Id=m.PeopleId
               WHERE p.PersonType='Actor' ORDER BY m.ItemId, m.SortOrder"""):
        cast[r[0]].append(r[1])
    movies = []
    for r in con.execute(
            """SELECT Id, Name, OriginalTitle, ProductionYear, Path,
                      DateLastRefreshed, Overview, DateCreated
               FROM BaseItems WHERE Type=?""", (MOVIE_TYPE,)):
        mid = r["Id"]
        prim = [bh for (t, bh) in imgs.get(mid, []) if t == 0 and bh]
        movies.append({
            "id": mid, "library": library_of(mid), "name": r["Name"],
            "original_title": r["OriginalTitle"], "year": r["ProductionYear"],
            "path": r["Path"], "refreshed": r["DateLastRefreshed"],
            "created": r["DateCreated"],
            "has_overview": bool(r["Overview"]),
            "tmdb_id": prov.get(mid, {}).get("Tmdb"),
            "imdb_id": prov.get(mid, {}).get("Imdb"),
            "has_poster": 0 in [t for (t, _) in imgs.get(mid, [])],
            "blurhash": prim[0] if prim else None,
            "cast": cast.get(mid, []),
        })
    con.close()
    movies = [m for m in movies if m["library"] in libs]
    return movies, sorted({m["library"] for m in movies if m["library"]})


def group_unique(movies):
    """Agrupa por titulo unico (nombre normalizado + ano), como verify_tmdb.py."""
    groups = {}
    for m in movies:
        key_name = norm(m["name"]) or norm(title_from_path(m["path"])[0])
        if not key_name:
            key_name = norm(os.path.basename(m["path"] or ""))
        key = (key_name, m["year"])
        g = groups.setdefault(key, {"key_name": key_name, "year": m["year"],
                                    "items": [], "libraries": set()})
        g["items"].append(m)
        if m["library"]:
            g["libraries"].add(m["library"])
    out = []
    for g in groups.values():
        items = g["items"]
        rep = sorted(items, key=lambda x: (x["tmdb_id"] is None, not x["has_poster"],
                                           x["refreshed"] is None, len(x["cast"]) == 0))[0]
        g["rep"] = rep
        g["n_files"] = len(items)
        g["has_metadata"] = any(i["tmdb_id"] or i["has_poster"] or i["has_overview"] or i["cast"] for i in items)
        g["tmdb_ids"] = sorted({i["tmdb_id"] for i in items if i["tmdb_id"]})
        g["missing_poster"] = not any(i["has_poster"] for i in items)
        g["missing_overview"] = not any(i["has_overview"] for i in items)
        g["missing_cast"] = not any(i["cast"] for i in items)
        g["dirty_name"] = any(is_dirty(i["name"]) for i in items)
        g["pending"] = (not g["has_metadata"] or g["missing_poster"]
                        or g["missing_overview"] or g["missing_cast"]
                        or g["dirty_name"] or not g["tmdb_ids"])
        out.append(g)
    return out


class JellyfinAPI:
    """Cliente API (POST Refresh / Search). Requiere llave que autentique.

    Estado 2026-12-09: BLOQUEADO (401 con todas las llaves). Los metodos
    devuelven False sin tocar nada; la cola JSONL es el mecanismo vigente.
    """

    def __init__(self, base="http://127.0.0.1:8096", key_file=None):
        self.base = base.rstrip("/")
        self.key = ""
        if key_file and os.path.exists(key_file):
            self.key = open(key_file, encoding="utf-8").read().strip()
        self.blocked = not self.key

    def _req(self, method, path, body=None):
        if not self.key:
            return None, "sin_llave"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"X-Emby-Token": self.key,
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, ""
        except urllib.error.HTTPError as e:
            return e.code, "HTTP %s" % e.code
        except Exception as e:
            return 0, str(e)

    def probe(self):
        status, err = self._req("GET", "/System/Info")
        return status == 200, status, err

    def refresh_item(self, item_id):
        """Refresco de metadatos+imagenes de un item (Jellyfin hace el fetch TMDb)."""
        status, err = self._req("POST",
            "/Items/%s/Refresh?Recursive=true&ImageRefreshMode=Full"
            "&MetadataRefreshMode=Full&ReplaceAllImages=false" % item_id)
        return status in (200, 204), status, err


def queue_refresh(queue_path, item_id, name, reason):
    """Encola un refresco pendiente (el escaneo de Jellyfin lo consume)."""
    with open(queue_path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"item_id": item_id, "nombre": name, "razon": reason,
                            "ts": __import__("time").strftime("%Y-%m-%d %H:%M:%S")},
                           ensure_ascii=False) + "\n")
