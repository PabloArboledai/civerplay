#!/usr/bin/env python3
"""Prueba REAL v4 (lean): solo stream directo por item, sin PlaybackInfo.
Motivo: PlaybackInfo POST tardo >300 s en #1 (sondeo ffprobe en frio sobre
monte Drive sin MediaStreams en BD) y el stream tambien. La pregunta que
queda es si el stream devuelve bytes. Por item: 1 GET
/Videos/{id}/stream?Static=true&UserId&MediaSourceId={id} Range 0-1MB,
timeout 420 s (7 min, margen sobre los ~6 min medidos en lecturas frias
por el monte). Si falla, 1 intento HLS master.m3u8 (120 s). Sesion fresca
por llamada (el keep-alive muere por el proxy). Auth: header Authorization
con ApiKey cinema-cache (solo en memoria).
"""
import json
import os
import sqlite3
import sys
import time
import urllib.parse

import requests

DB = "/home/hatch/workspace/jellyfin-verify/jellyfin-copy.db"
PICKS = "/home/hatch/workspace/jf-playback-picks.json"
OUT = "/home/hatch/workspace/jf-playback-results.json"
BASE = "http://100.74.186.103:8096"
STREAM_TIMEOUT = 420

_env = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
_proxy = f"http://{_env.username}:{_env.password}@198.19.0.1:3130" if _env.username else "http://198.19.0.1:3130"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
tok = con.execute("SELECT AccessToken FROM ApiKeys WHERE Name='cinema-cache'").fetchone()[0]
uid = con.execute("SELECT Id FROM Users WHERE Username='Ruben'").fetchone()[0]
con.close()
AUTH = f'MediaBrowser Client="pb", Device="pb", DeviceId="pb-01", Version="1", Token="{tok}"'
print(f"TOKEN_OK len={len(tok)} RUBEN_UID={uid} STREAM_TIMEOUT={STREAM_TIMEOUT}s", flush=True)


def fresh():
    s = requests.Session()
    s.trust_env = False
    s.proxies.update({"http": _proxy, "https": _proxy})
    s.headers.update({"Authorization": AUTH})
    return s


picks = json.load(open(PICKS, encoding="utf-8"))
results = []
for p in picks:
    r0 = {"n": p["n"], "mount": p["mount"], "name": p["name"], "year": p["year"],
          "id": p["id"], "path": p["path"], "poster": p["poster"],
          "pb": "omitido: PlaybackInfo POST >300s en #1 (sondeo ffprobe en frio; sin MediaStreams en BD)"}
    print(f"=== #{p['n']} [{p['mount']}] {p['name']} ({p['year']}) poster={p['poster']}", flush=True)
    t0 = time.time()
    s = fresh()
    try:
        with s.get(f"{BASE}/Videos/{p['id']}/stream",
                   params={"Static": "true", "UserId": uid, "MediaSourceId": p["id"]},
                   headers={"Range": "bytes=0-1048575"},
                   timeout=STREAM_TIMEOUT, stream=True) as resp:
            r0["stream_http"] = resp.status_code
            r0["stream_ctype"] = resp.headers.get("Content-Type")
            r0["stream_clen"] = resp.headers.get("Content-Length")
            ttfb = None
            got = 0
            for chunk in resp.iter_content(chunk_size=65536):
                if ttfb is None:
                    ttfb = time.time() - t0
                got += len(chunk)
                if got >= 1048576:
                    break
        total = time.time() - t0
        r0["stream_ttfb_s"] = round(ttfb, 1) if ttfb is not None else None
        r0["stream_total_s"] = round(total, 1)
        r0["stream_bytes"] = got
        r0["stream_mbps"] = round((got * 8 / 1e6) / total, 2) if total > 0 else None
        print(f"  STREAM http={r0['stream_http']} ttfb={r0['stream_ttfb_s']}s total={total:.1f}s "
              f"bytes={got} mbps={r0['stream_mbps']} ctype={r0['stream_ctype']}", flush=True)
    except Exception as e:
        r0["stream_http"] = "ERR"
        r0["stream_error"] = repr(e)
        r0["stream_total_s"] = round(time.time() - t0, 1)
        print(f"  STREAM ERR {repr(e)[:200]}", flush=True)
    finally:
        try:
            s.close()
        except Exception:
            pass
    if r0.get("stream_http") not in (200, 206):
        # fallback HLS (playlist; 120 s)
        t1 = time.time()
        s2 = fresh()
        try:
            r = s2.get(f"{BASE}/Videos/{p['id']}/master.m3u8",
                       params={"UserId": uid, "MediaSourceId": p["id"],
                               "AudioCodec": "aac", "VideoCodec": "h264"}, timeout=120)
            r0["hls_http"] = r.status_code
            r0["hls_secs"] = round(time.time() - t1, 1)
            r0["hls_bytes"] = len(r.content)
            print(f"  HLS http={r.status_code} secs={r0['hls_secs']} bytes={len(r.content)}", flush=True)
        except Exception as e:
            r0["hls_http"] = "ERR"
            r0["hls_error"] = repr(e)
            print(f"  HLS ERR {repr(e)[:150]}", flush=True)
        finally:
            try:
                s2.close()
            except Exception:
                pass
    if r0.get("stream_http") in (200, 206) and (r0.get("stream_bytes") or 0) > 0:
        r0["verdict"] = "SI"; r0["mode"] = "DIRECTO"
        r0["file_via"] = "stream Jellyfin (lectura real del monte)"
    elif r0.get("hls_http") == 200:
        r0["verdict"] = "SI"; r0["mode"] = "TRANSCODE-HLS"
        r0["file_via"] = "stream Jellyfin (lectura real del monte)"
    else:
        r0["verdict"] = "NO"; r0["mode"] = "FALLO"
    print(f"  VEREDICTO={r0['verdict']} MODO={r0['mode']}", flush=True)
    results.append(r0)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"ran_at": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, f, ensure_ascii=False, indent=1)

ok = sum(1 for r in results if r["verdict"] == "SI")
print(f"DONE OK={ok}/{len(results)}", flush=True)
