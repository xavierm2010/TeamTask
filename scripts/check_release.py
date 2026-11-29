#!/usr/bin/env python3
"""
Contrôles avant publication, et export d'un arbre propre des fichiers à publier.

    python scripts/check_release.py                 vérifie ; les points « à finaliser » sont des avertissements
    python scripts/check_release.py --release       idem, mais les avertissements deviennent des erreurs
    python scripts/check_release.py --export DIR    copie les fichiers suivis par Git (ou, hors Git, l'arbre sans
                                                    les fichiers ignorés) dans DIR, prêt pour `git init`

Code de sortie : 0 = tout va bien, 1 = au moins une erreur.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED = [
    "LICENSE", "NOTICE", "README.md", "README.fr.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
    "CODE_OF_CONDUCT.md", ".gitignore", ".gitattributes", "requirements.txt", "requirements-dev.txt", "pyproject.toml",
    ".github/workflows/ci.yml", ".github/PULL_REQUEST_TEMPLATE.md", ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/feature_request.md", "docs/installation.md", "docs/configuration.md", "docs/architecture.md",
    "docs/development.md", "docs/publishing-checklist.md", "config/default_schema.json", "teamtask.spec",
]
FORBIDDEN_TRACKED = [r"\.db(-wal|-shm)?$", r"(^|/)data/", r"\.private\.json$", r"(^|/)\.hygiene-denylist\.txt$",
                     r"(^|/)SYNC_DATA/", r"(^|/)param/", r"(^|/)\.env"]
PLACEHOLDERS = ["OWNER/REPOSITORY"]            # à remplacer par l'adresse réelle du dépôt
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv", "build", "dist", "data"}
TEXT_SUFFIXES = {".md", ".yml", ".yaml", ".toml", ".txt", ".json", ".py", ".js", ".html", ".css", ".spec"}


def tracked_files():
    """Fichiers qui seront publiés : `git ls-files` si possible, sinon l'arbre sans les dossiers de travail."""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                             capture_output=True, check=True).stdout.decode("utf-8")
        return sorted(Path(p) for p in out.split("\0") if p and (ROOT / p).is_file())
    except (OSError, subprocess.CalledProcessError):
        return sorted(p.relative_to(ROOT) for p in ROOT.rglob("*")
                      if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS))


def check():
    errors, warnings = [], []
    files = tracked_files()
    names = {f.as_posix() for f in files}

    for path in REQUIRED:
        if path not in names:
            errors.append(f"fichier manquant : {path}")

    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8") if (ROOT / "LICENSE").exists() else ""
    if "Apache License" not in license_text or "Version 2.0" not in license_text:
        errors.append("LICENSE n'est pas l'Apache License 2.0")

    for name in sorted(names):
        for pattern in FORBIDDEN_TRACKED:
            if re.search(pattern, name):
                errors.append(f"fichier à ne pas publier : {name}")

    init = (ROOT / "teamtask" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init)
    if not match:
        errors.append("teamtask/__init__.py : __version__ introuvable")
    elif not re.fullmatch(r"\d+\.\d+\.\d+([abc]|rc)?\d*(\.dev\d+)?", match.group(1)):
        errors.append(f"version invalide : {match.group(1)}")
    elif ".dev" in match.group(1):
        warnings.append(f"version de développement ({match.group(1)}) : à fixer au moment de la publication")

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8") if (ROOT / "CHANGELOG.md").exists() else ""
    if "Unreleased" in changelog:
        warnings.append("CHANGELOG.md : la section « Unreleased » est à dater avec la version publiée")

    for f in files:
        if f.suffix.lower() in TEXT_SUFFIXES and f.name not in ("check_release.py", "publishing-checklist.md"):
            try:
                text = (ROOT / f).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for placeholder in PLACEHOLDERS:
                if placeholder in text:
                    warnings.append(f"{f.as_posix()} : remplacer « {placeholder} » par l'adresse du dépôt")
    return errors, warnings


def export(target):
    target = Path(target).resolve()
    if target.exists() and any(target.iterdir()):
        sys.exit(f"{target} existe et n'est pas vide.")
    count = 0
    for rel in tracked_files():
        if any(re.search(p, rel.as_posix()) for p in FORBIDDEN_TRACKED):
            continue
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target / rel)
        count += 1
    print(f"{count} fichiers copiés dans {target}")
    print("Étape suivante :\n"
          f"  cd {target} && git init -b main && git add -A && git commit -m \"Initial commit\"")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release", action="store_true", help="les avertissements deviennent des erreurs")
    parser.add_argument("--export", metavar="DIR", help="exporte l'arbre à publier dans DIR")
    args = parser.parse_args()
    errors, warnings = check()
    for w in warnings:
        print(("ERREUR  " if args.release else "à faire ") + w)
    for e in errors:
        print("ERREUR  " + e)
    if args.export and not errors and not (args.release and warnings):
        export(args.export)
    elif args.export:
        print("Export annulé : corrigez d'abord les erreurs ci-dessus.")
    if not errors and not (args.release and warnings):
        print("OK" if not warnings else f"OK avec {len(warnings)} point(s) à finaliser avant publication")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
