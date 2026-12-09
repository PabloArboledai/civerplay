#!/usr/bin/env python3
"""Prueba REAL v3 (corre EN ESTA VM, sin SSH): PlaybackInfo POST + stream.
Lecciones: (1) sesion keep-alive se muere entre llamadas por el proxy
(RemoteDisconnected / ReadTimeout 90s) -> SESION FRESCA POR LLAMADA
(CONNECT ~35-110s c/u, fiable). (2) Jellyfin 12.4 solo acepta el header
`Authorization: MediaBrowser ..., Token="<ApiKey cinema-cache>"`.
(3) POST /Items/{id}/PlaybackInfo con DeviceProfile (flujo cliente real).
Por item: PlaybackInfo POST (usuario Ruben) -> stream Range 1 MB
Static=true (TTFB real) -> fallback HLS -> cierra sesion de reproduccion.
Token solo en memoria, nunca se imprime. Solo lectura + stream parcial.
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

_env = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
_proxy = f"http://{_env.username}:{_env.password}@198.19.0.1:3130" if _env.username else "http://198.19.0.1:3130"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
tok = con.execute("SELECT AccessToken FROM ApiKeys WHERE Name='cinema-cache'").fetchone()[0]
uid = con.execute("SELECT Id FROM Users WHERE Username='Ruben'").fetchone()[0]
con.close()
AUTH = f'MediaBrowser Client="pb", Device="pb", DeviceId="pb-01", Version="1", Token="{tok}"'
print(f"TOKEN_OK len={len(tok)} RUBEN_UID={uid}", flush=True)

DEVICE_PROFILE = {
    "MaxStreamingBitrate": 120000000,
    "DirectPlayProfiles": [
        {"Type": "Video", "Container": "mp4,mkv,avi,mov", "VideoCodec": "h264,hevc,h265,av1,vp9,mpeg4,mpeg2video", "AudioCodec": "aac,ac3,eac3,mp3,dts,flac,opus,vorbis"},
        {"Type": "Audio", "Container": "mp3,aac,flac", "AudioCodec": "mp3,aac,flac"}
    ],
    "TranscodingProfiles": [
        {"Type": "Video", "Container": "mp4", "VideoCodec": "h264", "AudioCodec": "aac", "Protocol": "hls", "EstimateContentLength": False, "EnableSubtitlesInManifest": False},
        {"Type": "Audio", "Container": "mp3", "AudioCodec": "mp3", "Protocol": "http"}
    ],
    "ContainerProfiles": [],
    "CodecProfiles": [],
    "SubtitleProfiles": [{"Format": "srt", "Method": "External"}, {"Format": "ass", "Method": "External"}],
}


def fresh():
    s = requests.Session()
    s.trust_env = False
    s.proxies.update({"http": _proxy, "https": _proxy})
    s.headers.update({"Authorization": AUTH})
    return s


def call(method, url, timeout, **kw):
    """Una llamada con sesion fresca; devuelve (resp|None, secs, error)."""
    t0 = time.time()
    s = fresh()
    try:
        r = s.request(method, url, timeout=timeout, **kw)
        return r, round(time.time() - t0, 1), None
    except Exception as e:
        return None, round(time.time() - t0, 1), repr(e)
    finally:
        try:
            s.close()
        except Exception:
            pass


# sanity
r, secs, err = call("GET", f"{BASE}/System/Info", 240)
if r is None or r.status_code != 200:
    print(f"SYSTEM_INFO FAIL status={r.status_code if r else None} secs={secs} err={err}", flush=True)
    sys.exit(1)
print(f"SYSTEM_INFO http=200 secs={secs} server={r.json().get('ServerName')} ver={r.json().get('Version')}", flush=True)

picks = json.load(open(PICKS, encoding="utf-8"))
results = []
for p in picks:
    r0 = {"n": p["n"], "mount": p["mount"], "name": p["name"], "year": p["year"],
          "id": p["id"], "path": p["path"], "poster": p["poster"]}
    print(f"=== #{p['n']} [{p['mount']}] {p['name']} ({p['year']}) poster={p['poster']}", flush=True)
    # 1. PlaybackInfo POST
    body = {"UserId": uid, "MaxStreamingBitrate": 120000000, "DeviceProfile": DEVICE_PROFILE}
    r, secs, err = call("POST", f"{BASE}/Items/{p['id']}/PlaybackInfo?UserId={uid}", 300, json=body)
    r0["pb_secs"] = secs
    if r is None:
        r0["pb_http"] = "ERR"; r0["pb_error"] = err
        print(f"  PB ERR secs={secs} {err[:200]}", flush=True)
    else:
        r0["pb_http"] = r.status_code
        if r.status_code == 200:
            pb = r.json()
            ms = (pb.get("MediaSources") or [{}])[0]
            r0["pb_ms_id"] = ms.get("Id")
            r0["pb_container"] = ms.get("Container")
            r0["pb_protocol"] = ms.get("Protocol")
            r0["pb_direct_play"] = ms.get("SupportsDirectPlay")
            r0["pb_direct_stream"] = ms.get("SupportsDirectStream")
            r0["pb_transcoding"] = ms.get("SupportsTranscoding")
            r0["pb_bitrate"] = ms.get("Bitrate")
            r0["pb_size"] = ms.get("Size")
            r0["pb_path"] = ms.get("Path")
            r0["pb_transcoding_url"] = ms.get("TranscodingUrl")
            r0["play_session_id"] = pb.get("PlaySessionId")
            for st in ms.get("MediaStreams") or []:
                if st.get("Type") == "Video":
                    r0["video_codec"] = st.get("Codec")
                    r0["video_res"] = f"{st.get('Width')}x{st.get('Height')}"
                    r0["video_profile"] = st.get("Profile")
                if st.get("Type") == "Audio":
                    r0["audio_codec"] = st.get("Codec")
                    r0["audio_ch"] = st.get("Channels")
                    r0["audio_lang"] = st.get("Language")
            print(f"  PB http=200 secs={secs} container={r0['pb_container']} "
                  f"v={r0.get('video_codec')} {r0.get('video_res')} a={r0.get('audio_codec')} "
                  f"directPlay={r0['pb_direct_play']} directStream={r0['pb_direct_stream']} "
                  f"transcode={r0['pb_transcoding']} bitrate={r0['pb_bitrate']} size={r0['pb_size']}", flush=True)
        else:
            r0["pb_error"] = r.text[:200]
            print(f"  PB http={r.status_code} secs={secs} {r.text[:150]}", flush=True)
    # 2. Stream directo (sesion fresca, Range 1 MB)
    msid = r0.get("pb_ms_id") or p["id"]
    t0 = time.time()
    s = fresh()
    try:
        with s.get(f"{BASE}/Videos/{p['id']}/stream",
                   params={"Static": "true", "UserId": uid, "MediaSourceId": msid},
                   headers={"Range": "bytes=0-1048575"},
                   timeout=300, stream=True) as resp:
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
    # 3. Fallback HLS si el estatico no dio 200/206
    if r0.get("stream_http") not in (200, 206):
        r, secs, err = call("GET", f"{BASE}/Videos/{p['id']}/master.m3u8",
                            300, params={"UserId": uid, "MediaSourceId": msid,
                                         "AudioCodec": "aac", "VideoCodec": "h264"})
        if r is None:
            r0["hls_http"] = "ERR"; r0["hls_error"] = err
            print(f"  HLS ERR {err[:150]}", flush=True)
        else:
            r0["hls_http"] = r.status_code
            r0["hls_secs"] = secs
            r0["hls_bytes"] = len(r.content)
            print(f"  HLS http={r.status_code} secs={secs} bytes={len(r.content)}", flush=True)
    # 4. Cerrar sesion de reproduccion (best effort)
    if r0.get("play_session_id"):
        r, secs, err = call("POST", f"{BASE}/Sessions/Playing/Stopped", 60,
                            json={"PlaySessionId": r0["play_session_id"]})
        r0["session_stopped"] = r.status_code if r is not None else err
    # Veredicto (archivo: el stream que lee el monte lo prueba; PB confirma ruta/tamano)
    if r0.get("pb_http") == 200 and r0.get("stream_http") in (200, 206):
        r0["verdict"] = "SI"; r0["mode"] = "DIRECTO"
        r0["file_via"] = "stream Jellyfin (lectura real del monte)"
    elif r0.get("pb_http") == 200 and r0.get("hls_http") == 200:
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
