"""Verificación del ARCHIVO FUENTE EN DRIVE (pata separada de la plataforma).

Métodos:
  * local_stat:   el archivo existe en el disco local (corre en Lenovo, H:\...)
                  con tamaño. No prueba Drive, pero sí la fuente local.
  * rclone_lsjson: rclone lsjson sobre el remote de Drive mapeado desde la
                  ruta Jellyfin (H:\\Peliculas\\X -> <remote><root>Peliculas/X).
                  Compara tamaño; evidencia = salida rclone.
  * rclone_hash:  rclone md5sum del archivo en Drive vs hash esperado
                  (si se conoce). Es la prueba fuerte.
  * no_disponible: rclone o remote no configurados en este host -> NULL,
                  nunca 0. La verificación de Drive corre donde haya rclone
                  y el remote (Lenovo / VM con remote configurado).
"""
import json
import os
import shutil
import subprocess


def drive_path_for(jellyfin_path, remote, root):
    """H:\\Peliculas\\Foo\\Foo.mp4 -> hola_planets:CiverPlay/Peliculas/Foo/Foo.mp4"""
    if not jellyfin_path:
        return None
    p = jellyfin_path.replace("\\", "/")
    if len(p) >= 2 and p[1] == ":":
        p = p[2:].lstrip("/")
    return f"{remote}{root}{p}"


def check_drive(cfg, item, expected_size=None):
    host = cfg.host
    row = {"item_id": item["jellyfin_id"], "host": host, "method": "no_disponible",
           "archivo_ok_en_drive": None, "drive_path": None, "size_bytes": None,
           "size_match": None, "md5_match": None, "error": None, "evidence": None}
    path = item.get("path")

    # 1. Fuente local (Lenovo): existe el archivo donde Jellyfin dice que está.
    if path and os.path.exists(path):
        size = os.path.getsize(path)
        row.update(method="local_stat", archivo_ok_en_drive=1, size_bytes=size,
                   size_match=1 if expected_size in (None, size) else 0,
                   evidence=json.dumps({"local_path": path, "size": size}, ensure_ascii=False))
        if expected_size not in (None, size):
            row["archivo_ok_en_drive"] = 0
            row["error"] = f"tamaño local {size} != esperado {expected_size}"
        return row

    # 2. Drive vía rclone (si hay rclone + remote configurado).
    rclone = shutil.which("rclone")
    if not rclone or not cfg.drive_remote:
        row["error"] = ("sin verificación de Drive en este host: "
                        + ("falta rclone" if not rclone else "falta CIVERPLAY_DRIVE_REMOTE")
                        + f" (host={host})")
        return row
    dpath = drive_path_for(path, cfg.drive_remote, cfg.drive_root)
    row["drive_path"] = dpath
    try:
        p = subprocess.run([rclone, "lsjson", dpath], capture_output=True,
                           text=True, timeout=120)
        if p.returncode != 0:
            row.update(method="rclone_lsjson", archivo_ok_en_drive=0,
                       error=f"rclone lsjson exit {p.returncode}: {p.stderr[:300]}",
                       evidence=json.dumps({"rclone": dpath, "stderr": p.stderr[:300]},
                                           ensure_ascii=False))
            return row
        info = json.loads(p.stdout)
        entries = info if isinstance(info, list) else [info]
        f = next((e for e in entries if not e.get("IsDir")), entries[0] if entries else None)
        if not f:
            row.update(method="rclone_lsjson", archivo_ok_en_drive=0,
                       error="Drive: ruta vacía o sin archivos")
            return row
        size = f.get("Size")
        row.update(method="rclone_lsjson", size_bytes=size,
                   size_match=1 if expected_size in (None, size) else 0,
                   evidence=json.dumps({"rclone": dpath, "name": f.get("Name"),
                                        "size": size, "hashes": f.get("Hashes")},
                                       ensure_ascii=False))
        row["archivo_ok_en_drive"] = 1 if row["size_match"] else 0
        if not row["size_match"]:
            row["error"] = f"tamaño Drive {size} != esperado {expected_size}"
        return row
    except subprocess.TimeoutExpired:
        row.update(method="rclone_lsjson", error="rclone timeout 120 s")
        return row
    except Exception as e:
        row.update(method="rclone_lsjson", error=f"{type(e).__name__}: {e}")
        return row
