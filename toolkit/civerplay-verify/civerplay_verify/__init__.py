"""CiverPlay Verify — verificación continua de CiverPlay de Sherlyn.

Un solo comando verifica UNA película o TODAS en paralelo, en dos patas
separadas (orden Rubén 13:06 MST Dec 9):
  * reproduce_en_plataforma: ¿reproduce en civerplay.inea.mx? (API/stream Jellyfin)
  * archivo_ok_en_drive:   ¿el archivo fuente está bien en Google Drive? (rclone/hash)
más idioma de audio (latino/castellano/inglés/otro), póster, nombre, elenco
y metadatos en español (TMDB es-MX). Todo queda en SQLite.
"""
__version__ = "0.1.0"
