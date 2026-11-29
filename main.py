"""
TeamTask — lanceur.

Toute la logique vit dans le paquet `teamtask/` ; ce fichier ne fait que créer
la fenêtre pywebview. Configuration : variables d'environnement TEAMTASK_*
(voir teamtask/core/config.py).

  python main.py            démarrage normal
  python main.py --demo     données d'exemple fictives dans un dossier temporaire
"""

import argparse
import sys
import tempfile

import webview

from teamtask import __version__
from teamtask.api import Api
from teamtask.core.config import AppConfig
from teamtask.core.paths import missing_resources, resource_path


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="teamtask", description="TeamTask — task and activity management.")
    parser.add_argument("--demo", action="store_true",
                        help="start with fictional sample data in a throw-away data folder")
    parser.add_argument("--version", action="version", version=f"TeamTask {__version__}")
    return parser.parse_args(argv)


def fatal(message):
    """Erreur de démarrage : visible même dans un exécutable sans console (boîte de dialogue Windows)."""
    print(message, file=sys.stderr)
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, "TeamTask", 0x10)
        except Exception:
            pass
    raise SystemExit(1)


def main(argv=None):
    args = parse_args(argv)
    missing = missing_resources()
    if missing:
        fatal("TeamTask cannot start: files bundled with the application are missing / "
              "des fichiers embarqués avec l'application sont introuvables:\n  " + "\n  ".join(missing) +
              "\n\nRebuild the executable with: pyinstaller teamtask.spec  (see README / voir le README)")
    config = AppConfig.from_env()
    if args.demo:
        config = AppConfig.for_data_dir(
            tempfile.mkdtemp(prefix="teamtask-demo-"), language=config.language, debug=config.debug)
    api = Api(config)
    if args.demo:
        from teamtask.demo import seed_demo
        seed_demo(api)
    webview.create_window(
        "TeamTask",
        str(resource_path("gui/index.html")),
        js_api=api,
        width=1920,
        height=1080,
    )
    webview.start(debug=config.debug)


if __name__ == "__main__":
    main()
