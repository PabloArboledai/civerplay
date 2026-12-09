import sqlite3, urllib.request, urllib.error, json

SNAP = r"D:\civer_media\civerplay-auto\jellyfin-snap.db"
c = sqlite3.connect("file:%s?mode=ro" % SNAP, uri=True)
rows = dict(c.execute("SELECT Name,AccessToken FROM ApiKeys").fetchall())

# Variante: token dentro de X-Emby-Authorization (Token="..."), como pide
# la doc de Jellyfin en algunas versiones; tambien probar endpoint publico.
for name, tok in rows.items():
    hdr = {'X-Emby-Authorization':
           'MediaBrowser Client="civerplay-auto", Device="lenovo-auto", '
           'DeviceId="civerplay-auto-1", Version="1.0", Token="%s"' % tok}
    try:
        req = urllib.request.Request("http://127.0.0.1:8096/System/Info", headers=hdr)
        r = urllib.request.urlopen(req, timeout=15)
        d = json.load(r)
        print(name, "authhdr-token ->", r.status, d.get("Version"))
    except urllib.error.HTTPError as e:
        print(name, "authhdr-token -> HTTP", e.code)
    except Exception as e:
        print(name, "authhdr-token -> ERR", e)

try:
    r = urllib.request.urlopen("http://127.0.0.1:8096/Users/Public", timeout=15)
    print("Users/Public sin auth ->", r.status, len(r.read()), "bytes")
except urllib.error.HTTPError as e:
    print("Users/Public sin auth -> HTTP", e.code)
