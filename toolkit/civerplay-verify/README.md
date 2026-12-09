# CiverPlay Verify — verificación continua de CiverPlay de Sherlyn

Sistema en tiempo real que verifica película por película si reproduce en
la plataforma, en qué idioma está el audio, y si póster / nombre / elenco /
metadatos en español son correctos. Todo queda anotado en SQLite.

- **Plataforma:** Jellyfin 12.4.0 "CiverPlay de Sherlyn", Lenovo 192.168.1.86:8096,
  pública en `https://civerplay.inea.mx`.
- **Bibliotecas:** Películas (23) + Películas y Estrenos (5.714) = **5.737 películas**.
- **BD:** `~/workspace/jellyfin-verify/civerplay.db` (SQLite, WAL).
- **Código:** este repo (`~/workspace/civerplay-verify/`). Nada en C:, nada en /tmp.
- **Skill reutilizable:** `skill/SKILL.md` (también en
  `~/workspace/custom-skills/civerplay-verify/SKILL.md`).

## Regla central — plataforma y Drive por separado (orden Rubén 13:06 MST Dec 9)

| Columna | Qué mide | Valores |
|---|---|---|
| `reproduce_en_plataforma` | ¿Reproduce en civerplay.inea.mx? (API/stream Jellyfin) | 1 OK · 0 FALLO · NULL sin verificar |
| `archivo_ok_en_drive` | ¿El archivo fuente está bien en Google Drive? (rclone/hash) | 1 OK · 0 FALLO · NULL sin verificar |

NULL **no** es un fallo: es "aún no verificado". Un 0 solo se escribe cuando
la comprobación respondió y falló. Cada intento queda con host, método,
error y evidencia en `platform_checks` / `drive_checks`.

La verificación de plataforma es por **API/stream de Jellyfin**, nunca por
navegador en vivo desde un subagente genérico. La captura de navegador la
hace el agente principal y se registra con `browser-evidence` (ver abajo).

## Un solo comando

```bash
export PATH="$HOME/workspace/civerplay-verify/bin:$PATH"   # o ruta absoluta

# UNA película: plataforma + Drive + idioma + metadatos
civerplay-verify one --title "Titanic"
civerplay-verify one --id 012CC09C-C03B-3A07-4296-EF9E7CD5AC2A
civerplay-verify one --title "Titanic" --lang whisper   # idioma por Whisper tiny (CPU)

# TODAS en paralelo (8 hilos por defecto; cada pata falla por separado)
civerplay-verify all --parallel 8
civerplay-verify all --parallel 8 --only-pending   # solo sin veredicto de plataforma
civerplay-verify all --parallel 8 --limit 50       # prueba con 50

# Servicio continuo en tiempo real (bucle; --once = un solo ciclo)
civerplay-verify worker --interval 300 --parallel 4
civerplay-verify worker --once

# Resumen y consultas (vista v_item_status)
civerplay-verify report
civerplay-verify report --only-bad
civerplay-verify report --format csv
civerplay-verify query --sql "SELECT * FROM v_item_status WHERE plataforma_ok = 0"

# Captura de navegador del agente principal (método browser_capture)
civerplay-verify browser-evidence --id <guid> --file captura.json
# captura.json: {"played": true, "url": "...", "screenshot": "...", "error": null}
```

Variables de entorno: `JELLYFIN_URL` (def. `https://civerplay.inea.mx`),
`JELLYFIN_API_KEY`, `JELLYFIN_USER_ID`, `TMDB_API_KEY`, `CIVERPLAY_DB`,
`CIVERPLAY_DRIVE_REMOTE` (p. ej. `hola_planets:`), `CIVERPLAY_DRIVE_ROOT`.
Las claves solo viven en env; nunca se imprimen ni se guardan en archivos.

## Cómo se verifica cada pata

### Plataforma (`platform_checks`) — métodos en orden, barato a caro
1. `api_stream_head`: Range GET de los primeros 256 KiB de
   `/Videos/{id}/stream?static=true`. 200/206 + bytes > 0 = el servidor sirve
   el archivo. Si no se sirve, no reproduce.
2. `playbackinfo`: POST PlaybackInfo, ¿hay MediaSources?
3. `ffmpeg_decode`: ffmpeg decodifica 5 s del stream (`-f null -`). Prueba
   real de que el contenido se puede reproducir, no solo servir.
4. `browser_capture`: evidencia aportada por el agente principal.

Si la plataforma no responde (timeout/DNS), el resultado es NULL con el
error anotado — nunca 0.

### Drive (`drive_checks`)
1. `local_stat`: el archivo existe en el disco local (Lenovo, `H:\...`) con
   su tamaño.
2. `rclone_lsjson`: `rclone lsjson` sobre el remote mapeado desde la ruta
   Jellyfin (`H:\Peliculas\X` → `<remote><root>Peliculas/X`), compara tamaño.
3. `rclone_hash`: hash MD5 en Drive vs esperado (prueba fuerte, cuando se
   conoce el hash).
4. `no_disponible`: sin rclone o sin remote en ese host → NULL con el motivo.

### Idioma de audio (`language_checks`)
- `ffprobe_tag`: etiquetas del contenedor (Language + Title). Es la fuente
  principal: el doblaje latino/castellano suele venir etiquetado
  ("Español Latino", "Castellano", "Spanish (Latin America)").
- `whisper_tiny` (CPU local) / `whisper_large_gpu` (Kaggle/Colab):
  faster-whisper sobre una muestra de 30 s. Devuelve `es`/`en` con
  probabilidad. **Whisper no distingue latino de castellano por sí solo**:
  el dialecto se infiere de la transcripción con marcadores léxicos
  (che/boludo/wey/órale → latino; vale/tío/vosotros → castellano), con
  confianza baja, o queda en `es-sin-determinar`. Eso se anota tal cual.

### Metadatos (`metadata_checks`)
- Nombre/año/póster/elenco vs TMDB con `language=es-MX`; sinopsis en español
  por heurística de stopwords.
- La comparación fina por blurhash vive en `~/workspace/jellyfin-verify/`
  (`verify_tmdb.py`, corrida 2026-12-09: 4.093 títulos únicos, OK 1.074,
  MISMATCH 174, SIN_DATOS 2.845) y sus resultados ya están importados en
  esta BD con `init-db --seed`. Este módulo no duplica ese trabajo.

## Esquema de BD

`schema.sql`. Tablas: `items` (1 fila por Id Jellyfin), `platform_checks`,
`drive_checks`, `language_checks`, `metadata_checks`, `check_runs`.
Vista resumen `v_item_status` (último veredicto de cada pata por película).

```bash
sqlite3 ~/workspace/jellyfin-verify/civerplay.db
sqlite> SELECT title, plataforma_ok, drive_ok, idioma, dialecto, metadata_verdict
        FROM v_item_status WHERE plataforma_ok = 0;
sqlite> SELECT dialecto, COUNT(*) FROM v_item_status GROUP BY dialecto;
sqlite> SELECT metadata_verdict, COUNT(*) FROM v_item_status GROUP BY metadata_verdict;
sqlite> SELECT * FROM platform_checks WHERE item_id='<guid>' ORDER BY checked_at DESC LIMIT 5;
sqlite> SELECT COUNT(*) FROM v_item_status WHERE plataforma_ok IS NULL;  -- pendientes
```

## Servicio continuo

```bash
# En esta VM (modo snapshot + plataforma por API pública):
civerplay-verify worker --interval 300 --parallel 4
# Logs: ~/workspace/civerplay-verify/logs/worker.log
# En Lenovo (D:, nada en C:): ver lenovo/run_worker_lenovo.ps1
```

El worker verifica pendientes + re-verifica lo que lleva >24 h, en bucle.
No toca Jellyfin (solo lectura por API) ni las bibliotecas. Nada se
reinicia, nada se borra.

## GPU en Kaggle / Colab — análisis de idioma en paralelo

El análisis de idioma por Whisper large-v3 es el paso caro: ~2-4 s por
película en GPU. Diseño (nada manual: manifiesto → kernel → fusión):

```bash
# 1. Manifiesto (solo las que aún necesitan idioma por Whisper)
civerplay-verify export-manifest --out manifest.csv --only-need-lang
# 2. Sube manifest.csv al kernel/notebook kaggle/civerplay_gpu_verify.ipynb
#    (GPU T4 en Kaggle con internet, o runtime GPU en Colab), corre y baja results.csv
# 3. Fusiona de vuelta en la BD:
civerplay-verify import-gpu-results --csv results.csv
```

`kaggle/kernel.py` es autocontenido: descarga muestras de 30 s en 8 hilos
con ffmpeg, infiere con `large-v3` int8 en CUDA (~4,5 GB VRAM) y escribe
`results.csv` (`jellyfin_id,lang_detected,dialect,probability,
transcript_sample,model,host,error`). Si una película no se puede muestrear
(plataforma caída), queda anotada con error, no con un idioma inventado.

Estimación: 5.737 películas × ~3 s ≈ 4-6 h en una GPU T4; partiendo el
manifiesto en 2-3 kernels en paralelo ≈ 2 h. Las cuentas de Kaggle y Colab
ya autenticadas del ecosistema se usan tal cual (el kernel solo necesita
internet + GPU; no necesita credenciales de Jellyfin salvo la URL del
stream, que va en el manifiesto; si el stream exige API key, se pasa por
variable de entorno del kernel, nunca en el CSV).

## Estado real a 2026-12-09 13:08 MST (verificado, no afirmado)

| Hecho | Evidencia |
|---|---|
| BD creada y sembrada: 5.737 ítems | `init-db --seed` OK |
| Metadatos importados: 5.424 filas (OK 1.510, MISMATCH 296, SIN_DATOS 3.614; 317 ítems sin veredicto) | corrida TMDB 2026-12-09 05:30 MST |
| Plataforma: 5.737 sin verificar (NULL) | `civerplay.inea.mx` da timeout desde esta VM (curl 15 s → 000); la LAN 192.168.1.86 tampoco es alcanzable desde aquí. La verificación de plataforma debe correr en Lenovo o donde el túnel responda |
| Drive: sin verificar (NULL) | rclone no instalado en esta VM y remote sin configurar; corre donde haya rclone + remote |
| Idioma: sin verificar | `movies.json` no trae MediaStreams (audio); las etiquetas se leen de la API de Jellyfin o del stream (ffprobe) cuando la plataforma responda; Whisper GPU por manifiesto |
| Tests: 8/8 OK | `python3 tests/test_smoke.py` |
| `one` de prueba (Heraclio Bernal 1957) | plataforma NULL (timeout), drive NULL (sin rclone), metadatos SIN_DATOS — todo anotado con su error, nada inventado |

## Sistemas existentes evaluados

| Sistema | Repo / paquete | Licencia | Mantenimiento | ¿Sirve aquí? |
|---|---|---|---|---|
| **MediaLyze** | `frederikemmer/MediaLyze` (Python/FastAPI/React, SQLite, ffprobe) | AGPL-3.0 | Activo (v0.21.0, nov 2026) | **Parcial**: análisis técnico ffprobe por archivo + integración Jellyfin de solo lectura y playback sync. No verifica si reproduce en plataforma ni idioma hablado ni Drive. Se usa como referencia de arquitectura; nuestro ffprobe/tag sigue su mismo enfoque |
| **Jellystat** | `CyferShepard/Jellystat` (MIT, ~2,1k★) | MIT | Activo (feb 2026) | **No**: estadísticas y watch history (sesiones, usuarios). No verifica por película si el archivo reproduce ni metadatos |
| **Jellyscope** | `SpeeDFireCZE/jellyscope` (Python, 9★) | AGPL-3.0 | Activo (dic 2026) | **No**: estadísticas que cruzan visionado + estado técnico (idiomas, transcodes). No hay veredicto por película ni Drive |
| **Tracearr** | `connorgallopo/Tracearr` | — | Activo (2025) | **No**: monitor en tiempo real de streams/sesiones y account sharing. No verifica el catálogo |
| **Miru** | `hononeko/miru` (Kotlin/Ktor, SQLite) | Apache-2.0 | Activo (dic 2026) | **No**: telemetría y live monitor Plex/Jellyfin, muy rápido. No verifica archivos ni metadatos |
| **Playback Reporting** (plugin oficial Jellyfin) | `jellyfin/jellyfin-plugin-playbackreporting` | GPL | Activo (oficial) | **Complemento**: guarda el historial REAL de reproducciones en SQLite (`PlaybackActivity`) y expone `/user_usage_stats/submit_custom_query`. Sirve como evidencia de que algo ya se reprodujo de verdad; no verifica lo que nadie ha reproducido. Recomendado instalarlo en Lenovo para cruzar con nuestra verificación |
| **jellyfin-graveyard-analytics** | `jackwander/jellyfin-graveyard-analytics` | — | Activo (2026) | **No**: identifica media sin reproducir leyendo la BD de Playback Reporting. Útil para priorizar, no verifica |
| **faster-whisper** | `SYSTRAN/faster-whisper` (PyPI, ~25,5k★) | MIT | Activo | **SÍ**: detección de idioma con probabilidad + transcripción, 4× más rápido que openai-whisper, CPU/GPU. Es nuestro motor de idioma (tiny local, large-v3 en GPU Kaggle/Colab) |
| **whisper.cpp** | `ggml-org/whisper.cpp` (~53,9k★) | MIT | Activo | **Alternativa**: mismo modelo, binario C++ sin Python. No adoptado: faster-whisper es más directo en Python y en Kaggle |
| **openai-whisper-microservice** | `matusstas/openai-whisper-microservice` | — | Activo | **No necesario**: microservicio Docker con API OpenAI-compatible. Añade un servicio; nuestro uso es por lotes, no un servicio |
| **WhisperSubs** (plugin Jellyfin) | `GeiserX/whisper-subs` (C#, 136★, GPL-3.0) | GPL-3.0 | Activo (dic 2026) | **Complemento**: genera subtítulos con whisper.cpp dentro de Jellyfin, con detección de idioma por etiqueta + fallback Whisper. No verifica plataforma/Drive/metadatos. Su enfoque "etiqueta primero, Whisper si falta" es el mismo que adoptamos |
| **jellyfin-apiclient-python** | PyPI `jellyfin-apiclient-python` 1.18.0 | GPL-3.0 | Activo (83k desc/mes) | **Parcial**: cliente API (incompleto por diseño). No adoptado: nuestro cliente stdlib cubre lo que necesitamos (Items/stream/PlaybackInfo/Sessions) sin dependencias |
| **jellyfin-py** | PyPI `jellyfin-py` 12.4.1 (generado OpenAPI) | — | Activo | **Alternativa**: cliente generado de la spec 12.4.0. Viable si el cliente stdlib se queda corto |
| **TMDB API** | `api.themoviedb.org/3` (+ `tmdbsimple` PyPI) | TOS TMDB | Activo | **SÍ**: metadatos en español (`language=es-MX`), póster y elenco. Ya en uso por `verify_tmdb.py`; reutilizado aquí |
| **Jellyfin.Plugin.ArtworkMultiSource** | plugin Jellyfin | — | Activo | **Complemento**: combina pósters TMDb/TVDB con prioridad por idioma. No verifica; podría mejorar los pósters FALTA después |

**Conclusión:** ningún sistema existente verifica por película
"¿reproduce en la plataforma? + ¿archivo OK en Drive? + ¿idioma? +
¿metadatos en español?" en una sola BD. Por eso este módulo **integra**
los mejores (ffprobe/MediaLyze, faster-whisper, TMDB, API Jellyfin,
Playback Reporting como evidencia) en un solo comando, en vez de
reimplementarlos o de instalar un dashboard que no verifica.

## Archivos

| Ruta | Qué es |
|---|---|
| `schema.sql` | Esquema SQLite (plataforma vs Drive separados) |
| `civerplay_verify/` | Paquete: `config`, `db`, `jellyfin_client`, `platform_check`, `drive_check`, `lang_detect`, `metadata_check`, `verify`, `worker`, `cli` |
| `bin/civerplay-verify` | Lanzador único |
| `seed_from_snapshot.py` | Siembra desde `~/workspace/jellyfin-verify/` (movies.json + resultados TMDB) |
| `kaggle/kernel.py` | Análisis Whisper large-v3 en GPU (Kaggle/Colab) |
| `kaggle/civerplay_gpu_verify.ipynb` | Notebook generado (mismo kernel) |
| `kaggle/make_notebook.py` | Generador del notebook |
| `skill/SKILL.md` | Skill reutilizable |
| `lenovo/run_verify_lenovo.bat`, `lenovo/run_worker_lenovo.ps1` | Lanzadores en Lenovo (D:, nada en C:) |
| `tests/test_smoke.py` | Tests (8, stdlib, sin red) |
| `requirements.txt`, `pyproject.toml` | Dependencias (núcleo stdlib; faster-whisper opcional) |

## Limitaciones honestas

- Desde esta VM la plataforma no responde (timeout) y TMDB tampoco
  (egress proxy); por eso la verificación de plataforma y Drive corre en
  Lenovo o en un host con salida, y los metadatos finos ya vienen de la
  corrida TMDB en Lenovo importada con `--seed`.
- Las 2 API keys de Jellyfin en la copia de la DB (`Jellyseerr`,
  `cinema-cache`) daban 401 en la verificación previa: el cliente funciona
  sin clave para el endpoint público y el stream puede exigir clave válida.
  Si el stream exige clave, crear una nueva en el Dashboard de Jellyfin
  (Lenovo) y pasarla por `JELLYFIN_API_KEY`.
- Latino vs castellano solo es fiable con etiqueta de pista; Whisper da el
  idioma, el dialecto por transcripción es heurístico y queda en
  `es-sin-determinar` cuando no hay marcadores claros.
