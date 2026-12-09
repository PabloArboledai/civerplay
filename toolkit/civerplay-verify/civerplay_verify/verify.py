"""Orquestación de UNA película: plataforma + Drive + idioma + metadatos.

Cada pata escribe su propia tabla y falla por separado: que Drive no esté
disponible no impide verificar la plataforma, y viceversa. El veredicto
por película se lee en la vista v_item_status.
"""
import json

from . import db
from .drive_check import check_drive
from .lang_detect import check_tags, check_whisper
from .metadata_check import check_metadata
from .platform_check import check_platform


def item_from_jellyfin_dict(d):
    """Normaliza un ítem de la API de Jellyfin (o del snapshot movies.json)."""
    streams = d.get("MediaStreams") or []
    audio = [s for s in streams if s.get("Type") == "Audio"]
    subs = [s for s in streams if s.get("Type") == "Subtitle"]
    people = d.get("People") or []
    cast = [p.get("Name") for p in people if p.get("Type") == "Actor" and p.get("Name")]
    return {
        "jellyfin_id": d.get("Id") or d.get("id"),
        "title": d.get("Name") or d.get("name"),
        "year": d.get("ProductionYear") or d.get("year"),
        "library": d.get("library"),
        "path": d.get("Path") or d.get("path"),
        "duration_s": (d.get("RunTimeTicks") or 0) / 10_000_000 if d.get("RunTimeTicks") else None,
        "tmdb_id": (d.get("ProviderIds") or {}).get("Tmdb") or d.get("tmdb_id"),
        "imdb_id": (d.get("ProviderIds") or {}).get("Imdb") or d.get("imdb_id"),
        "has_poster": 1 if (d.get("ImageTags") or {}).get("Primary") or d.get("has_poster") else 0,
        "has_overview": 1 if d.get("Overview") else (1 if d.get("has_overview") else 0),
        "overview": d.get("Overview"),
        "cast": cast or d.get("cast") or [],
        "audio": audio,
        "subtitles": subs,
    }


def verify_one(cfg, con, item, do_platform=True, do_drive=True,
               do_lang="tags", do_metadata=True, stream_url=None):
    """Verifica un ítem (dict normalizado o fila de items). Devuelve resumen."""
    if not isinstance(item, dict):
        item = dict(item)
    if "audio_json" in item:
        item = {"jellyfin_id": item["jellyfin_id"], "title": item["title"],
                "year": item["year"], "library": item["library"], "path": item["path"],
                "tmdb_id": item["tmdb_id"], "imdb_id": item["imdb_id"],
                "has_poster": item["has_poster"], "has_overview": item["has_overview"],
                "overview": item["overview"],
                "cast": json.loads(item["cast_json"] or "[]"),
                "audio": json.loads(item["audio_json"] or "[]"),
                "subtitles": json.loads(item["subtitles_json"] or "[]")}
    db.upsert_item(con, item)
    out = {"item_id": item["jellyfin_id"], "title": item["title"]}

    if do_platform:
        row = check_platform(cfg, item)
        row["host"] = cfg.host
        db.insert_check(con, "platform_checks", row)
        out["plataforma"] = row["reproduce_en_plataforma"]
        out["plataforma_error"] = row["error"]
    if do_drive:
        row = check_drive(cfg, item)
        db.insert_check(con, "drive_checks", row)
        out["drive"] = row["archivo_ok_en_drive"]
        out["drive_error"] = row["error"]
    if do_lang:
        tag_rows = check_tags(item)
        for row in tag_rows:
            row["host"] = cfg.host
            db.insert_check(con, "language_checks", row)
        out["idioma_tags"] = [(r["lang_detected"], r["dialect"]) for r in tag_rows]
        if do_lang == "whisper":
            from .jellyfin_client import JellyfinClient
            url = stream_url or JellyfinClient(cfg.jellyfin_url, cfg.jellyfin_api_key).stream_url(item["jellyfin_id"])
            row = check_whisper(item, url, cfg)
            row["host"] = cfg.host
            db.insert_check(con, "language_checks", row)
            out["idioma_whisper"] = (row["lang_detected"], row["dialect"], row["probability"])
    if do_metadata:
        row = check_metadata(cfg, item)
        db.insert_check(con, "metadata_checks", row)
        out["metadata_verdict"] = row["verdict"]
    con.commit()
    return out
