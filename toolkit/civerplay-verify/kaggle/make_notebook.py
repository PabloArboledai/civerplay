#!/usr/bin/env python3
"""Genera kaggle/civerplay_gpu_verify.ipynb (Kaggle y Colab) embebiendo kernel.py.
Uso: python3 kaggle/make_notebook.py
El notebook resultante: instala faster-whisper, corre kernel.py sobre
manifest.csv y deja results.csv listo para `import-gpu-results`.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "kernel.py"), encoding="utf-8") as f:
    KERNEL = f.read()

CELLS = [
    ("markdown", "# CiverPlay Verify — análisis de idioma en GPU (Kaggle / Colab)\n"
     "\nDetecta el idioma de audio de cada película de CiverPlay (es-latino / "
     "es-castellano / en / otro) con faster-whisper large-v3 en GPU.\n"
     "\n**Antes:** genera el manifiesto con `civerplay-verify export-manifest "
     "--out manifest.csv --only-need-lang` y súbelo como dataset de entrada "
     "(Kaggle) o al runtime (Colab). **Después:** baja `results.csv` y fusiona "
     "con `civerplay-verify import-gpu-results --csv results.csv`.\n"
     "\n> Si una película no se puede muestrear (plataforma caída), queda "
     "anotada con error, no con un idioma inventado."),
    ("markdown", "## 0. GPU disponible"),
    ("code", "!nvidia-smi --query-gpu=name,memory.total --format=csv\n"
             "import torch; print('cuda:', torch.cuda.is_available())"),
    ("markdown", "## 1. Instalar faster-whisper"),
    ("code", "%pip install -q faster-whisper"),
    ("markdown", "## 2. Manifiesto\n\nEn Kaggle: añade el dataset con `manifest.csv` "
     "y ajusta `MANIFEST`. En Colab: sube el archivo y pon `MANIFEST='manifest.csv'`."),
    ("code", "import os, glob\n"
             "print(glob.glob('/kaggle/input/**/manifest.csv', recursive=True))\n"
             "print(glob.glob('manifest.csv'))"),
    ("markdown", "## 3. Análisis (kernel.py embebido)"),
    ("code", "%%writefile /kaggle/working/kernel.py\n" + KERNEL),
    ("code", "%env MANIFEST=/kaggle/input/civerplay-manifest/manifest.csv\n"
             "%env OUT=/kaggle/working/results.csv\n"
             "%env WHISPER_MODEL=large-v3\n"
             "!python3 /kaggle/working/kernel.py"),
    ("markdown", "## 4. Resultados\n\n`results.csv` queda en el output del kernel. "
     "Bájalo y fusiona: `civerplay-verify import-gpu-results --csv results.csv`"),
    ("code", "import pandas as pd\n"
             "df = pd.read_csv('/kaggle/working/results.csv')\n"
             "print(df['lang_detected'].value_counts(dropna=False))\n"
             "print(df['dialect'].value_counts(dropna=False))\n"
             "print('errores:', df['error'].astype(bool).sum())"),
]

nb = {"cells": [], "metadata": {"kernelspec": {"display_name": "Python 3",
       "language": "python", "name": "python3"},
       "language_info": {"name": "python", "version": "3.10"}},
      "nbformat": 4, "nbformat_minor": 5}
for kind, src in CELLS:
    if kind == "markdown":
        nb["cells"].append({"cell_type": "markdown", "metadata": {},
                            "source": src.splitlines(True)})
    else:
        nb["cells"].append({"cell_type": "code", "execution_count": None,
                            "metadata": {}, "outputs": [], "source": src.splitlines(True)})

out = os.path.join(HERE, "civerplay_gpu_verify.ipynb")
with open(out, "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
print("notebook:", out, os.path.getsize(out), "bytes")
