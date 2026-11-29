# -*- mode: python ; coding: utf-8 -*-
# Construction de l'exécutable :  pyinstaller teamtask.spec
# Les dossiers gui/, locales/ et config/ DOIVENT être embarqués (l'application les lit au démarrage), et tous les
# modules du paquet `teamtask` (les types de champs sont chargés dynamiquement).
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "gui"), "gui"), (str(ROOT / "locales"), "locales"), (str(ROOT / "config"), "config")],
    hiddenimports=collect_submodules("teamtask"),
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="TeamTask",
    icon=str(ROOT / "icon.ico"),
    console=False,        # application à fenêtre ; mettre True pour voir les messages dans une console
)
