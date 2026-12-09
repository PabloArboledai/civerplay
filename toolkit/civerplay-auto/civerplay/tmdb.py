"""Cliente TMDB con cache persistente y reintentos — CiverPlay Auto.

- Cache en JSON (clave: path + params): nunca se repite una llamada ya hecha.
- Reintentos: 4 intentos en errores de transporte; 429 con Retry-After.
- Throttle: 0.30 s entre llamadas (TMDB permite ~40 req/10 s).
- La llave NUNCA se imprime ni se guarda en reportes: solo vive en env
  TMDB_API_KEY o en un archivo --key-file (Lenovo: D:\\Temp\\tmdb-key.txt,
  re-extraida del plugin TMDb de Jellyfin, 32 chars).
- Semilla opcional desde la curacion 2026-12-09 (tmdb-resultados3.jsonl):
  titulos ya matcheados no vuelven a consultar TMDB.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

TMDB = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p/w185"


def log(*a):
    print("[tmdb]", *a, flush=True)


class TMDBClient:
    def __init__(self, key, cache_path, img_dir=None, min_interval=0.30, offline=False):
        self.key = key
        self.cache_path = cache_path
        self.img_dir = img_dir
        self.offline = offline  # sin red: solo semilla+cache, nunca llama a TMDB
        if img_dir:
            os.makedirs(img_dir, exist_ok=True)
        self.cache = {}
        if cache_path and os.path.exists(cache_path):
            try:
                self.cache = json.load(open(cache_path, encoding="utf-8"))
            except Exception:
                self.cache = {}
        self.seed = {}  # norm -> dict tmdb (de la curacion previa)
        self.last = 0.0
        self.min_interval = min_interval
        self.calls = 0
        self.cache_hits = 0
        self.seed_hits = 0

    def save(self):
        if not self.cache_path:
            return
        tmp = self.cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False)
        os.replace(tmp, self.cache_path)

    def load_seed(self, jsonl_path, norm_fn):
        """Semilla desde tmdb-resultados*.jsonl de la curacion (titulo_norm -> fila)."""
        if not jsonl_path or not os.path.exists(jsonl_path):
            return 0
        n = 0
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("tmdb_id"):
                    self.seed[norm_fn(r.get("titulo_norm") or "")] = r
                    n += 1
        log("semilla curacion: %d titulos con tmdb_id desde %s" % (n, jsonl_path))
        return n

    def seed_lookup(self, norm_name):
        r = self.seed.get(norm_name)
        if r:
            self.seed_hits += 1
        return r

    def _throttle(self):
        dt = time.time() - self.last
        if dt < self.min_interval:
            time.sleep(self.min_interval - dt)

    def get(self, path, params=None):
        qs = "&".join(["api_key=" + self.key, "language=es-MX"] +
                      ["%s=%s" % (k, urllib.request.quote(str(v)))
                       for k, v in (params or {}).items()])
        ck = path + "|" + json.dumps(params or {}, sort_keys=True)
        if ck in self.cache:
            self.cache_hits += 1
            return self.cache[ck]
        if self.offline:
            return None
        self._throttle()
        url = TMDB + path + "?" + qs
        last_err = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    body = json.load(r)
                self.last = time.time()
                self.calls += 1
                self.cache[ck] = body
                if self.calls % 50 == 0:
                    self.save()
                return body
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    wait = int(e.headers.get("Retry-After", "10"))
                    log("TMDB 429, esperando %ss" % wait)
                    time.sleep(wait + 1)
                    continue
                if e.code == 404:
                    self.cache[ck] = None
                    return None
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = e
                log("TMDB transporte %s intento %d/4: %s" % (path, attempt + 1, e))
                time.sleep(5 * (attempt + 1))
                continue
        raise RuntimeError("TMDB_TRANSPORTE_FALLO %s tras 4 intentos: %s" % (path, last_err))

    def search_movie(self, query, year=None):
        params = {"query": query}
        if year:
            params["year"] = year
        body = self.get("/search/movie", params)
        return (body or {}).get("results", []) if body else []

    def movie(self, tmdb_id):
        return self.get("/movie/%s" % tmdb_id)

    def credits(self, tmdb_id):
        return self.get("/movie/%s/credits" % tmdb_id)

    def poster_bytes(self, poster_path):
        if not self.img_dir or not poster_path:
            return None
        fn = os.path.join(self.img_dir, poster_path.strip("/").replace("/", "_"))
        if os.path.exists(fn):
            return open(fn, "rb").read()
        if self.offline:
            return None
        self._throttle()
        try:
            req = urllib.request.Request(TMDB_IMG + poster_path,
                                         headers={"Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            with open(fn, "wb") as f:
                f.write(data)
            self.last = time.time()
            return data
        except Exception as e:
            log("poster download fail %s: %s" % (poster_path, e))
            return None


def resolve_key(key_file=None):
    """Resuelve la llave TMDB sin imprimirla. Devuelve (llave, origen)."""
    k = os.environ.get("TMDB_API_KEY", "").strip()
    if k:
        return k, "env TMDB_API_KEY"
    for cand in [key_file] + [r"D:\Temp\tmdb-key.txt", "tmdb-key.txt"]:
        if cand and os.path.exists(cand):
            k = open(cand, encoding="utf-8").read().strip()
            if len(k) >= 30:
                return k, "archivo %s" % cand
    return "", ""
