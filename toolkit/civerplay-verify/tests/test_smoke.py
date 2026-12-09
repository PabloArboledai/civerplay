#!/usr/bin/env python3
"""Smoke tests de civerplay-verify (stdlib, sin red).
Uso: python3 tests/test_smoke.py
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from civerplay_verify import db  # noqa: E402
from civerplay_verify.lang_detect import (  # noqa: E402
    check_tags, classify_track, dialect_from_transcript)
from civerplay_verify.metadata_check import overview_is_spanish  # noqa: E402


class TestLang(unittest.TestCase):
    def test_latino_por_etiqueta(self):
        self.assertEqual(classify_track("spa", "Español Latino"), ("es", "es-latino"))
        self.assertEqual(classify_track("spa", "Spanish (Latin America)"), ("es", "es-latino"))

    def test_castellano_por_etiqueta(self):
        self.assertEqual(classify_track("spa", "Castellano"), ("es", "es-castellano"))

    def test_es_sin_determinar(self):
        self.assertEqual(classify_track("spa", "Español"), ("es", "es-sin-determinar"))
        self.assertEqual(classify_track("spa", None), ("es", "es-sin-determinar"))

    def test_ingles_y_otro(self):
        self.assertEqual(classify_track("eng", "English"), ("en", None))
        self.assertEqual(classify_track("fra", "Français"), ("fr", None))

    def test_dialecto_por_transcripcion(self):
        d, _ = dialect_from_transcript("che boludo, vamos a ver la película, qué bueno")
        self.assertEqual(d, "es-latino")
        d, _ = dialect_from_transcript("vale tío, vamos al cine, qué guay")
        self.assertEqual(d, "es-castellano")
        d, _ = dialect_from_transcript("la casa es grande y bonita")
        self.assertEqual(d, "es-sin-determinar")


class TestMetadata(unittest.TestCase):
    def test_overview_es(self):
        es, _ = overview_is_spanish(
            "Un hombre que vive en la ciudad se encuentra con su familia "
            "después de muchos años y descubre que todo ha cambiado.")
        self.assertEqual(es, 1)
        es, _ = overview_is_spanish(
            "A man living in the city meets his family after many years and "
            "discovers that everything has changed completely.")
        self.assertEqual(es, 0)


class TestDB(unittest.TestCase):
    def test_schema_y_vista(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "t.db")
            con = db.init_db(path)
            db.upsert_item(con, {"jellyfin_id": "ID-1", "title": "Prueba",
                                 "year": 2020, "library": "Películas",
                                 "path": r"H:\Peliculas\Prueba\Prueba.mp4",
                                 "duration_s": 3600, "tmdb_id": None,
                                 "imdb_id": None, "has_poster": 0,
                                 "has_overview": 0, "overview": None,
                                 "cast": [], "audio": [], "subtitles": []})
            db.insert_check(con, "platform_checks", {
                "item_id": "ID-1", "host": "test", "method": "api_stream_head",
                "reproduce_en_plataforma": 1, "http_status": 206,
                "bytes_fetched": 262144, "ffmpeg_exit": None, "error": None,
                "evidence": "{}", "duration_ms": 123})
            db.insert_check(con, "drive_checks", {
                "item_id": "ID-1", "host": "test", "method": "no_disponible",
                "archivo_ok_en_drive": None, "drive_path": None,
                "size_bytes": None, "size_match": None, "md5_match": None,
                "error": "sin rclone", "evidence": None})
            con.commit()
            row = con.execute("SELECT * FROM v_item_status").fetchone()
            self.assertEqual(row["plataforma_ok"], 1)
            self.assertIsNone(row["drive_ok"])  # NULL: sin verificar, no un fallo
            con.close()

    def test_cli_help(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = subprocess.run([sys.executable, os.path.join(here, "civerplay_verify", "cli.py"),
                            "--help"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertIn("one", p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
