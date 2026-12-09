-- CiverPlay Verify — esquema SQLite
-- BD: ~/workspace/jellyfin-verify/civerplay.db
-- Principio central (orden Rubén 13:06 MST Dec 9): la plataforma y la
-- fuente Drive se anotan POR SEPARADO. Nunca se mezclan:
--   reproduce_en_plataforma (0/1/NULL)  -> lo que ve el usuario en civerplay.inea.mx
--   archivo_ok_en_drive   (0/1/NULL)  -> el archivo fuente en Google Drive
-- NULL = sin verificar (no es un fallo). 0 = verificado y FALLO. 1 = verificado y OK.
-- Cada intento queda en su tabla con host, método, error y evidencia.

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- Un ítem de Jellyfin (película). Una fila por Id de Jellyfin.
CREATE TABLE IF NOT EXISTS items (
    jellyfin_id   TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    year          INTEGER,
    library       TEXT,
    path          TEXT,              -- ruta en Lenovo, p. ej. H:\Peliculas\...
    duration_s    REAL,
    tmdb_id       INTEGER,
    imdb_id       TEXT,
    has_poster    INTEGER,           -- 0/1/NULL
    has_overview  INTEGER,
    overview      TEXT,
    cast_json     TEXT,              -- JSON: lista de nombres
    audio_json    TEXT,              -- JSON: pistas de audio (MediaStreams)
    subtitles_json TEXT,
    first_seen    TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Verificación de REPRODUCCIÓN EN PLATAFORMA (civerplay.inea.mx vía API/stream).
-- Un intento = una fila. El veredicto vigente es el intento más reciente.
CREATE TABLE IF NOT EXISTS platform_checks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id         TEXT NOT NULL REFERENCES items(jellyfin_id),
    checked_at      TEXT NOT NULL DEFAULT (datetime('now')),
    host            TEXT NOT NULL,   -- dónde se corrió (lenovo / vm / kaggle / colab)
    method          TEXT NOT NULL,   -- api_stream_head | playbackinfo | ffmpeg_decode | browser_capture | api_session
    reproduce_en_plataforma INTEGER, -- 1=OK, 0=FALLO, NULL=sin verificar (p. ej. plataforma inalcanzable)
    http_status     INTEGER,
    bytes_fetched   INTEGER,
    ffmpeg_exit     INTEGER,
    error           TEXT,            -- texto del error cuando reproduce_en_plataforma=0 o NULL
    evidence        TEXT,            -- JSON/texto: URL usada, PlaybackInfo, sesión, captura
    duration_ms     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_platform_item ON platform_checks(item_id, checked_at DESC);

-- Verificación del ARCHIVO FUENTE EN DRIVE (Google Drive, vía rclone/hash).
CREATE TABLE IF NOT EXISTS drive_checks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id         TEXT NOT NULL REFERENCES items(jellyfin_id),
    checked_at      TEXT NOT NULL DEFAULT (datetime('now')),
    host            TEXT NOT NULL,
    method          TEXT NOT NULL,   -- rclone_lsjson | rclone_hash | local_stat | no_disponible
    archivo_ok_en_drive INTEGER,     -- 1=OK, 0=FALLO, NULL=sin verificar
    drive_path      TEXT,            -- ruta en el remote, p. ej. hola_planets:Peliculas/...
    size_bytes      INTEGER,
    size_match      INTEGER,         -- 0/1/NULL (vs tamaño esperado de Jellyfin/DB)
    md5_match       INTEGER,         -- 0/1/NULL
    error           TEXT,
    evidence        TEXT             -- JSON: salida rclone, hash, etc.
);
CREATE INDEX IF NOT EXISTS idx_drive_item ON drive_checks(item_id, checked_at DESC);

-- Detección de IDIOMA DE AUDIO por pista.
CREATE TABLE IF NOT EXISTS language_checks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id         TEXT NOT NULL REFERENCES items(jellyfin_id),
    checked_at      TEXT NOT NULL DEFAULT (datetime('now')),
    host            TEXT NOT NULL,
    method          TEXT NOT NULL,   -- ffprobe_tag | whisper_tiny | whisper_large_gpu | tag_heuristic
    audio_index     INTEGER,         -- índice de la pista (NULL = pista por defecto)
    lang_tag        TEXT,            -- etiqueta del contenedor, p. ej. 'spa', 'eng', NULL
    lang_detected   TEXT,            -- 'es' | 'en' | otro código ISO 639-1 | NULL
    dialect         TEXT,            -- es-latino | es-castellano | es-sin-determinar | NULL
    probability     REAL,            -- 0..1 (solo Whisper)
    transcript_sample TEXT,          -- muestra transcrita (para heurística de dialecto)
    error           TEXT,
    evidence        TEXT
);
CREATE INDEX IF NOT EXISTS idx_lang_item ON language_checks(item_id, checked_at DESC);

-- Verificación de METADATOS EN ESPAÑOL / póster / elenco vs TMDB (es-MX).
-- Reutiliza los resultados de ~/workspace/jellyfin-verify/ (verify_tmdb.py).
CREATE TABLE IF NOT EXISTS metadata_checks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id         TEXT NOT NULL REFERENCES items(jellyfin_id),
    checked_at      TEXT NOT NULL DEFAULT (datetime('now')),
    host            TEXT NOT NULL,
    method          TEXT NOT NULL,   -- tmdb_es | jellyfin_snapshot | blurhash_compare
    nombre_ok       INTEGER,         -- 0/1/NULL
    ano_ok          INTEGER,
    poster_ok       INTEGER,
    poster_status   TEXT,            -- OK | DUDOSO | MISMATCH | FALTA | NULL
    elenco_ok       INTEGER,
    overview_es     INTEGER,         -- 0/1/NULL: la sinopsis está en español
    overview_lang   TEXT,
    tmdb_id         INTEGER,
    tmdb_title      TEXT,
    tmdb_year       INTEGER,
    verdict         TEXT,            -- OK | MISMATCH | SIN_DATOS | ERROR
    reason          TEXT,
    evidence        TEXT
);
CREATE INDEX IF NOT EXISTS idx_meta_item ON metadata_checks(item_id, checked_at DESC);

-- Registro de cada corrida (one / all / worker / gpu-import).
CREATE TABLE IF NOT EXISTS check_runs (
    run_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT,
    host        TEXT NOT NULL,
    mode        TEXT NOT NULL,       -- one | all | worker | gpu_import | seed
    items_total INTEGER,
    items_ok    INTEGER,
    items_fail  INTEGER,
    notes       TEXT
);

-- Vista resumen: último veredicto de cada pata, por película.
CREATE VIEW IF NOT EXISTS v_item_status AS
SELECT
  i.jellyfin_id, i.title, i.year, i.library, i.path, i.tmdb_id,
  (SELECT reproduce_en_plataforma FROM platform_checks p
     WHERE p.item_id=i.jellyfin_id ORDER BY p.checked_at DESC, p.id DESC LIMIT 1) AS plataforma_ok,
  (SELECT error FROM platform_checks p
     WHERE p.item_id=i.jellyfin_id ORDER BY p.checked_at DESC, p.id DESC LIMIT 1) AS plataforma_error,
  (SELECT checked_at FROM platform_checks p
     WHERE p.item_id=i.jellyfin_id ORDER BY p.checked_at DESC, p.id DESC LIMIT 1) AS plataforma_checked_at,
  (SELECT archivo_ok_en_drive FROM drive_checks d
     WHERE d.item_id=i.jellyfin_id ORDER BY d.checked_at DESC, d.id DESC LIMIT 1) AS drive_ok,
  (SELECT error FROM drive_checks d
     WHERE d.item_id=i.jellyfin_id ORDER BY d.checked_at DESC, d.id DESC LIMIT 1) AS drive_error,
  (SELECT checked_at FROM drive_checks d
     WHERE d.item_id=i.jellyfin_id ORDER BY d.checked_at DESC, d.id DESC LIMIT 1) AS drive_checked_at,
  (SELECT lang_detected FROM language_checks l
     WHERE l.item_id=i.jellyfin_id ORDER BY l.checked_at DESC, l.id DESC LIMIT 1) AS idioma,
  (SELECT dialect FROM language_checks l
     WHERE l.item_id=i.jellyfin_id ORDER BY l.checked_at DESC, l.id DESC LIMIT 1) AS dialecto,
  (SELECT verdict FROM metadata_checks m
     WHERE m.item_id=i.jellyfin_id ORDER BY m.checked_at DESC, m.id DESC LIMIT 1) AS metadata_verdict,
  (SELECT checked_at FROM metadata_checks m
     WHERE m.item_id=i.jellyfin_id ORDER BY m.checked_at DESC, m.id DESC LIMIT 1) AS metadata_checked_at
FROM items i;
