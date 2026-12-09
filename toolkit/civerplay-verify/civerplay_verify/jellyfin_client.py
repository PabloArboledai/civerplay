"""Cliente Jellyfin con stdlib (sin dependencias). Habla con la plataforma
civerplay.inea.mx (o la URL de JELLYFIN_URL) vía API REST.

Nota: la verificación de plataforma se hace por API/stream, NUNCA por
navegador en vivo desde un subagente genérico. La captura de navegador
(que el usuario vea reproducir el vídeo en la web) la hace el agente
principal y se registra con `--browser-evidence archivo.json`.
"""
import json
import urllib.error
import urllib.parse
import urllib.request


class JellyfinError(Exception):
    pass


class JellyfinClient:
    def __init__(self, base_url, api_key=None, user_id=None, timeout=30):
        self.base = base_url.rstrip("/")
        self.api_key = api_key
        self.user_id = user_id
        self.timeout = timeout

    def _headers(self, extra=None):
        h = {
            "Accept": "application/json",
            "X-Emby-Authorization": (
                'MediaBrowser Client="CiverPlayVerify", Device="civerplay-verify", '
                'DeviceId="civerplay-verify-01", Version="0.1.0"'
                + (f', Token="{self.api_key}"' if self.api_key else "")
            ),
        }
        if extra:
            h.update(extra)
        return h

    def _get(self, path, params=None):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except Exception as e:  # timeout, DNS, conexión: la plataforma no responde
            raise JellyfinError(f"{type(e).__name__}: {e}")

    def public_info(self):
        """GET /System/Info/Public — no requiere clave. Dice si la plataforma vive."""
        status, body = self._get("/System/Info/Public")
        if status != 200:
            raise JellyfinError(f"System/Info/Public -> HTTP {status}")
        return json.loads(body)

    def movies(self, limit=None, start=0):
        """Todos los ítems Movie de todas las bibliotecas (paginado)."""
        params = {
            "IncludeItemTypes": "Movie",
            "Recursive": "true",
            "Fields": "Path,Overview,ProductionYear,ProviderIds,MediaStreams,People,ImageTags",
            "StartIndex": start,
            "Limit": limit or 1000,
        }
        if self.user_id:
            params["UserId"] = self.user_id
        status, body = self._get("/Items", params)
        if status != 200:
            raise JellyfinError(f"Items -> HTTP {status}: {body[:200]!r}")
        return json.loads(body)

    def stream_head(self, item_id, nbytes=262144):
        """Range GET de los primeros bytes del stream directo.
        200/206 + bytes > 0 = el servidor sirve el archivo. Es la prueba
        de reproducción sin navegador: si el stream no se sirve, no reproduce."""
        url = f"{self.base}/Videos/{item_id}/stream?static=true"
        if self.api_key:
            url += "&api_key=" + urllib.parse.quote(self.api_key)
        req = urllib.request.Request(url, headers={
            **self._headers(), "Range": f"bytes=0-{nbytes - 1}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = r.read()
                return {"http_status": r.status, "bytes": len(data),
                        "content_type": r.headers.get("Content-Type"),
                        "url": url.split("api_key=")[0] + "api_key=***"}
        except urllib.error.HTTPError as e:
            return {"http_status": e.code, "bytes": 0, "error": f"HTTP {e.code}",
                    "url": url.split("api_key=")[0] + "api_key=***"}
        except Exception as e:
            return {"http_status": None, "bytes": 0, "error": f"{type(e).__name__}: {e}",
                    "url": url.split("api_key=")[0] + "api_key=***"}

    def playback_info(self, item_id):
        """POST /Items/{id}/PlaybackInfo — ¿Jellyfin encuentra MediaSources?"""
        url = f"{self.base}/Items/{item_id}/PlaybackInfo"
        if self.user_id:
            url += "?UserId=" + urllib.parse.quote(self.user_id)
        if self.api_key:
            url += ("&" if "?" in url else "?") + "api_key=" + urllib.parse.quote(self.api_key)
        payload = json.dumps({"MaxStreamingBitrate": 120_000_000,
                              "DeviceProfile": {"MaxStreamingBitrate": 120_000_000}}).encode()
        req = urllib.request.Request(url, data=payload,
                                     headers={**self._headers(), "Content-Type": "application/json"},
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return {"http_status": r.status, "body": json.loads(r.read() or b"{}")}
        except urllib.error.HTTPError as e:
            return {"http_status": e.code, "body": None, "error": f"HTTP {e.code}"}
        except Exception as e:
            return {"http_status": None, "body": None, "error": f"{type(e).__name__}: {e}"}

    def stream_url(self, item_id):
        url = f"{self.base}/Videos/{item_id}/stream?static=true"
        if self.api_key:
            url += "&api_key=" + urllib.parse.quote(self.api_key)
        return url

    def live_sessions(self):
        """GET /Sessions — sesiones en reproducción ahora mismo (tiempo real)."""
        status, body = self._get("/Sessions")
        if status != 200:
            raise JellyfinError(f"Sessions -> HTTP {status}")
        return json.loads(body)
