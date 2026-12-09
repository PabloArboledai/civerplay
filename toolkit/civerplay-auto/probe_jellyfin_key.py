import sqlite3, urllib.request, urllib.error, os, datetime

COPY = r"D:\civer_media\jellyfin-verify\jellyfin-copy.db"
LIVE = r"D:\civer_media\data\data\jellyfin.db"
print("copydb_mtime=", datetime.datetime.fromtimestamp(os.path.getmtime(COPY)))
print("livedb_mtime=", datetime.datetime.fromtimestamp(os.path.getmtime(LIVE)))
c = sqlite3.connect("file:%s?mode=ro" % COPY, uri=True)
rows = dict(c.execute("SELECT Name,AccessToken FROM ApiKeys").fetchall())
print("copy_keys=", list(rows))
for name, tok in rows.items():
    for mode in ("header", "query"):
        try:
            if mode == "header":
                req = urllib.request.Request(
                    "http://127.0.0.1:8096/System/Info",
                    headers={"X-Emby-Token": tok})
            else:
                req = urllib.request.Request(
                    "http://127.0.0.1:8096/System/Info?api_key=" + tok)
            r = urllib.request.urlopen(req, timeout=15)
            print(name, mode, "->", r.status)
        except urllib.error.HTTPError as e:
            print(name, mode, "-> HTTP", e.code)
        except Exception as e:
            print(name, mode, "-> ERR", e)
