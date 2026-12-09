#!/usr/bin/env python3
"""COMANDO UNICO CiverPlay Auto.

Uso (desde el monorepo, o desde D:\\civer_media\\civerplay-auto en Lenovo):
  Una pelicula:
    python3 civerplay.py check "Titanic (1997)"
    python3 civerplay.py check "0bl!v!on" --json
  Todas las pendientes (pasada continua, reanudable):
    python3 civerplay.py verify-all --resume
    python3 civerplay.py verify-all --limit 200
  Paralelo por shards (Kaggle / Colab / varias consolas):
    python3 civerplay.py verify-all --shards 8 --shard 3 --resume

La llave TMDB se resuelve: env TMDB_API_KEY, --key-file, o
D:\\Temp\\tmdb-key.txt en Lenovo. Nunca se imprime.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from civerplay.run import main

if __name__ == "__main__":
    sys.exit(main())
