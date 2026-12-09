@echo off
REM CiverPlay Verify — pasada de verificación en Lenovo (D:, nada en C:).
REM Requisito previo (una vez): copiar esta carpeta a D:\civer_media\civerplay-verify\
REM   xcopy /E /I "%USERPROFILE%\..." D:\civer_media\civerplay-verify\
REM Claves por entorno (nunca en este archivo). La API key de Jellyfin se
REM lee de la variable JELLYFIN_API_KEY; si no está, la plataforma se
REM verifica solo por endpoint público + stream sin clave.
REM Uso: run_verify_lenovo.bat [all|one "Título"] [paralelo]
REM   run_verify_lenovo.bat all 8
REM   run_verify_lenovo.bat one "Titanic"
setlocal
cd /d D:\civer_media\civerplay-verify
if "%~1"=="" (set MODO=all) else (set MODO=%~1)
if "%~2"=="" (set PAR=8) else (set PAR=%~2)
if /i "%MODO%"=="all" (
  python -u civerplay_verify\cli.py all --parallel %PAR%
) else (
  python -u civerplay_verify\cli.py one --title "%~2"
)
endlocal
