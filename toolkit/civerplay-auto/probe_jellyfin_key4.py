import sqlite3, subprocess, datetime

SNAP = r"D:\civer_media\civerplay-auto\jellyfin-snap.db"
c = sqlite3.connect("file:%s?mode=ro" % SNAP, uri=True)
rows = dict(c.execute("SELECT Name,AccessToken FROM ApiKeys").fetchall())
now = datetime.datetime.now().strftime("%H:%M:%S")
print("probe_time=", now)
for name, tok in rows.items():
    for hdr in ("X-Emby-Token", "X-MediaBrowser-Token"):
        p = subprocess.run(
            ["curl.exe", "-s", "-o", "NUL", "-w", "%{http_code}",
             "-H", "%s: %s" % (hdr, tok),
             "http://127.0.0.1:8096/System/Info"],
            capture_output=True, text=True, timeout=30)
        print(name, hdr, "curl ->", p.stdout.strip(), p.stderr.strip()[:100])
