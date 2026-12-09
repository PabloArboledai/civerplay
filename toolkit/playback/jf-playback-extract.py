#!/usr/bin/env python3
"""Etapa A: extraccion fresca (solo lectura) de peliculas Jellyfin en Lenovo.
Copia jellyfin.db a D:\\Temp\\jf-playback\\dbcopy y vuelca movies de los 3
montes (nubeplay7, calamaro, fer) a fresh-movies.json. No toca Jellyfin.
"""
import sqlite3, json, os, shutil, sys
from datetime import datetime
from collections import Counter

SRC_DB = r"D:\civer_media\data\data\jellyfin.db"
SRC_WAL = r"D:\civer_media\data\data\jellyfin.db-wal"
OUTDIR = r"D:\Temp\jf-playback\dbcopy"
OUTJSON = r"D:\Temp\jf-playback\fresh-movies.json"

os.makedirs(OUTDIR, exist_ok=True)
for src, dst in ((SRC_DB, OUTDIR + r"\jellyfin.db"), (SRC_WAL, OUTDIR + r"\jellyfin.db-wal")):
    try:
        shutil.copyfile(src, dst)
        print("COPY-OK", dst, os.path.getsize(dst), flush=True)
    except Exception as e:
        print("COPY-FAIL", src, repr(e), flush=True)

con = sqlite3.connect("file:%s?mode=ro" % (OUTDIR + r"\jellyfin.db"), uri=True, timeout=30)
con.row_factory = sqlite3.Row
libs = {r["Id"]: r["Name"] for r in con.execute(
    "SELECT Id, Name FROM BaseItems WHERE Type LIKE '%CollectionFolder'")}
print("LIBS", libs, flush=True)
movies = [dict(r) for r in con.execute(
    """SELECT Id, Name, OriginalTitle, ProductionYear, Path, TopParentId,
              DateLastRefreshed, RunTimeTicks, Overview
       FROM BaseItems WHERE Type='MediaBrowser.Controller.Entities.Movies.Movie'""")]
print("MOVIES-TOTAL", len(movies), flush=True)
imgs = {}
for r in con.execute("SELECT ItemId, ImageType FROM BaseItemImageInfos"):
    imgs.setdefault(r[0], []).append(r[1])
prov = {}
for r in con.execute("SELECT ItemId, ProviderId, ProviderValue FROM BaseItemProviders"):
    prov.setdefault(r[0], {})[r[1]] = r[2]
users = [(r[0], r[1]) for r in con.execute("SELECT Id, Username FROM Users")]
print("USERS", [(u[1], u[0][:8]) for u in users], flush=True)
keys = [(r[0], len(r[1] or "")) for r in con.execute("SELECT Name, AccessToken FROM ApiKeys")]
print("APIKEYS", keys, flush=True)

def mount_of(p):
    for k in ("cloud_movies_nubeplay7", "cloud_movies_calamaro", "cloud_movies_fer",
              "cloud_movies_miguel", "cloud_movies"):
        if ("\\" + k + "\\") in p or p.startswith("C:\\media\\" + k):
            return k
    return "other:" + (p.split("\\")[2] if len(p.split("\\")) > 2 else p)

out = []
for m in movies:
    mid = m["Id"]
    out.append({
        "id": mid, "library": libs.get(m["TopParentId"], m["TopParentId"]),
        "name": m["Name"], "original_title": m["OriginalTitle"], "year": m["ProductionYear"],
        "path": m["Path"], "mount": mount_of(m["Path"] or ""),
        "has_poster": any(t == 0 for t in imgs.get(mid, [])),
        "images": imgs.get(mid, []),
        "tmdb": prov.get(mid, {}).get("Tmdb"),
        "runtime_ticks": m["RunTimeTicks"],
        "refreshed": m["DateLastRefreshed"],
    })
print("PER-MOUNT", dict(Counter(o["mount"] for o in out)), flush=True)
print("PER-LIB", dict(Counter(o["library"] for o in out)), flush=True)
for k in ("cloud_movies_nubeplay7", "cloud_movies_calamaro", "cloud_movies_fer"):
    sub = [o for o in out if o["mount"] == k]
    print("MOUNT", k, "n=", len(sub), "poster=", sum(1 for o in sub if o["has_poster"]),
          "tmdb=", sum(1 for o in sub if o["tmdb"]), "years=",
          sorted(set(o["year"] for o in sub if o["year"]))[:5], "...",
          sorted(set(o["year"] for o in sub if o["year"]))[-5:], flush=True)
with open(OUTJSON, "w", encoding="utf-8") as f:
    json.dump({"extracted_at": datetime.now().isoformat(), "movies": out}, f, ensure_ascii=False)
print("WROTE", OUTJSON, os.path.getsize(OUTJSON), flush=True)
con.close()
