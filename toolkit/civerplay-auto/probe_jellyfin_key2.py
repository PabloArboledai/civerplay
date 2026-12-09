import sqlite3, urllib.request, urllib.error, os, datetime

LIVE = r"D:\civer_media\data\data\jellyfin.db"
SNAP = r"D:\civer_media\civerplay-auto\jellyfin-snap.db"
# Snapshot seguro de la BD viva con la API de backup de sqlite (no copia el
# archivo en caliente, no toca Jellyfin, no reinicia nada).
src = sqlite3.connect("file:%s?mode=ro" % LIVE, uri=True, timeout=30)
dst = sqlite3.connect(SNAP, timeout=30)
src.backup(dst)
dst.close()
src.close()
print("snap_ok size=", os.path.getsize(SNAP))
c = sqlite3.connect("file:%s?mode=ro" % SNAP, uri=True)
rows = dict(c.execute("SELECT Name,AccessToken FROM ApiKeys").fetchall())
print("live_keys=", list(rows))
for name, tok in rows.items():
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8096/System/Info",
            headers={"X-Emby-Token": tok,
                     "X-Emby-Authorization": 'MediaBrowser Client="civerplay-auto", Device="lenovo-auto", DeviceId="civerplay-auto-1", Version="1.0"'})
        r = urllib.request.urlopen(req, timeout=15)
        import json
        d = json.load(r)
        print(name, "->", r.status, d.get("Version"), d.get("ServerName"))
    except urllib.error.HTTPError as e:
        print(name, "-> HTTP", e.code)
    except Exception as e:
        print(name, "-> ERR", e)
