"""Análisis de idioma en GPU (Kaggle / Google Colab) — autocontenido.

Lee un manifiesto CSV (ver `civerplay-verify export-manifest --out manifest.csv`):
    jellyfin_id,title,year,stream_url,local_path
Por película: baja 30 s de audio del stream con ffmpeg, corre
faster-whisper large-v3 en GPU (int8) y escribe results.csv:
    jellyfin_id,lang_detected,dialect,probability,transcript_sample,model,host,error

Uso en Kaggle (kernel con GPU T4/P100, internet activado):
    1. Sube manifest.csv como dataset de entrada (o pégalo en /kaggle/input/).
    2. Corre este script (o el notebook civerplay_gpu_verify.ipynb).
    3. Baja results.csv del output y fusiona:
         civerplay-verify import-gpu-results --csv results.csv
Uso en Colab: mismo notebook, runtime GPU (T4), sube manifest.csv.

Requisitos: la plataforma (civerplay.inea.mx) debe ser alcanzable desde
Kaggle/Colab (salida a internet). Si el túnel está caído, el script lo
anota como error por película (no inventa idiomas) y se reintenta luego.
Paralelismo: descarga de muestras en 8 hilos; Whisper en GPU por lotes
de 1 (large-v3 int8 ~4,5 GB VRAM; en T4 16 GB cabe). Para 5.737 películas
a ~2-4 s de inferencia por muestra: ~4-6 h en una sola GPU T4; con 2-3
kernels en paralelo (manifiesto partido) baja a ~2 h. Ver README § GPU.
"""
import csv
import json
import os
import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed

MODEL = os.environ.get("WHISPER_MODEL", "large-v3")
MANIFEST = os.environ.get("MANIFEST", "/kaggle/input/civerplay-manifest/manifest.csv")
OUT = os.environ.get("OUT", "/kaggle/working/results.csv")
SAMPLE_OFFSET = int(os.environ.get("SAMPLE_OFFSET", "60"))
SAMPLE_LEN = int(os.environ.get("SAMPLE_LEN", "30"))
DOWNLOAD_WORKERS = int(os.environ.get("DOWNLOAD_WORKERS", "8"))
LIMIT = int(os.environ.get("LIMIT", "0")) or None

LATINO = re.compile(r"\b(vos|che|boludo|wey|güey|órale|chido|parce|chévere|pana|chamo|"
                    r"ándale|neta|güero|menso|chamba|plata|vos sos|tenés|podés)\b", re.I)
CASTELLANO = re.compile(r"\b(vosotros|vale|tío|joder|coño|mola|flipar|guay|chaval|curro|"
                        r"ordenador|móvil|hostia|venga|ostras|sois|tenéis|podéis)\b", re.I)


def dialect_from_transcript(text):
    if not text:
        return "es-sin-determinar", 0.0
    lat, cas = len(LATINO.findall(text)), len(CASTELLANO.findall(text))
    if lat == cas:
        return "es-sin-determinar", 0.0
    if lat > cas:
        return "es-latino", min(0.9, 0.5 + 0.1 * (lat - cas))
    return "es-castellano", min(0.9, 0.5 + 0.1 * (cas - lat))


def download_sample(row, tmpdir):
    wav = os.path.join(tmpdir, f"{row['jellyfin_id']}.wav")
    if os.path.exists(wav) and os.path.getsize(wav) > 0:
        return wav, None
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(SAMPLE_OFFSET), "-i",
           row["stream_url"], "-t", str(SAMPLE_LEN), "-vn", "-ac", "1",
           "-ar", "16000", "-c:a", "pcm_s16le", wav]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if p.returncode == 0 and os.path.exists(wav) and os.path.getsize(wav) > 0:
            return wav, None
        return None, f"ffmpeg exit {p.returncode}: {p.stderr[:200]}"
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def main():
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                               "faster-whisper"])
        from faster_whisper import WhisperModel

    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device={device} model={MODEL}")
    model = WhisperModel(MODEL, device=device,
                         compute_type="int8" if device == "cuda" else "int8")

    with open(MANIFEST, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if LIMIT:
        rows = rows[:LIMIT]
    print(f"películas en manifiesto: {len(rows)}")

    tmpdir = os.environ.get("TMPDIR", "/kaggle/working/samples")
    os.makedirs(tmpdir, exist_ok=True)

    # 1. Descarga de muestras en paralelo (I/O).
    samples = {}
    with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as ex:
        futs = {ex.submit(download_sample, r, tmpdir): r for r in rows}
        for fut in as_completed(futs):
            r = futs[fut]
            samples[r["jellyfin_id"]] = fut.result()
    n_ok = sum(1 for w, e in samples.values() if w)
    print(f"muestras descargadas: {n_ok}/{len(rows)}")

    # 2. Inferencia en GPU, en orden del manifiesto (estable y reanudable).
    host = os.environ.get("HOSTNAME", "kaggle-gpu")
    done = 0
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["jellyfin_id", "lang_detected", "dialect",
                                          "probability", "transcript_sample", "model",
                                          "host", "error"])
        w.writeheader()
        for r in rows:
            wav, err = samples[r["jellyfin_id"]]
            if not wav:
                w.writerow({"jellyfin_id": r["jellyfin_id"], "lang_detected": "",
                            "dialect": "", "probability": "", "transcript_sample": "",
                            "model": MODEL, "host": host, "error": err or "sin muestra"})
                continue
            try:
                segments, info = model.transcribe(wav, beam_size=1, vad_filter=True)
                text = " ".join(s.text for s in segments)[:1000]
                dialect = ""
                prob = round(info.language_probability, 3)
                if info.language == "es":
                    dialect, conf = dialect_from_transcript(text)
                w.writerow({"jellyfin_id": r["jellyfin_id"],
                            "lang_detected": info.language, "dialect": dialect,
                            "probability": prob, "transcript_sample": text,
                            "model": MODEL, "host": host, "error": ""})
            except Exception as e:
                w.writerow({"jellyfin_id": r["jellyfin_id"], "lang_detected": "",
                            "dialect": "", "probability": "", "transcript_sample": "",
                            "model": MODEL, "host": host,
                            "error": f"{type(e).__name__}: {e}"})
            done += 1
            if done % 100 == 0:
                print(f"inferidas: {done}/{len(rows)}", flush=True)
            try:
                os.remove(wav)
            except OSError:
                pass
    print(f"listo: {OUT} ({done} inferidas, {len(rows) - n_ok} sin muestra)")


if __name__ == "__main__":
    main()
