# Prueba reproducción REAL de películas de Drive en Jellyfin Lenovo — PARCIAL / BLOQUEADO
**Orden:** Rubén 13:00 MST Dec 9, 2026. **Agente:** subagente playback (sesión 526cf093).
**Servidor:** Jellyfin 12.4.0 "CiverPlay de Sherlyn", Lenovo 192.168.1.86:8096 / 100.74.186.103.
**Cuentas:** hola_planets (`C:\media\cloud_movies`) y miguel_martinez (`C:\media\cloud_movies_miguel`).
**No se reinició nada, no se paró nada, no se borró ni cambió ninguna biblioteca.**

## Veredicto: 0/10 verificadas — la prueba NO se pudo completar (malla caída desde ~13:13 MST)

La malla SSH VM→Lenovo murió a las ~13:13 MST, en mitad de la corrida de prueba, y sigue
caída a las 14:00 MST (último intento `mesh whoami lenovo` rc=124 timeout). Sin ruta a Lenovo
no hay verificación de archivo por monte ni PlaybackInfo/stream. Todo lo de abajo es lo que
SÍ quedó verificado antes del corte + el camino exacto para retomar.

## Lo verificado antes del corte (13:00–13:09 MST, en vivo en Lenovo)

- Lenovo viva: `whoami` = Lenovo-Escritorio-CPU, usuario `lenovo-escritor\usuario`, PRIV:ADMIN.
- Jellyfin vivo: `http://127.0.0.1:8096/System/Info/Public` **200**. Python 3.14.7, sqlite3 3.53.1.
- **BD en vivo 13:08:26 — Películas y Estrenos = 4.868 películas** (coincide exacto con la
  cifra de la orden). Total Movies en BD = 4.915.
- **Pool en los 2 montes = 2.788** (hola_planets 1.624 / miguel_martinez 1.164), solo .mp4/.mkv.
- **Con póster en los 2 montes = 524** (a las 03:03 eran 0: el refresco de metadatos sí funcionó).
- Montes: NO re-verificados por mí (la verificación 8/8 de 12:44–12:50 MST es del agente
  anterior, citada en la orden; mi chequeo de montes iba dentro de la corrida cortada).

## Las 10 elegidas (selección determinista de la BD viva 13:08)

El script eligió 10 (balance 5/5, años distintos, ≥1 con póster, ≥1 sin póster, ≥1 limpio,
≥1 raro). Por un crash de impresión (ver abajo) solo quedaron impresos los 4 primeros
nombres; los 6 restantes NO se inventan: el script los vuelve a elegir igual al relanzarse.

| # | Título (nombre Jellyfin) | Año | Cuenta / monte | Póster | Nombre | Ruta (carpeta) |
|---|---|---|---|---|---|---|
| 1 | Grandma's Boy | 1922 | hola_planets | sí | limpio | `C:\media\cloud_movies\- El Mimado De La Abuelita (1922)\...mp4` |
| 2 | The Last Indian Attack | 1918 | miguel_martinez | sí | limpio | `C:\media\cloud_movies_miguel\El Ultimo Malon (1918)\...mp4` |
| 3 | Santo Vs. La Hija De Frankestein ( ) | 1971 | miguel_martinez | no | limpio | `C:\media\cloud_movies_miguel\Santo Vs. La Hija De Frankestein ( ) (1971)\...mp4` |
| 4 | movie 1284465 | 2023 | hola_planets | no | limpio | `C:\media\cloud_movies\movie 1284465 (2023)\...mp4` |
| 5–10 | (no impresos — ver "Crash") | — | — | — | — | (el script los re-elige al relanzar) |

**Tabla de reproducción pedida: SIN DATOS (0/10).** Ninguna llegó a probarse: ni archivo por
monte, ni PlaybackInfo, ni stream, ni TTFB. No se reporta ningún "reproduce sí/no" porque
no hay evidencia.

## Hallazgos técnicos (reusables, verificados en vivo)

1. **Auth Jellyfin 12.4 en Lenovo: SOLO acepta el header `Authorization: MediaBrowser ...`**
   (`/System/Info` = 200). `X-Emby-Authorization`, `X-MediaBrowser-Token` y `?api_key=` dan
   **401** todos (verificado 13:05). La ApiKey `cinema-cache` (32 car.) SÍ funciona con el
   header `Authorization` — es la misma que usó el refresco de metadatos. El README de
   jellyfin-verify que decía "las 2 keys dan 401" quedó desmentido: era el header, no la key.
2. **Esquema BD:** las películas NO se filtran por `TopParentId` (= `6B40E110-...`, no es el
   id de la biblioteca). El join correcto es `BaseItems JOIN AncestorIds ON ItemId=Id
   WHERE ParentItemId=<id biblioteca>` (columnas `ItemId, ParentItemId`, no `AncestorId`).
   La tabla de streams es `MediaStreamInfos`, vídeo = `StreamType=0` (no existe `MediaStreams`
   ni columna `Type`).
3. **Crash 13:08 (mío, ya corregido):** la consola SSH de Lenovo es cp1252; imprimir un
   nombre con caracteres fuera de cp1252 (el pick #5, nombre raro) mató el script con
   `UnicodeEncodeError`. Corregido con `sys.stdout.reconfigure(errors="replace")` en la
   versión subida a Lenovo a las 13:09.
4. **Trampa de salida perdida:** `ops/ssh_pass_host.py` acumula TODA la salida del pty y la
   escribe solo al terminar el hijo. Si `timeout` mata el lado local, se pierde TODO lo
   impreso (eso pasó con la corrida 13:13: 560 s sin una sola línea aunque el script sí
   pudo haber corrido en Lenovo). Para corridas largas: escribir resultados a archivo en
   Lenovo y bajarlo con scp, nunca depender del stdout del ssh.

## El bloqueo exacto (malla VM→Lenovo caída ~13:13–14:00 MST)

- Directo por proxy CONNECT (hatch-egress-proxy:3130): o se queda retenido sin respuesta
  (30–150 s+, luego timeout), o el CONNECT se establece (~62 s) y el extremo remoto hace
  EOF a los 0,7 s (`relay EOF`). `ssh` rc=255 en todos los intentos (×3 directos + `mesh
  whoami` ×varios). Log: `/home/hatch/.ssh/mux/lenovo.log` (`Connection timed out during
  banner exchange`, `Connection closed by UNKNOWN port 65535`; también hay líneas
  `Permission denied` de otros agentes/intentos).
- Ruta mux por bastión (hp-one, thinkpad): también falla (`master no quedó vivo`); incluso
  `whoami hp-one` se agota (rc=124). Toda la malla desde esta VM está en oleada mala,
  no solo Lenovo.
- Desde esta VM NO hay ruta alternativa: curl directo a 100.74.186.103:8096, 192.168.1.86:8096
  y https://civerplay.inea.mx = 000 en todos (fwdproxy :18080 y proxy :3130 incluidos).
- Hipótesis no probada: saturación del proxy + posible MaxStartups de sshd en Lenovo por los
  reintentos constantes de muchos agentes a la vez. No se tocó nada en Lenovo para probarlo.

## Qué puede haber quedado corriendo en Lenovo (verificar al reconectar)

La corrida de las 13:13 (`python D:\Temp\jf-playback-test.py`, timeout local 560 s) pudo
haber seguido viva en Lenovo tras morir mi lado del ssh (OpenSSH Windows no siempre mata
al hijo). Si terminó, escribió **`D:\Temp\jf-playback-results.json`** con los 10 resultados
completos. Es lo PRIMERO que hay que mirar al recuperar la conexión. Si no existe, el
python ya no corre y hay que relanzar.

## Cómo retomar (1 comando al recuperar la malla)

```bat
REM En Lenovo, por mesh:
powershell -NoProfile -Command "Get-Item D:\Temp\jf-playback-results.json -ErrorAction SilentlyContinue | Select-Object Length,LastWriteTime; Get-Process python -ErrorAction SilentlyContinue | Select-Object Id,StartTime"
REM Si no hay results.json: relanzar (el script ya está en D:\Temp\jf-playback-test.py, versión corregida)
python D:\Temp\jf-playback-test.py
REM Al terminar, bajar el JSON:
REM mesh scp lenovo:'D:\Temp\jf-playback-results.json' ~/workspace/jf-playback-results.json
```

El script hace todo solo: lee la BD en solo lectura, elige 10, por cada una prueba archivo
por el monte (existe + lee 64 KiB, timeout 90 s), POST PlaybackInfo (usuario Ruben,
DeviceProfile directo H.264/HEVC + transcode HLS), GET del stream real con Range (máx 128 KiB,
mide TTFB), cierra la sesión de reproducción, y escribe el JSON + resumen X/10.

## Archivos

- Script de prueba (local + Lenovo `D:\Temp\jf-playback-test.py`):
  [jf-playback-test.py](sandbox://workspace/jf-playback-test.py)
- Diagnóstico de esquema/auth (local + Lenovo `D:\Temp\jf-playback-diag.py`):
  [jf-playback-diag.py](sandbox://workspace/jf-playback-diag.py)
- Este informe: [jf-playback-drive-2026-12-09.md](sandbox://workspace/jf-playback-drive-2026-12-09.md)
