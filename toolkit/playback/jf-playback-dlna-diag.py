import os, time, urllib.parse, requests
_env = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
proxy = f"http://{_env.username}:{_env.password}@198.19.0.1:3130" if _env.username else "http://198.19.0.1:3130"
SID = "7752a01bf622422ca345a4e9c6fc4ceb"
BASE = "http://100.74.186.103:8096"
s = requests.Session(); s.trust_env = False; s.proxies.update({"http": proxy, "https": proxy})
t0 = time.time()
r = s.get(f"{BASE}/dlna/{SID}/contentdirectory/contentdirectory.xml", timeout=200)
print("SCPD-GET no-auth:", r.status_code, f"{time.time()-t0:.1f}s", "len", len(r.content), r.text[:120].replace("\n", " "), flush=True)
browse = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
          '<s:Body><u:Browse xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">'
          '<ObjectID>0</ObjectID><BrowseFlag>BrowseDirectChildren</BrowseFlag>'
          '<Filter>dc:title,upnp:class</Filter><StartingIndex>0</StartingIndex>'
          '<RequestedCount>5</RequestedCount><SortCriteria></SortCriteria></u:Browse></s:Body></s:Envelope>')
t0 = time.time()
try:
    r = s.post(f"{BASE}/dlna/{SID}/contentdirectory/control", data=browse.encode(), timeout=120,
               headers={"Content-Type": 'text/xml; charset="utf-8"',
                        "SOAPACTION": '"urn:schemas-upnp-org:service:ContentDirectory:1#Browse"'})
    print("BROWSE-noauth:", r.status_code, f"{time.time()-t0:.1f}s", "len", len(r.content), r.text[:300].replace("\n", " "), flush=True)
except Exception as e:
    print("BROWSE-noauth ERR", repr(e)[:200], flush=True)
print("DIAG-DONE", flush=True)
