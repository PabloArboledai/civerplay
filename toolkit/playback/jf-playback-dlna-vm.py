#!/usr/bin/env python3
"""Prueba DLNA de reproduccion REAL (corre EN ESTA VM, sin SSH ni ASUS).
Usa la API Jellyfin por http://100.74.186.103:8096 via proxy :3130 keep-alive
(header Authorization con ApiKey cinema-cache, solo en memoria).
Por titulo: DLNA Search -> <res> URL + protocolInfo (DLNA.ORG_CI 0=directo,
1=transcodificado) -> Range GET 1 MB (host reescrito 192.168.1.86 ->
100.74.186.103, mismo servidor) con TTFB real. Reintenta la sesion si el
proxy la corta. Solo GETs/POSTs de lectura; no toca nada en Lenovo.
"""
import json
import os
import re
import sqlite3
import time
import urllib.parse
import xml.etree.ElementTree as ET

import requests

DB = "/home/hatch/workspace/jellyfin-verify/jellyfin-copy.db"
PICKS = "/home/hatch/workspace/jf-playback-picks.json"
OUT = "/home/hatch/workspace/jf-playback-dlna-results.json"
BASE = "http://100.74.186.103:8096"
LAN = "http://192.168.1.86:8096"
SID = "7752a01bf622422ca345a4e9c6fc4ceb"

_env = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
_proxy = f"http://{_env.username}:{_env.password}@198.19.0.1:3130" if _env.username else "http://198.19.0.1:3130"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
tok = con.execute("SELECT AccessToken FROM ApiKeys WHERE Name='cinema-cache'").fetchone()[0]
con.close()
AUTH = f'MediaBrowser Client="pb", Device="pb", DeviceId="pb-01", Version="1", Token="{tok}"'


def make_session():
    s = requests.Session()
    s.trust_env = False
    s.proxies.update({"http": _proxy, "https": _proxy})
    s.headers.update({"Authorization": AUTH})
    return s


def call_with_retry(fn, what, timeout):
    """Llama fn(session); si el proxy corta la conexion, reintenta 1 vez con sesion nueva."""
    last = None
    for attempt in (1, 2):
        s = make_session()
        try:
            return fn(s)
        except Exception as e:
            last = e
            print(f"  {what} intento{attempt} ERR {type(e).__name__}: {str(e)[:150]}", flush=True)
            try:
                s.close()
            except Exception:
                pass
            if attempt == 1:
                time.sleep(5)
    raise last


SUBS = {1: "A Good Day to Die Hard", 2: "Ace Ventura", 3: "Star Treck",
        4: "Sangre En La Noche", 5: "2 Fast 2 Furious", 6: "Mini esp",
        7: "Camino Hacia El Terror 3", 8: "Alien", 9: "Cazafantasmas 1",
        10: "009 Re Cyborg"}


def dlna_search(s, substr, count=20):
    crit = 'dc:title contains "%s"' % substr.replace('"', '')
    body = ('<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            '<u:Search xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">'
            '<ContainerID>0</ContainerID><SearchCriteria>%s</SearchCriteria>'
            '<Filter>dc:title,dc:date,res,res@protocolInfo,res@duration,upnp:class</Filter>'
            '<StartingIndex>0</StartingIndex><RequestedCount>%d</RequestedCount>'
            '<SortCriteria></SortCriteria></u:Search></s:Body></s:Envelope>' % (crit, count))
    # escapar el criterio como texto XML
    body = body.replace(crit, crit.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    r = s.post(f"{BASE}/dlna/{SID}/contentdirectory/control",
               data=body.encode("utf-8"), timeout=120,
               headers={"Content-Type": 'text/xml; charset="utf-8"',
                        "SOAPACTION": '"urn:schemas-upnp-org:service:ContentDirectory:1#Search"'})
    return r


picks = json.load(open(PICKS, encoding="utf-8"))
results = []

# sanity: System/Info (calienta la sesion)
t0 = time.time()
try:
    r = call_with_retry(lambda s: s.get(f"{BASE}/System/Info", timeout=200), "SYSINFO", 200)
    print(f"SYSTEM_INFO http={r.status_code} secs={time.time()-t0:.1f}", flush=True)
    if r.status_code != 200:
        print("AUTH_FAIL", r.text[:150], flush=True)
        raise SystemExit(1)
except SystemExit:
    raise
except Exception as e:
    print(f"SYSTEM_INFO FATAL {e!r}", flush=True)
    raise SystemExit(1)

for p in picks:
    r0 = {"n": p["n"], "mount": p["mount"], "name": p["name"], "year": p["year"],
          "id": p["id"], "path": p["path"], "poster": p["poster"]}
    print(f"=== #{p['n']} [{p['mount']}] {p['name']} ({p['year']}) poster={p['poster']}", flush=True)
    sub = SUBS[p["n"]]
    try:
        t0 = time.time()
        resp = call_with_retry(lambda s: dlna_search(s, sub), "SEARCH", 120)
        r0["dlna_search_http"] = resp.status_code
        r0["dlna_search_secs"] = round(time.time() - t0, 1)
        if resp.status_code != 200:
            r0["dlna_error"] = resp.text[:200]
            print(f"  SEARCH http={resp.status_code} {resp.text[:150]}", flush=True)
            r0["verdict"] = "NO"; r0["mode"] = "FALLO"
            results.append(r0); continue
        root = ET.fromstring(resp.content)
        ns = {"s": "http://schemas.xmlsoap.org/soap/envelope/"}
        result_el = root.find(".//Result")
        didl = result_el.text if result_el is not None else ""
        didl_root = ET.fromstring(didl) if didl.strip() else None
        items = []
        if didl_root is not None:
            for it in didl_root:
                title = None; res_url = None; proto = None; dur = None; size = None
                for ch in it:
                    tag = ch.tag.split("}")[-1]
                    if tag == "title":
                        title = ch.text
                    if tag == "res":
                        res_url = ch.text; proto = ch.get("protocolInfo")
                        dur = ch.get("duration"); size = ch.get("size")
                items.append({"title": title, "url": res_url, "proto": proto,
                              "duration": dur, "size": size})
        r0["dlna_matches"] = len(items)
        print(f"  SEARCH matches={len(items)} secs={r0['dlna_search_secs']}", flush=True)
        exact = next((i for i in items if i["title"] == p["name"]), None)
        if exact is None:
            exact = next((i for i in items if i["title"] and sub in i["title"]), None)
        if exact is None:
            r0["dlna_error"] = "sin coincidencia por titulo"
            r0["dlna_titles"] = [i["title"] for i in items]
            print(f"  NO-MATCH titles={[i['title'] for i in items]}", flush=True)
            r0["verdict"] = "NO"; r0["mode"] = "FALLO"
            results.append(r0); continue
        r0["dlna_title"] = exact["title"]
        r0["dlna_url"] = exact["url"]
        r0["dlna_protocol"] = exact["proto"]
        r0["dlna_duration"] = exact["duration"]
        r0["dlna_size"] = exact["size"]
        m = re.search(r"DLNA\.ORG_CI=(\d)", exact["proto"] or "")
        r0["dlna_ci"] = m.group(1) if m else None
        print(f"  FOUND title={exact['title']!r} proto={exact['proto']} dur={exact['duration']} size={exact['size']}", flush=True)
        # Stream: reescribir host LAN -> Tailscale (mismo servidor)
        url = (exact["url"] or "").replace(LAN, BASE).replace("192.168.1.86:8096", "100.74.186.103:8096")
        r0["stream_url_host"] = "100.74.186.103"

        def do_stream(s):
            t1 = time.time()
            ttfb = [None]
            got = [0]
            with s.get(url, headers={"Range": "bytes=0-1048575"}, timeout=300, stream=True) as resp:
                status = resp.status_code
                ctype = resp.headers.get("Content-Type")
                for chunk in resp.iter_content(chunk_size=65536):
                    if ttfb[0] is None:
                        ttfb[0] = time.time() - t1
                    got[0] += len(chunk)
                    if got[0] >= 1048576:
                        break
            return {"http": status, "ctype": ctype, "ttfb": ttfb[0],
                    "total": time.time() - t1, "bytes": got[0]}

        st = call_with_retry(do_stream, "STREAM", 300)
        r0["stream_http"] = st["http"]
        r0["stream_ttfb_s"] = round(st["ttfb"], 1) if st["ttfb"] is not None else None
        r0["stream_total_s"] = round(st["total"], 1)
        r0["stream_bytes"] = st["bytes"]
        r0["stream_ctype"] = st["ctype"]
        r0["stream_mbps"] = round((st["bytes"] * 8 / 1e6) / st["total"], 2) if st["total"] > 0 else None
        print(f"  STREAM http={st['http']} ttfb={r0['stream_ttfb_s']}s total={r0['stream_total_s']}s "
              f"bytes={st['bytes']} mbps={r0['stream_mbps']} ctype={st['ctype']}", flush=True)
        if st["http"] in (200, 206) and st["bytes"] > 0:
            r0["verdict"] = "SI"
            r0["mode"] = "TRANSCODE-DLNA" if r0["dlna_ci"] == "1" else "DIRECTO"
        else:
            r0["verdict"] = "NO"; r0["mode"] = "FALLO"
    except SystemExit:
        raise
    except Exception as e:
        r0["dlna_error"] = repr(e)
        print(f"  ERROR {e!r}", flush=True)
        r0["verdict"] = "NO"; r0["mode"] = "FALLO"
    print(f"  VEREDICTO={r0['verdict']} MODO={r0['mode']}", flush=True)
    results.append(r0)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"ran_at": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, f, ensure_ascii=False, indent=1)

ok = sum(1 for r in results if r["verdict"] == "SI")
print(f"DONE OK={ok}/{len(results)}", flush=True)
