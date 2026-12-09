"""Configuración por variables de entorno. Ningún secreto se imprime jamás.

  JELLYFIN_URL          base de la plataforma, por defecto https://civerplay.inea.mx
  JELLYFIN_API_KEY      clave API de Jellyfin (solo env; nunca en archivos ni logs)
  JELLYFIN_USER_ID      usuario para PlaybackInfo (opcional)
  TMDB_API_KEY          clave TMDB (solo env)
  CIVERPLAY_DB          ruta de la BD SQLite (defecto ~/workspace/jellyfin-verify/civerplay.db)
  CIVERPLAY_SNAPSHOT    movies.json del snapshot de jellyfin-verify (modo sin red)
  CIVERPLAY_DRIVE_REMOTE  remote rclone de Drive, p. ej. "hola_planets:"
  CIVERPLAY_DRIVE_ROOT    prefijo en Drive que corresponde a H:\, p. ej. "CiverPlay/"
  CIVERPLAY_HOST        nombre del host que corre la verificación (defecto: hostname)
"""
import os
import socket

WORKSPACE = os.path.expanduser("~/workspace")
DEFAULT_DB = os.path.join(WORKSPACE, "jellyfin-verify", "civerplay.db")
DEFAULT_SNAPSHOT = os.path.join(WORKSPACE, "jellyfin-verify", "movies.json")


def _env(name, default=None):
    v = os.environ.get(name)
    return v if v not in (None, "") else default


class Config:
    def __init__(self):
        self.jellyfin_url = _env("JELLYFIN_URL", "https://civerplay.inea.mx").rstrip("/")
        self.jellyfin_api_key = _env("JELLYFIN_API_KEY")
        self.jellyfin_user_id = _env("JELLYFIN_USER_ID")
        self.tmdb_api_key = _env("TMDB_API_KEY")
        self.db_path = _env("CIVERPLAY_DB", DEFAULT_DB)
        self.snapshot = _env("CIVERPLAY_SNAPSHOT", DEFAULT_SNAPSHOT)
        self.drive_remote = _env("CIVERPLAY_DRIVE_REMOTE")
        self.drive_root = _env("CIVERPLAY_DRIVE_ROOT", "")
        self.host = _env("CIVERPLAY_HOST", socket.gethostname())
        self.tmpdir = os.path.join(WORKSPACE, "civerplay-verify", "tmp")
        os.makedirs(self.tmpdir, exist_ok=True)
