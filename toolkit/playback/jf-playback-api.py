#!/usr/bin/env python3
"""Prueba de reproduccion REAL de peliculas Drive en Jellyfin Lenovo.
Corre EN ESTA VM, sin SSH a Lenovo: usa la API Jellyfin por HTTP directo
a 100.74.186.103:8096 con el token cinema-cache leido de la copia local de
jellyfin.db (solo en memoria, nunca se imprime). Una sola sesion keep-alive
(el CONNECT del proxy tarda ~60-113 s en oleada mala; luego se reutiliza).
Por item: PlaybackInfo (usuario Ruben) + stream Range 1 MB Static=true
(TTFB real) + fallback HLS master.m3u8 si el estatico falla.
Escribe results JSON local y una linea compacta por item. No toca nada
en Lenovo: solo GETs de lectura y stream parcial.
"""
import json
import os
import sqlite3
import sys
import time
import urllib.parse

import requests

# Proxy de egress :3130 (IPv4 198.19.0.1): el proxy por defecto :3128 del env
# cierra el CONNECT a IPs Tailscale; el :3130 lo establece (~60-113 s en
# oleada mala) y luego la sesion keep-alive lo reutiliza. Credenciales del
# propio env, solo en memoria, nunca se imprimen.
_env = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
_proxy = f"http://{_env.username}:{_env.password}@198.19.0.1:3130" if _env.username else "http://198.19.0.1:3130"

DB = "/home/hatch/workspace/jellyfin-verify/jellyfin-copy.db"
PICKS = "/home/hatch/workspace/jf-playback-picks.json"
OUT = "/home/hatch/workspace/jf-playback-results.json"
BASE = "http://100.74.186.103:8096"
AUTH_HDR = None  # se construye abajo con el token dentro (header Authorization)

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
tok = con.execute("SELECT AccessToken FROM ApiKeys WHERE Name='cinema-cache'").fetchone()[0]
uid = con.execute("SELECT Id FROM Users WHERE Username='Ruben'").fetchone()[0]
con.close()
# Hallazgo del agente paralelo (verificado en vivo 13:05 en Lenovo):
# Jellyfin 12.4 SOLO acepta `Authorization: MediaBrowser ..., Token="<tok>"`.
# X-Emby-Authorization, X-MediaBrowser-Token y ?api_key= dan 401 todos.
AUTH_HDR = f'MediaBrowser Client="pb", Device="pb", DeviceId="pb-01", Version="1", Token="{tok}"'
print(f"TOKEN_OK len={len(tok)} RUBEN_UID={uid}", flush=True)

picks = json.load(open(PICKS, encoding="utf-8"))
s = requests.Session()
s.trust_env = False  # ignora el proxy :3128 del env; manda el :3130 fijado abajo
s.proxies.update({"http": _proxy, "https": _proxy})
s.headers.update({"Authorization": AUTH_HDR})
s.timeout = None

t0 = time.time()
try:
    r = s.get(f"{BASE}/System/Info", timeout=180)
    try:
        _j = r.json()
        print(f"SYSTEM_INFO http={r.status_code} secs={time.time()-t0:.1f} "
              f"server={_j.get('ServerName')} ver={_j.get('Version')}", flush=True)
    except Exception:
        print(f"SYSTEM_INFO http={r.status_code} secs={time.time()-t0:.1f} body={r.text[:150]!r}", flush=True)
    if r.status_code != 200:
        print("AUTH_FAIL body_head=", r.text[:200], flush=True)
        sys.exit(1)
except Exception as e:
    print(f"SYSTEM_INFO ERR {e!r} secs={time.time()-t0:.1f}", flush=True)
    sys.exit(1)

results = []
for p in picks:
    r0 = {"n": p["n"], "mount": p["mount"], "name": p["name"], "year": p["year"],
          "id": p["id"], "path": p["path"], "poster": p["poster"]}
    print(f"=== #{p['n']} [{p['mount']}] {p['name']} ({p['year']}) poster={p['poster']}", flush=True)
    # 1. PlaybackInfo
    t0 = time.time()
    try:
        resp = s.get(f"{BASE}/Videos/{p['id']}/PlaybackInfo", params={"UserId": uid}, timeout=90)
        r0["pb_http"] = resp.status_code
        r0["pb_secs"] = round(time.time() - t0, 1)
        if resp.status_code == 200:
            pb = resp.json()
            ms = (pb.get("MediaSources") or [{}])[0]
            r0["pb_ms_id"] = ms.get("Id")
            r0["pb_container"] = ms.get("Container")
            r0["pb_protocol"] = ms.get("Protocol")
            r0["pb_direct_play"] = ms.get("SupportsDirectPlay")
            r0["pb_direct_stream"] = ms.get("SupportsDirectStream")
            r0["pb_transcoding"] = ms.get("SupportsTranscoding")
            r0["pb_bitrate"] = ms.get("Bitrate")
            r0["pb_size"] = ms.get("Size")
            for st in ms.get("MediaStreams") or []:
                if st.get("Type") == "Video":
                    r0["video_codec"] = st.get("Codec")
                    r0["video_res"] = f"{st.get('Width')}x{st.get('Height')}"
                    r0["video_profile"] = st.get("Profile")
                if st.get("Type") == "Audio":
                    r0["audio_codec"] = st.get("Codec")
                    r0["audio_ch"] = st.get("Channels")
                    r0["audio_lang"] = st.get("Language")
            print(f"  PB http=200 secs={r0['pb_secs']} container={r0['pb_container']} "
                  f"v={r0.get('video_codec')} {r0.get('video_res')} a={r0.get('audio_codec')} "
                  f"directPlay={r0['pb_direct_play']} directStream={r0['pb_direct_stream']} "
                  f"transcode={r0['pb_transcoding']} bitrate={r0['pb_bitrate']}", flush=True)
        else:
            r0["pb_error"] = resp.text[:200]
            print(f"  PB http={resp.status_code} err={resp.text[:150]}", flush=True)
    except Exception as e:
        r0["pb_http"] = "ERR"
        r0["pb_error"] = repr(e)
        r0["pb_secs"] = round(time.time() - t0, 1)
        print(f"  PB ERR {e!r}", flush=True)
    # 2. Stream directo Static=true, Range 1 MB
    if r0.get("pb_ms_id"):
        t0 = time.time()
        ttfb = None
        got = 0
        try:
            with s.get(f"{BASE}/Videos/{p['id']}/stream",
                       params={"Static": "true", "mediaSourceId": r0["pb_ms_id"]},
                       headers={"Range": "bytes=0-1048575"},
                       timeout=300, stream=True) as resp:
                r0["stream_http"] = resp.status_code
                r0["stream_ctype"] = resp.headers.get("Content-Type")
                r0["stream_clen"] = resp.headers.get("Content-Length")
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
            print(f"  STREAM ERR {e!r}", flush=True)
        # 3. Fallback HLS solo si el estatico no dio 200/206
        if r0.get("stream_http") not in (200, 206):
            t0 = time.time()
            try:
                resp = s.get(f"{BASE}/Videos/{p['id']}/master.m3u8",
                             params={"UserId": uid, "MediaSourceId": r0["pb_ms_id"],
                                     "AudioCodec": "aac", "VideoCodec": "h264"},
                             timeout=300)
                r0["hls_http"] = resp.status_code
                r0["hls_ttfb_s"] = None
                r0["hls_total_s"] = round(time.time() - t0, 1)
                r0["hls_bytes"] = len(resp.content)
                print(f"  HLS http={resp.status_code} secs={r0['hls_total_s']} bytes={len(resp.content)}", flush=True)
            except Exception as e:
                r0["hls_http"] = "ERR"
                r0["hls_error"] = repr(e)
                print(f"  HLS ERR {e!r}", flush=True)
    if r0.get("pb_http") == 200 and r0.get("stream_http") in (200, 206):
        r0["verdict"] = "SI"
        r0["mode"] = "DIRECTO"
    elif r0.get("pb_http") == 200 and r0.get("hls_http") == 200:
        r0["verdict"] = "SI"
        r0["mode"] = "TRANSCODE-HLS"
    else:
        r0["verdict"] = "NO"
        r0["mode"] = "FALLO"
    print(f"  VEREDICTO={r0['verdict']} MODO={r0['mode']}", flush=True)
    results.append(r0)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"ran_at": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, f, ensure_ascii=False, indent=1)

ok = sum(1 for r in results if r["verdict"] == "SI")
print(f"DONE OK={ok}/{len(results)}", flush=True)
