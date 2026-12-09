# Diseño GPU / nube — verificar TODAS a velocidad de la luz, en paralelo

**Objetivo (orden Rubén 13:07 MST):** a futuro, con un solo comando, verificar
todas las películas en paralelo, aprovechando al máximo cómputo GPU en la
nube: Kaggle, Google Colab, cuentas Google ya autenticadas.

## Honestidad técnica primero

El cuello de botella real NO es cómputo: es la **API de TMDB**
(~40 req/10 s por llave) y la descarga de pósters. Ninguna GPU acelera una
llamada HTTP. Lo que la nube sí acelera, y este diseño explota:

1. **Fan-out por shards** — el catálogo se parte en N rebanadas disjuntas
   (`--shards N --shard i`, determinista por orden alfabético). N procesos
   en paralelo (N kernels Kaggle, N celdas Colab, N workers locales) sin
   pisarse: cada uno escribe su propio CSV/resumen; al final se concatenan.
2. **Cero llamadas repetidas** — semilla de la curación (4.780 títulos ya
   matcheados) + `tmdb_cache.json` compartido como dataset de entrada: un
   título ya resuelto jamás vuelve a consultar TMDB. La primera pasada
   masiva ya pagó el costo; las siguientes son incrementales.
3. **GPU para lo único que es imagen** — la comparación de póster por
   blurhash (CPU, actual) se sustituye en fase 2 por **embeddings de imagen**
   (CLIP ViT-B/32 o DINOv2, batch en GPU): se incrusta el póster TMDB y la
   carátula de Jellyfin (vía API de imágenes de Jellyfin) y se compara por
   similitud coseno. Eso sí es paralelizable en GPU y es más fiable que el
   blurhash (misma imagen ~35–39/255 de diff; el embedding distingue
   edición/recorte/póster distinto con un umbral único). Un T4 de Kaggle/
   Colab incrusta ~1.000 pósters/minuto en batch.

## Arquitectura

```
snapshot (movies.json) ──► sharding determinista ──► N workers (Kaggle/Colab/VM)
        │                          │                        │
        │                          ▼                        ▼
        │                   semilla + cache TMDB      match + verificacion
        │                   (dataset de entrada)      (nombre/ano/elenco)
        │                          │                        │
        └────────► GPU (fase 2): embeddings de poster ─────┘
                                   │
                                   ▼
                     merge: verification_results_all.csv
                     + mismatches_all.md + summary_all.json
                     (se publican en runs/ de Lenovo)
```

## Dónde corre cada parte

| Parte | Dónde | Por qué |
|---|---|---|
| Snapshot + pendientes + reportes | Lenovo (`D:\civer_media\civerplay-auto\`) | La BD viva y los montes están ahí; el watcher horario corre ahí |
| Verificación masiva (hoy) | Lenovo / esta VM, `--shards 8` | CPU + TMDB; la semilla+cache hacen que sea minutos, no horas |
| Verificación masiva (futuro) | Kaggle kernels (8 en paralelo, GPU T4/P100 gratis, 30 h GPU/semana) y/o Colab (T4 gratis) | Fan-out real; cada kernel corre un `--shard` con el snapshot como dataset |
| Embeddings de póster (fase 2) | Kaggle/Colab GPU, batch | Lo único que usa GPU de verdad |
| TMDB API | desde donde corra el worker | La llave es la del plugin TMDb de Jellyfin (`D:\Temp\tmdb-key.txt`); en Kaggle/Colab va como secreto del kernel/notebook, nunca en el código |

## El comando único (futuro, ya implementado)

```bash
# Local / Lenovo, 8 shards en paralelo (8 consolas o 8 tareas):
for i in 0 1 2 3 4 5 6 7; do
  python3 civerplay.py verify-all --shards 8 --shard $i --resume &
done; wait

# Kaggle (un kernel por shard; SHARD=0..7):
python3 civerplay/cloud/verify_all_cloud.py \
  --movies-json /kaggle/input/civerplay-snap/movies.json \
  --seed /kaggle/input/civerplay-snap/tmdb-resultados3.jsonl \
  --cache /kaggle/input/civerplay-snap/tmdb_cache.json \
  --shards 8 --shard $SHARD --out /kaggle/working/out

# Colab (una celda por shard, o una celda que lanza 8 hilos):
!python3 civerplay/cloud/verify_all_cloud.py \
  --movies-json /content/movies.json \
  --seed /content/tmdb-resultados3.jsonl \
  --shards 8 --shard 0 --out /content/out
```

## Cómo se alimenta la nube (sin nada manual en el futuro)

Hoy el snapshot se exporta con el propio runner (`movies.json` desde la
copia de la BD; el watcher lo regenera cada hora en `runs/`). El dataset de
Kaggle / la carpeta de Colab se actualiza desde ese snapshot + `tmdb_cache.json`
+ `tmdb-resultados3.jsonl` (todo en `D:\civer_media\civerplay-auto\` y en
`~/workspace/civerplay-curacion-exitos-2026-12-09/`). La subida del dataset
usa las cuentas Google ya autenticadas (Kaggle API / `gdown` / Drive) — el
script de publicación vive en `civerplay/cloud/publish_snapshot.py` (fase 2,
cuando Rubén pida el primer despliegue masivo).

## Fase 2 (pendiente, no bloquea la fase 1)

- [ ] `poster_embed.py`: batch de pósters TMDB + carátulas Jellyfin →
      embeddings CLIP en GPU → `poster_embed_cache.npz`.
- [ ] Umbral coseno calibrado contra los 174 mismatches conocidos (misma
      imagen / recorte / póster distinto).
- [ ] `publish_snapshot.py`: snapshot+cache+semilla → dataset Kaggle +
      carpeta Colab con las cuentas ya autenticadas.
- [ ] Kernel Kaggle con `kaggle.json` (GPU T4, 8 kernels en paralelo).

## Límites que el diseño respeta

- TMDB: ~40 req/10 s por llave; throttle 0,30 s por worker; 429 con
  Retry-After; reintentos 4x. Más shards NO superan el límite: lo reparte.
- Kaggle: sesiones máx. 12 h, ~30 h GPU/semana, sin IP pública ni inbound;
  el kernel solo CONSULTA TMDB y escribe CSV (nada de servir modelos).
- Nada se borra, nada se reinicia, nada en C:. La nube solo lee snapshots.
