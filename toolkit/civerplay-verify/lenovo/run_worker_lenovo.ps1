# CiverPlay Verify — worker continuo en Lenovo (D:, nada en C:).
# Uso: powershell -ExecutionPolicy Bypass -File D:\civer_media\civerplay-verify\lenovo\run_worker_lenovo.ps1
# Bucle cada 300 s, 4 hilos. Logs en D:\civer_media\civerplay-verify\logs\worker.log.
# No reinicia nada, no toca las bibliotecas Jellyfin (solo lectura por API).
$ErrorActionPreference = "Stop"
Set-Location D:\civer_media\civerplay-verify
$env:CIVERPLAY_HOST = "lenovo"
$env:CIVERPLAY_DB = "D:\civer_media\civerplay-verify\civerplay.db"
# Si la BD canónica debe seguir en el workspace de la VM, sincronizarla
# después (robocopy) en vez de cambiar esta ruta: la BD local es la de trabajo.
python -u civerplay_verify\cli.py worker --interval 300 --parallel 4
