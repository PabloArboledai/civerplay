"""Experimento reversible: crear una llave API nueva en la BD VIVA de Jellyfin
y probar si autentica. Si NO autentica, se borra la fila (reversion total).
No imprime el valor de la llave. Uso unico para civerplay-auto."""
import sqlite3, urllib.request, urllib.error, secrets, datetime

LIVE = r"D:\civer_media\data\data\jellyfin.db"
KEYFILE = r"D:\civer_media\civerplay-auto\jellyfin-api-key.txt"

con = sqlite3.connect(LIVE, timeout=30)
print("schema:", list(con.execute("SELECT sql FROM sqlite_master WHERE name='ApiKeys'"))[0][0])
print("cols:", list(con.execute("PRAGMA table_info(ApiKeys)")))
print("keys_antes:", [r[0] for r in con.execute("SELECT Name FROM ApiKeys")])
tok = secrets.token_hex(16)
now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.000000")
con.execute("INSERT INTO ApiKeys (AccessToken, Name, DateCreated, DateLastActivity) VALUES (?,?,?,?)",
            (tok, "civerplay-auto", now, now))
con.commit()
print("insert_ok")
con.close()

ok = False
for hdr in ("X-Emby-Token", "X-MediaBrowser-Token"):
    try:
        req = urllib.request.Request("http://127.0.0.1:8096/System/Info",
                                     headers={hdr: tok})
        r = urllib.request.urlopen(req, timeout=15)
        print(hdr, "->", r.status)
        ok = True
        break
    except urllib.error.HTTPError as e:
        print(hdr, "-> HTTP", e.code)
    except Exception as e:
        print(hdr, "-> ERR", e)

if ok:
    with open(KEYFILE, "w") as f:
        f.write(tok)
    print("API_KEY_OK guardada en", KEYFILE)
else:
    con = sqlite3.connect(LIVE, timeout=30)
    con.execute("DELETE FROM ApiKeys WHERE Name='civerplay-auto'")
    con.commit()
    print("keys_despues:", [r[0] for r in con.execute("SELECT Name FROM ApiKeys")])
    con.close()
    print("API_KEY_REVERTIDA (fila borrada, nada cambio)")
