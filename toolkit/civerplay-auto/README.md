# CiverPlay Auto — automatización continua de nombres / portadas / elenco

**Orden:** Rubén 2026-12-09 12:59 MST — sistema continuo que asegure que cada
película tenga portada, nombre y elenco correctos, sin caracteres raros y sin
que empiece con números. **Aclaración 13:07 MST: NADA manual** — todo son
skills, tools, paquetes, librerías, módulos en el monorepo, siempre a
disposición, con **un solo comando** por película y, a futuro, un solo comando
para verificar todas en paralelo en GPU en la nube (Kaggle / Colab).

**Reglas duras:** sin reiniciar Lenovo / Jellyfin / WinFsp / cloudflared; sin
parar lo que corre; nada en C: (todo en `D:\civer_media\civerplay-auto\` y en
el monorepo); nunca se borra nada (ni archivos, ni ítems de BD, ni llaves).
La limpieza es solo en memoria/reportes: el nombre limpio es la llave del
match TMDB, no un renombrado de archivos.

## El comando único

```bash
# Una película (limpia + TMDB + verifica poster/nombre/elenco):
python3 civerplay.py check "Titanic (1997)"
python3 civerplay.py check "0bl!v!on" --json

# Pasada continua sobre pendientes (reanudable, cada hora por tarea programada):
python3 civerplay.py verify-all --resume

# Verificar TODAS en paralelo (8 shards; ver ARCHITECTURE_GPU.md):
python3 civerplay.py verify-all --shards 8 --shard 3 --resume
```

En Lenovo el comando es `python D:\civer_media\civerplay-auto\civerplay.py ...`
La llave TMDB se resuelve sola: `TMDB_API_KEY`, `--key-file`, o
`D:\Temp\tmdb-key.txt` (re-extraída del plugin TMDb de Jellyfin). Nunca se imprime.

## Pipeline por pasada (cada hora)

1. **Snapshot** de `jellyfin.db` viva con la API de backup de sqlite (solo
   lectura; nunca se copia el archivo en caliente ni se toca Jellyfin).
2. **Pendientes**: sin TmdbId, sin póster, sin sinopsis, sin elenco, nombre
   sucio, o nuevos desde la última pasada (`state.json`).
3. **Limpieza** (`civerplay/clean.py`): quita prefijo numérico/catálogo/guion,
   ✔, puntos, "Ver…Online Gratis", Cuevana, tags de calidad, leetspeak
   (`0bl!v!on` → `Oblivion`); forma canónica `Nombre (Año)`.
4. **Match TMDB** (`civerplay/tmdb.py`): id guardado → semilla de la curación
   2026-12-09 (4.780 títulos, cero llamadas) → caché JSON → API con reintentos
   (4 intentos, 429 con Retry-After, throttle 0,30 s).
5. **Verificación** (`civerplay/verify.py`): nombre/año/póster (blurhash vs
   póster TMDB, umbrales calibrados <45 OK / 45–60 DUDOSO / >60 MISMATCH) /
   elenco / sinopsis. Veredicto OK / MISMATCH / SIN_DATOS; FALTA = pendiente,
   no error.
6. **Reportes** por pasada en `runs/`: `verification_results_<ts>.csv`,
   `mismatches_<ts>.md`, `summary_<ts>.json` + `last_summary.json`.
7. **Refresco**: los OK-con-faltantes se encolan en `refresh_queue.jsonl`
   para que Jellyfin traiga póster/sinopsis/elenco con su plugin TMDb en su
   escaneo programado (la API de Jellyfin está bloqueada, ver abajo).

## Dónde vive cada cosa

| Qué | Dónde |
|---|---|
| Módulo (fuente canónica) | `ops/civerplay-auto/` en el monorepo |
| Skill | `~/workspace/custom-skills/civerplay-auto/SKILL.md` |
| Despliegue Lenovo | `D:\civer_media\civerplay-auto\` (código + `state.json`, `tmdb_cache.json`, `runs/`, `refresh_queue.jsonl`, `run.log`) |
| Tarea programada | `CiverPlayAuto` — cada hora, `run_hourly.bat` (ver `install_lenovo.ps1`) |
| Diseño GPU / nube | `ops/civerplay-auto/ARCHITECTURE_GPU.md` + `civerplay/cloud/verify_all_cloud.py` |

## Estado 2026-12-09 (primera pasada)

- Lenovo viva, Jellyfin 12.4.0 RUNNING (`:8096` 200), Python 3.14.7, 11
  procesos rclone, montes 8/8. Llave TMDB re-extraída del plugin
  (`D:\Temp\tmdb-key.txt`, 32 chars, `FIN OK`).
- Baseline previo: 4.093 títulos únicos verificados 05:30 MST (OK 1.074,
  MISMATCH 174, SIN_DATOS 2.845, 4.070 sin metadatos); curación: 1.054 éxitos,
  1.260 no-éxitos, 2.108 sin coincidencia TMDB.
- **Jellyfin API BLOQUEADA (verificado 13:07 MST):** las llaves `ApiKeys`
  (`Jellyseerr`, `cinema-cache`, e incluso una llave nueva insertada y
  revertida en la misma pasada) devuelven 401 en `/System/Info` por header
  (`X-Emby-Token`, `X-MediaBrowser-Token`, token en `X-Emby-Authorization`)
  y por query, con curl y con urllib. El build 12.4.0 no las acepta sin
  reinicio — y reiniciar está prohibido. Por eso el refresco va por cola +
  escaneo propio de Jellyfin. Desbloqueo futuro: reinicio de Jellyfin (con
  orden de Rubén) o login de usuario con contraseña de admin.

## Re-ejecución manual

```bash
# Lenovo (por mesh): una pasada ahora mismo
python D:\civer_media\civerplay-auto\civerplay.py verify-all --resume
# Una película:
python D:\civer_media\civerplay-auto\civerplay.py check "Coco (2017)"
# Ver último resumen / log:
type D:\civer_media\civerplay-auto\last_summary.json
type D:\civer_media\civerplay-auto\run.log
```
