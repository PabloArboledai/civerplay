"""Detección de IDIOMA DE AUDIO: español latino vs castellano vs inglés/otro.

Fuentes, en orden:
  1. ffprobe_tag: etiquetas del contenedor (Language + Title de la pista).
     Es la fuente principal: el doblaje latino/castellano suele venir
     etiquetado ("Español Latino", "Castellano", "Spanish (Latin America)").
  2. whisper_*: faster-whisper detect_language sobre una muestra de 30 s
     de audio (tiny en CPU local, large-v3 en GPU Kaggle/Colab).
     Whisper devuelve 'es'/'en' con probabilidad, pero NO distingue
     latino de castellano por sí solo: el dialecto se infiere de la
     transcripción con listas de marcadores léxicos (heurística, baja
     confianza) o queda en 'es-sin-determinar'. Eso se anota tal cual.

Latino vs castellano es una distinción de doblaje, no de idioma: sin
etiqueta ni marcadores claros, el veredicto honesto es es-sin-determinar.
"""
import json
import os
import re
import subprocess

LATINO_MARKERS = re.compile(
    r"\b(vos|che|boludo|wey|güey|órale|chido|parce|chévere|pana|chamo|carajo|"
    r"ándale|neta|padre|güero|menso|chamba|plata|vos sos|tenés|podés)\b", re.I)
CASTELLANO_MARKERS = re.compile(
    r"\b(vosotros|vale|tío|tía|joder|coño|mola|flipar|guay|chaval|curro|"
    r"ordenador|móvil|coger|hostia|venga|ostras|sois|tenéis|podéis)\b", re.I)

# Etiquetas de pista -> dialecto. Se normaliza a minúsculas sin acentos.
LATINO_TOKENS = ("latino", "latam", "latinoamerica", "latinoamérica", "latín",
                 "español latino", "spanish (latin", "neutral", "mex", "argentina")
CASTELLANO_TOKENS = ("castellano", "castilian", "españa", "espana", "spain",
                     "español (españa)", "spanish (spain)", "peninsular")


def _norm(s):
    import unicodedata
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s)
                if unicodedata.category(c) != "Mn")
    return s


def classify_track(language, title):
    """(language, title) de ffprobe/Jellyfin -> (lang, dialecto).
    language: 'spa'/'es'/'eng'/'en'/... ; title: nombre de la pista."""
    lang = (language or "").lower()
    t = _norm(title)
    if lang in ("spa", "es", "es-es", "es-mx", "es-419", "spanish"):
        for tok in LATINO_TOKENS:
            if tok in t:
                return "es", "es-latino"
        for tok in CASTELLANO_TOKENS:
            if tok in t:
                return "es", "es-castellano"
        return "es", "es-sin-determinar"
    if lang in ("eng", "en", "english"):
        return "en", None
    if lang:
        return lang[:2], None
    return None, None


def dialect_from_transcript(text):
    """Heurística léxica sobre la transcripción. Devuelve (dialecto, confianza)."""
    if not text:
        return "es-sin-determinar", 0.0
    lat = len(LATINO_MARKERS.findall(text))
    cas = len(CASTELLANO_MARKERS.findall(text))
    if lat == 0 and cas == 0:
        return "es-sin-determinar", 0.0
    if lat > cas:
        return "es-latino", min(0.9, 0.5 + 0.1 * (lat - cas))
    if cas > lat:
        return "es-castellano", min(0.9, 0.5 + 0.1 * (cas - lat))
    return "es-sin-determinar", 0.0


def check_tags(item):
    """Clasifica cada pista de audio por sus etiquetas. Devuelve lista de rows."""
    rows = []
    audio = item.get("audio") or []
    if isinstance(audio, str):
        try:
            audio = json.loads(audio)
        except Exception:
            audio = []
    for i, track in enumerate(audio):
        lang, dialect = classify_track(track.get("Language"), track.get("Title"))
        rows.append({
            "item_id": item["jellyfin_id"], "method": "ffprobe_tag",
            "audio_index": track.get("Index", i),
            "lang_tag": track.get("Language"),
            "lang_detected": lang, "dialect": dialect, "probability": None,
            "transcript_sample": None, "error": None,
            "evidence": json.dumps({"title": track.get("Title"),
                                    "codec": track.get("Codec"),
                                    "channels": track.get("Channels")}, ensure_ascii=False),
        })
    if not rows:
        rows.append({"item_id": item["jellyfin_id"], "method": "ffprobe_tag",
                     "audio_index": None, "lang_tag": None, "lang_detected": None,
                     "dialect": None, "probability": None, "transcript_sample": None,
                     "error": "sin pistas de audio en los metadatos de Jellyfin",
                     "evidence": None})
    return rows


def extract_sample(stream_url_or_path, out_wav, offset_s=60, duration_s=30):
    """Extrae 30 s de audio mono 16 kHz con ffmpeg. Devuelve True/False."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(offset_s), "-i", stream_url_or_path,
           "-t", str(duration_s), "-vn", "-ac", "1", "-ar", "16000",
           "-c:a", "pcm_s16le", out_wav]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return p.returncode == 0 and os.path.exists(out_wav) and os.path.getsize(out_wav) > 0
    except Exception:
        return False


def check_whisper(item, stream_url_or_path, cfg, model="tiny", audio_index=None):
    """Detecta idioma con faster-whisper sobre una muestra. Opcional: requiere
    `pip install faster-whisper` (+ modelo, ~75 MB tiny). En GPU usar large-v3."""
    row = {"item_id": item["jellyfin_id"], "method": f"whisper_{model}",
           "audio_index": audio_index, "lang_tag": None, "lang_detected": None,
           "dialect": None, "probability": None, "transcript_sample": None,
           "error": None, "evidence": None}
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        row["error"] = "faster-whisper no instalado (pip install faster-whisper)"
        return row
    wav = os.path.join(cfg.tmpdir, f"{item['jellyfin_id']}-sample.wav")
    if not extract_sample(stream_url_or_path, wav):
        row["error"] = "ffmpeg no pudo extraer la muestra de audio del stream"
        return row
    try:
        m = WhisperModel(model, device="cpu", compute_type="int8")
        segments, info = m.transcribe(wav, beam_size=1, vad_filter=True)
        text = " ".join(s.text for s in segments)[:1000]
        row["lang_detected"] = info.language
        row["probability"] = round(info.language_probability, 3)
        row["transcript_sample"] = text
        if info.language == "es":
            dialect, conf = dialect_from_transcript(text)
            row["dialect"] = dialect
            row["probability"] = round(min(row["probability"], 0.5 + conf / 2), 3) \
                if dialect != "es-sin-determinar" else row["probability"]
        row["evidence"] = json.dumps({"model": model, "sample": wav,
                                      "duration": info.duration}, ensure_ascii=False)
    except Exception as e:
        row["error"] = f"{type(e).__name__}: {e}"
    finally:
        if os.path.exists(wav):
            os.remove(wav)
    return row
