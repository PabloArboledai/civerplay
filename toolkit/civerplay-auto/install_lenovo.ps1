# Instala CiverPlay Auto en la Lenovo SIN reiniciar nada y sin tocar C:.
# Uso: copiar esta carpeta a D:\civer_media\civerplay-auto\ y correr:
#   powershell -NoProfile -ExecutionPolicy Bypass -File install_lenovo.ps1
# Lo que hace:
#   1. Crea D:\civer_media\civerplay-auto\ (si falta) — todo en D:, nada en C:.
#   2. Registra la tarea programada CiverPlayAuto: cada hora, run_hourly.bat.
#   3. NO toca Jellyfin, WinFsp, cloudflared, rclone ni ningun servicio.
# Reversible: schtasks /delete /tn CiverPlayAuto /f  (y borrar la carpeta).
$ErrorActionPreference = 'Stop'
$dir = 'D:\civer_media\civerplay-auto'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$bat = Join-Path $dir 'run_hourly.bat'
if (-not (Test-Path $bat)) { throw "Falta run_hourly.bat en $dir — copia primero el modulo" }
# Tarea horaria: corre como SYSTEM, aunque nadie haya iniciado sesion.
schtasks /create /tn CiverPlayAuto /tr "`"$bat`"" /sc hourly /mo 1 `
  /ru SYSTEM /rl HIGHEST /f
if ($LASTEXITCODE -ne 0) { throw "schtasks fallo con exit $LASTEXITCODE" }
schtasks /query /tn CiverPlayAuto
Write-Host 'CiverPlayAuto instalada: cada hora, sin reinicios.'
