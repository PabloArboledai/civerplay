"""Verificación de REPRODUCCIÓN EN PLATAFORMA (civerplay.inea.mx).

Métodos, en orden de barato a caro (se para en el primer fallo concluyente):
  1. api_stream_head: Range GET de los primeros 256 KiB del stream directo.
  2. playbackinfo:    POST PlaybackInfo, ¿hay MediaSources?
  3. ffmpeg_decode:   ffmpeg decodifica 5 s del stream (prueba real de que
                      el contenido se puede reproducir, no solo servir).
  4. browser_capture: evidencia aportada por el agente principal (navegador
                      en vivo). Un subagente genérico NO opera el navegador.

Regla de honestidad: si la plataforma no responde (timeout/DNS), el
resultado es reproduce_en_plataforma=NULL (sin verificar), NUNCA 0.
Un 0 solo se escribe cuando la plataforma respondió y el stream falló.
"""
import json
import subprocess
import time

from .jellyfin_client import JellyfinClient, JellyfinError


def check_platform(cfg, item, methods=("head", "playbackinfo", "ffmpeg"), ffmpeg_seconds=5):
    """Devuelve dict listo para insertar en platform_checks."""
    host = cfg.host
    base = {"item_id": item["jellyfin_id"], "host": host,
            "reproduce_en_plataforma": None, "http_status": None,
            "bytes_fetched": None, "ffmpeg_exit": None, "error": None,
            "evidence": None, "duration_ms": None}
    t0 = time.time()
    client = JellyfinClient(cfg.jellyfin_url, cfg.jellyfin_api_key, cfg.jellyfin_user_id)
    evidence = {}

    # 0. ¿La plataforma vive? (sin esto, todo lo demás es ruido)
    try:
        info = client.public_info()
        evidence["server"] = {"name": info.get("ServerName"), "version": info.get("Version")}
    except JellyfinError as e:
        base.update(method="api_stream_head",
                    error=f"plataforma inalcanzable desde {host}: {e}",
                    evidence=json.dumps({"stage": "public_info", "base": cfg.jellyfin_url},
                                        ensure_ascii=False))
        base["duration_ms"] = int((time.time() - t0) * 1000)
        return base

    if "head" in methods:
        head = client.stream_head(item["jellyfin_id"])
        evidence["stream_head"] = head
        base["http_status"] = head.get("http_status")
        base["bytes_fetched"] = head.get("bytes")
        if head.get("http_status") in (200, 206) and head.get("bytes", 0) > 0:
            base["method"] = "api_stream_head"
            base["reproduce_en_plataforma"] = 1
        else:
            base.update(method="api_stream_head",
                        reproduce_en_plataforma=0,
                        error=f"stream no servido: HTTP {head.get('http_status')} "
                              f"({head.get('error', 'sin bytes')})")
            base["evidence"] = json.dumps(evidence, ensure_ascii=False)
            base["duration_ms"] = int((time.time() - t0) * 1000)
            return base

    if "playbackinfo" in methods:
        pi = client.playback_info(item["jellyfin_id"])
        evidence["playback_info"] = {"http_status": pi.get("http_status"),
                                     "n_sources": len((pi.get("body") or {}).get("MediaSources") or [])}
        if pi.get("http_status") == 200 and evidence["playback_info"]["n_sources"] > 0:
            base["method"] = "playbackinfo"
        elif pi.get("http_status") is not None:
            base.update(method="playbackinfo", reproduce_en_plataforma=0,
                        error=f"PlaybackInfo sin MediaSources: HTTP {pi.get('http_status')}")
            base["evidence"] = json.dumps(evidence, ensure_ascii=False)
            base["duration_ms"] = int((time.time() - t0) * 1000)
            return base

    if "ffmpeg" in methods:
        url = client.stream_url(item["jellyfin_id"])
        cmd = ["ffmpeg", "-v", "error", "-i", url, "-t", str(ffmpeg_seconds),
               "-f", "null", "-"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            base["ffmpeg_exit"] = p.returncode
            evidence["ffmpeg"] = {"exit": p.returncode, "stderr": p.stderr[:500]}
            if p.returncode == 0:
                base.update(method="ffmpeg_decode", reproduce_en_plataforma=1)
            else:
                base.update(method="ffmpeg_decode", reproduce_en_plataforma=0,
                            error=f"ffmpeg no decodifica el stream (exit {p.returncode}): "
                                  f"{p.stderr[:300]}")
        except subprocess.TimeoutExpired:
            base.update(method="ffmpeg_decode", reproduce_en_plataforma=0,
                        error="ffmpeg timeout 90 s decodificando el stream")
        except FileNotFoundError:
            base.update(method="ffmpeg_decode",
                        error="ffmpeg no instalado en este host; verificado solo por HTTP head")

    base["evidence"] = json.dumps(evidence, ensure_ascii=False)
    base["duration_ms"] = int((time.time() - t0) * 1000)
    return base


def record_browser_capture(item_id, host, evidence_path):
    """Registra una captura de navegador hecha por el agente principal.
    evidence_path: JSON con {played: bool, url, screenshot, error, note}."""
    with open(evidence_path, encoding="utf-8") as f:
        ev = json.load(f)
    return {
        "item_id": item_id, "host": host, "method": "browser_capture",
        "reproduce_en_plataforma": 1 if ev.get("played") else 0,
        "http_status": None, "bytes_fetched": None, "ffmpeg_exit": None,
        "error": ev.get("error"),
        "evidence": json.dumps(ev, ensure_ascii=False),
        "duration_ms": ev.get("duration_ms"),
    }
