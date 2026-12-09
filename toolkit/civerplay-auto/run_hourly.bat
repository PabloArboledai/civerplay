@echo off
REM CiverPlay Auto — pasada horaria. Sin reinicios, nada en C:.
REM Todo vive en D:\civer_media\civerplay-auto\ . Log en run.log (append).
setlocal
cd /d D:\civer_media\civerplay-auto
python civerplay.py verify-all --resume --seed D:\Temp\tmdb-resultados3.jsonl >> run.log 2>&1
echo [%DATE% %TIME%] pasada terminada exit=%ERRORLEVEL% >> run.log
