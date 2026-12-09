"""Self-test de clean.py con titulos reales rotos (curacion 2026-12-09)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from civerplay.clean import clean_title, canonical_name, is_dirty

CASES = [
    ("0bl!v!on", "oblivion", None),
    ("0guardianes 0de 0la 0 Noche", "guardianes de la Noche", None),
    ("1234 Titanic (1997)", "Titanic", 1997),
    ("Ver Arma Letal 1 Online Gratis", "Arma Letal 1", None),
    ("Coco (2017) 1080p Latino", "Coco", 2017),
    ("✔ Avengers Endgame (2019)", "Avengers Endgame", 2019),
    ("2 Samuel (El Libro de 2 Samuel Biblia Visual) Pelicula completa 2 Samuel",
     "Samuel", None),
    ("IP MAN 4 (2018)", "IP MAN 4", 2018),
    ("La Banda Del Carro Rojo (1978)", "La Banda Del Carro Rojo", 1978),
    ("Titanic", "Titanic", None),
]
fails = 0
for raw, want_name, want_year in CASES:
    name, year = clean_title(raw)
    ok = (name == want_name and year == want_year)
    print(("OK  " if ok else "FAIL"), repr(raw), "->", repr(name), year,
          "" if ok else ("(esperado %r %s)" % (want_name, want_year)))
    fails += 0 if ok else 1
assert not is_dirty("Titanic (1997)")
assert is_dirty("1234 Titanic")
assert is_dirty("Ver Arma Letal 1 Online Gratis")
print("canonico:", canonical_name("0bl!v!on", None), "|", canonical_name("Coco", 2017))
print("FALLOS:", fails)
sys.exit(1 if fails else 0)
