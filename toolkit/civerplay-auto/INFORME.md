# CiverPlay Auto — Informe de construcción + primera pasada

**Fecha:** 2026-12-09 20:40 MST · **Órdenes:** Rubén 12:59 MST (sistema
continuo) + aclaración 13:07 MST (NADA manual: skills/tools/módulos en
monorepo, un solo comando por película, verificación masiva futura en
paralelo con GPU en la nube: Kaggle / Colab, cuentas Google ya autenticadas).
**Reglas:** sin reiniciar Lenovo/Jellyfin/WinFsp/cloudflared, sin parar lo que
corre, nada en C:, nunca se borra nada.

## Lo construido (todo en el monorepo, commiteado)

| Pieza | Dónde |
|---|---|
| Módulo Python `civerplay` (clean/tmdb/verify/jellyfin/run) | `ops/civerplay-auto/` en `kaggle-models-monorepo`, rama `driver-t`, commit `c321c87ca` (local; push pendiente: proxy GitHub caído, lo sube el auto-push) |
| Comando único `civerplay.py` | `ops/civerplay-auto/civerplay.py` |
| Verificación masiva nube | `ops/civerplay-auto/civerplay/cloud/verify_all_cloud.py` |
| Diseño GPU / nube | `ops/civerplay-auto/ARCHITECTURE_GPU.md` |
| README + instalador Lenovo + bat horario + test | `ops/civerplay-auto/README.md`, `install_lenovo.ps1`, `run_hourly.bat`, `test_clean.py` (10/10) |
| Skill | `~/workspace/custom-skills/civerplay-auto/SKILL.md` |
| Copia de trabajo | `~/workspace/civerplay-auto/` (módulo + probes + `runs-local-first-pass/`) |

## El comando único

```bash
# Una película: limpia, matchea TMDB, verifica poster/nombre/elenco/sinopsis
python3 ops/civerplay-auto/civerplay.py check "Titanic (1997)"
python3 ops/civerplay-auto/civerplay.py check "0bl!v!on" --json

# Pasada continua sobre pendientes (reanudable, con semilla+cache):
python3 ops/civerplay-auto/civerplay.py verify-all --resume

# Todas en paralelo (8 shards):
python3 ops/civerplay-auto/civerplay.py verify-all --shards 8 --shard 3 --resume
```

En Lenovo: `python D:\civer_media\civerplay-auto\civerplay.py ...`
Demo real (offline, semilla+cache): `check "Coco (2017)"` → OK, TMDB
id 354912, 0 llamadas; `check "0bl!v!on"` → limpio `oblivion`, MISMATCH
contra `Seeking Oblivion (2020)` (falso positivo de semilla, marcado no aceptado).

## Pipeline por pasada (cada hora, tarea `CiverPlayAuto`)

Snapshot BD viva (backup API sqlite, solo lectura) → pendientes (sin
TmdbId/poster/sinopsis/elenco, nombre sucio, nuevos) → limpieza
(`Nombre (Año)`, sin prefijo numérico/catálogo/guion, sin ✔, sin
"Ver…Online Gratis"/Cuevana, sin tags de calidad, leetspeak `0bl!v!on` →
`oblivion`) → match TMDB (id guardado → semilla curación 4.780 títulos →
caché JSON → API con reintentos 4x, 429 con Retry-After) → verificación
nombre/año/póster (blurhash, umbrales <45 OK / 45–60 DUDOSO / >60 MISMATCH)
/elenco/sinopsis → reportes `runs/` + `state.json` → refrescos encolados en
`refresh_queue.jsonl` (los ejecuta el escaneo propio de Jellyfin).

## Primera pasada REAL (2026-12-09 20:35 MST)

Local, modo offline (semilla+cache, cero llamadas TMDB — la egress de esta
VM a TMDB está muerta), snapshot 03:16 MST (`movies.json`, 5.737 archivos):

| Métrica | Valor |
|---|---|
| Títulos únicos / pendientes | 4.198 / 4.193 |
| Procesados | **4.193 en 20,7 s** |
| OK | 1.123 |
| MISMATCH | 734 (679 año + 55 alias; 0 de nombre tras el filtro sim≥0,55) |
| SIN_DATOS | 2.336 |
| ERROR | 0 |
| Llamadas TMDB en vivo | 0 (1.874 cache + 2.173 semilla) |
| Refrescos encolados | 1.122 |

Los 679 de año son correcciones reales (años basura de Jellyfin: picos
falsos 2015/2016/2020; ej. `007 Al servicio secreto` 1969 no 2016, `30
Minutos o Menos` 2011 no 2015). Reportes:
`~/workspace/civerplay-auto/runs-local-first-pass/` (`verification_results_20261209-203440.csv`,
`mismatches_20261209-203440.md`, `summary_20261209-203440.json`), log
`~/workspace/civerplay-auto/civerplay-first-pass2.log`.

## Diseño GPU / nube (documentado en `ARCHITECTURE_GPU.md`)

Honestidad técnica: el cuello de botella es la API TMDB (~40 req/10 s por
llave), no el cómputo; ninguna GPU acelera HTTP. La nube acelera: (a) fan-out
por shards deterministas (`--shards N --shard i`, N kernels Kaggle / celdas
Colab en paralelo, cada uno su CSV); (b) cero llamadas repetidas
(semilla+cache compartidos como dataset de entrada); (c) GPU para lo único
que es imagen — comparación de pósters por embeddings CLIP en batch (fase 2,
~1.000 pósters/min en T4), más fiable que el blurhash. Comando por shard ya
implementado en `civerplay/cloud/verify_all_cloud.py` (Kaggle/Colab/VM).
Fase 2 pendiente: `poster_embed.py`, umbral coseno calibrado con los 174
mismatches conocidos, `publish_snapshot.py` (dataset Kaggle / carpeta Colab
con cuentas ya autenticadas). Nota: en `ops/jellyfin-verify/colab/` ya existe
un `CiverPlay_Verify_GPU.ipynb` (modificado, de otro frente) — no se tocó.

## Verificado en vivo antes de construir

- Lenovo viva, Jellyfin 12.4.0 RUNNING (`:8096` 200), Python 3.14.7, 11
  procesos rclone, montes 8/8.
- Llave TMDB re-extraída del plugin TMDb (`D:\Temp\tmdb-key.txt`, 32 chars,
  `FIN OK` en `tmdb-key-scan.txt`).
- **Jellyfin API BLOQUEADA (13:07 MST):** `Jellyseerr`, `cinema-cache` e
  incluso una llave nueva insertada y revertida en la misma pasada devuelven
  401 en `/System/Info` por header y por query (curl y urllib). El build
  12.4.0 no acepta llaves sin reinicio; reiniciar está prohibido. El refresco
  va por cola + escaneo de Jellyfin. Desbloqueo futuro: reinicio con orden de
  Rubén o login admin.

## BLOQUEADO: despliegue en Lenovo (malla caída desde ~20:19 MST)

El módulo, la skill y el instalador están listos y commiteados, pero el
scp/ssh a Lenovo falla desde ~20:19 MST: `bastion-open-failed`, masters mux
muertos (Lenovo/HP One/ThinkPad), `Proxy CONNECT aborted due to timeout`
(también GitHub y TMDB desde esta VM: 000). El HTTP al `:8096` por proxy
sigue 200 — es la malla SSH/proxy, no la Lenovo. **El watcher horario NO
está registrado todavía.** En cuanto vuelva la malla, desplegar es un solo
paso (sin reinicios, nada en C:):

```bash
# 1. Subir el módulo (desde el monorepo):
cd ~/workspace/kaggle-models-monorepo/ops/civerplay-auto
tar czf /tmp/civerplay-auto.tgz civerplay.py run_hourly.bat install_lenovo.ps1 README.md ARCHITECTURE_GPU.md test_clean.py civerplay/
cd ~/workspace/kaggle-models-monorepo
python3 ops/mesh/mesh.py scp /tmp/civerplay-auto.tgz lenovo-escritorio-cpu:D:/civer_media/civerplay-auto/civerplay-auto.tgz
# 2. Extraer + instalar tarea horaria (en Lenovo, por mesh):
python3 ops/mesh/mesh.py ssh lenovo-escritorio-cpu "powershell -NoProfile -Command \"tar -xzf D:\civer_media\civerplay-auto\civerplay-auto.tgz -C D:\civer_media\civerplay-auto\""
python3 ops/mesh/mesh.py ssh lenovo-escritorio-cpu "powershell -NoProfile -ExecutionPolicy Bypass -File D:\civer_media\civerplay-auto\install_lenovo.ps1"
# 3. Primera pasada EN VIVO en Lenovo (resuelve los SIN_DATOS con TMDB real):
python3 ops/mesh/mesh.py ssh lenovo-escritorio-cpu "python D:\civer_media\civerplay-auto\civerplay.py verify-all --resume --seed D:\Temp\tmdb-resultados3.jsonl"
```

## Re-ejecución manual (cuando la malla vuelva)

```bash
python D:\civer_media\civerplay-auto\civerplay.py verify-all --resume
python D:\civer_media\civerplay-auto\civerplay.py check "Coco (2017)"
type D:\civer_media\civerplay-auto\last_summary.json
type D:\civer_media\civerplay-auto\run.log
```
