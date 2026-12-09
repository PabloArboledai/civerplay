#!/usr/bin/env python3
"""Diagnostico rapido: tipos en BaseItems, tablas, auth Jellyfin. No imprime tokens."""
import sqlite3, json, urllib.request, urllib.error

DB = r"D:\civer_media\data\data\jellyfin.db"
BASE = "http://127.0.0.1:8096"
con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=30)
con.text_factory = lambda b: b.decode("utf-8", "replace")
print("TABLES:", [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
print("BY-TYPE:", con.execute("SELECT Type, COUNT(*) FROM BaseItems GROUP BY Type ORDER BY 2 DESC LIMIT 12").fetchall())
print("MOVIE-LIKE:", con.execute("SELECT COUNT(*) FROM BaseItems WHERE Type LIKE '%Movie%'").fetchone())
lib = con.execute("SELECT Id, Name FROM BaseItems WHERE Name='Películas y Estrenos'").fetchone()
print("LIB:", lib)
lid = lib[0]
print("MOVIES TopParentId=? :", con.execute(
    "SELECT COUNT(*) FROM BaseItems WHERE Type='MediaBrowser.Controller.Entities.Movies.Movie' AND TopParentId=?", (lid,)).fetchone())
print("MOVIES TopParentId str-cast:", con.execute(
    "SELECT COUNT(*) FROM BaseItems WHERE Type='MediaBrowser.Controller.Entities.Movies.Movie' AND CAST(TopParentId AS TEXT)=?", (lid,)).fetchone())
rows = con.execute("SELECT Id, Name, TopParentId, Path FROM BaseItems WHERE Type LIKE '%Movie%' LIMIT 3").fetchall()
for r in rows:
    print("ROW:", r[0], "|", r[1], "| TopParentId=", repr(r[2]), "|", (r[3] or "")[:80])
print("Id type:", type(lib[0]), "TopParentId type:", type(rows[0][2]) if rows else None)
print("COLS BaseItems:", [r[1] for r in con.execute("PRAGMA table_info(BaseItems)")][:30])
keys = con.execute("SELECT Name, LENGTH(AccessToken) FROM ApiKeys").fetchall()
print("KEYS (name,len):", keys)
tok = con.execute("SELECT AccessToken FROM ApiKeys WHERE Name='cinema-cache'").fetchone()[0]
print("TOKEN len:", len(tok), "starts:", tok[:2], "ends:", tok[-2:])

def get(url, headers):
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return "ERR:%s" % e

h_emby = {"X-Emby-Authorization": 'MediaBrowser Client="pb", Device="pb", DeviceId="pb-01", Version="1", Token="%s"' % tok}
h_auth = {"Authorization": 'MediaBrowser Client="pb", Device="pb", DeviceId="pb-01", Version="1", Token="%s"' % tok}
h_tok = {"X-MediaBrowser-Token": tok}
print("AUTH X-Emby-Authorization /System/Info:", get(BASE + "/System/Info", h_emby))
print("AUTH Authorization /System/Info:", get(BASE + "/System/Info", h_auth))
print("AUTH X-MediaBrowser-Token /System/Info:", get(BASE + "/System/Info", h_tok))
print("AUTH query api_key /System/Info:", get(BASE + "/System/Info?api_key=" + tok, {}))
print("PUBLIC /System/Info/Public:", get(BASE + "/System/Info/Public", {}))
