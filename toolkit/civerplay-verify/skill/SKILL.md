# CiverPlay Verify

Verifica CiverPlay de Sherlyn película por película, en tiempo real y con
un solo comando: ¿reproduce en la plataforma (civerplay.inea.mx)?, ¿el
archivo fuente está bien en Drive?, ¿idioma de audio (español latino /
castellano / inglés / otro)?, ¿póster, nombre, elenco y metadatos en
español correctos? Todo queda en SQLite
(`~/workspace/jellyfin-verify/civerplay.db`).

## Regla central (orden Rubén 13:06 MST Dec 9)

Plataforma y Drive se anotan **por separado**, nunca mezclados:

- `reproduce_en_plataforma` (1/0/NULL) — lo que ve el usuario en civerplay.inea.mx
- `archivo_ok_en_drive` (1/0/NULL) — el archivo fuente en Google Drive

NULL = sin verificar (no es un fallo). 0 = verificado y FALLO. 1 = OK.

## Un solo comando

Código en `~/workspace/civerplay-verify/`. Lanzador: `bin/civerplay-verify`
(añadir a PATH o llamar por ruta absoluta).

```bash
# UNA película (todo: plataforma + Drive + idioma + metadatos)
civerplay-verify one --title "Titanic"
civerplay-verify one --id <guid-jellyfin> --lang whisper

# TODAS en paralelo (8 hilos por defecto)
civerplay-verify all --parallel 8
civerplay-verify all --parallel 8 --only-pending   # solo sin veredicto de plataforma
civerplay-verify all --parallel 8 --limit 50       # prueba con 50

# Servicio continuo en tiempo real (bucle cada 300 s; --once = un ciclo)
civerplay-verify worker --interval 300 --parallel 4
civerplay-verify worker --once

# Resumen y consultas
civerplay-verify report                 # tabla: plataforma | drive | idioma | metadatos
civerplay-verify report --only-bad      # solo problemas
civerplay-verify query --sql "SELECT * FROM v_item_status WHERE plataforma_ok = 0"
```

## Variables de entorno

`JELLYFIN_URL` (def. `https://civerplay.inea.mx`), `JELLYFIN_API_KEY`,
`TMDB_API_KEY`, `CIVERPLAY_DB`, `CIVERPLAY_DRIVE_REMOTE` (p. ej.
`hola_planets:`), `CIVERPLAY_DRIVE_ROOT`. Las claves solo viven en env;
nunca se imprimen ni se guardan en archivos.

## Dónde corre cada pata

| Pata | Dónde corre | Por qué |
|---|---|---|
| Plataforma (API/stream/ffmpeg) | Lenovo (local) o cualquier host con salida a civerplay.inea.mx | Necesita alcanzar la plataforma |
| Drive (rclone) | Donde esté rclone + remote configurado | Necesita el remote de Drive |
| Idioma por etiquetas | En cualquier host (usa metadatos Jellyfin) | Sin red |
| Idioma por Whisper tiny (CPU) | Cualquier host con `pip install faster-whisper` | Muestra de 30 s por película |
| Idioma por Whisper large-v3 (GPU) | Kaggle / Colab (ver `kaggle/`) | Paralelo, ~2-4 s por película |
| Metadatos TMDB es-MX | Donde TMDB responda (Lenovo; esta VM tiene timeout) | Necesita api.themoviedb.org |

La verificación de plataforma es por **API/stream de Jellyfin**, nunca por
navegador en vivo desde un subagente genérico. La captura de navegador la
hace el agente principal y se registra así:

```bash
civerplay-verify browser-evidence --id <guid> --file captura.json
# captura.json: {"played": true, "url": "...", "screenshot": "...", "error": null}
```

## GPU en Kaggle / Colab

```bash
civerplay-verify export-manifest --out manifest.csv --only-need-lang
# Sube manifest.csv al kernel/notebook kaggle/civerplay_gpu_verify.ipynb (GPU T4),
# baja results.csv y fusiona:
civerplay-verify import-gpu-results --csv results.csv
```

Con 5.737 películas a ~2-4 s de inferencia: ~4-6 h en una GPU T4; partiendo
el manifiesto en 2-3 kernels en paralelo, ~2 h.

## Consultar la BD

```bash
sqlite3 ~/workspace/jellyfin-verify/civerplay.db
sqlite> SELECT title, plataforma_ok, drive_ok, idioma, dialecto, metadata_verdict
        FROM v_item_status WHERE plataforma_ok = 0;
sqlite> SELECT dialecto, COUNT(*) FROM v_item_status GROUP BY dialecto;
sqlite> SELECT * FROM platform_checks WHERE item_id = '<guid>' ORDER BY checked_at DESC LIMIT 5;
```

Tablas: `items`, `platform_checks`, `drive_checks`, `language_checks`,
`metadata_checks`, `check_runs`. Vista resumen: `v_item_status`.

## En Lenovo (D:, nada en C:)

Copiar `~/workspace/civerplay-verify/` a `D:\civer_media\civerplay-verify\`
y usar `lenovo/run_verify_lenovo.bat` (una pasada) o
`lenovo/run_worker_lenovo.ps1` (servicio continuo). Nada se reinicia,
nada se borra, las bibliotecas Jellyfin no se tocan (solo lectura).

## Sistemas existentes evaluados

Ver `README.md` § "Sistemas existentes evaluados": MediaLyze (ffprobe),
Jellystat/Jellyscope/Tracearr/Miru (estadísticas, no verificación por
película), Playback Reporting (historial de reproducciones reales),
WhisperSubs (subtítulos Whisper dentro de Jellyfin), faster-whisper /
whisper.cpp (detección de idioma), jellyfin-apiclient-python / jellyfin-py
(clientes API), TMDB (metadatos es-MX). Ninguno cubre la verificación
plataforma-vs-Drive por película: por eso este módulo los integra en un
solo comando en vez de reimplementarlos.
