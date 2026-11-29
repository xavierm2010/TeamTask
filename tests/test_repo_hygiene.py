"""Garde-fou open source : aucun secret ni donnée personnelle dans les fichiers suivis.

- Les motifs de secrets génériques sont toujours vérifiés.
- Les termes propres à votre contexte (noms de personnes, organisation, site…) ne
  doivent JAMAIS figurer dans le dépôt, y compris dans ce fichier : ils sont lus
  dans `.hygiene-denylist.txt` (un terme par ligne, ignoré par Git, local à chaque
  contributeur). Sans ce fichier, cette partie est simplement sautée.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEXT_SUFFIXES = {".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".ini", ".toml", ".yml", ".yaml", ""}
EXCLUDED_DIRS = {"node_modules", ".git", "__pycache__", ".pytest_cache", ".venv", "venv", "build", "dist", "SYNC_DATA", "param"}
EXCLUDED_FILES = {"daypilot-all.src.js", ".hygiene-denylist.txt", "LICENSE", "test_repo_hygiene.py", "package-lock.json"}  # LICENSE : texte standard ; ce fichier contient les motifs eux-mêmes

SECRET_PATTERNS = [
    re.compile(r"""(?i)\b(password|passwd|pwd|secret|api[_-]?key|token)\b\s*[:=]\s*["'][^"'\s]{4,}["']"""),
    re.compile(r"(?i)\b[A-Z]:\\(Users|Documents and Settings)\\"),
    re.compile(r"(?i)(/home|/Users)/[a-z0-9_.-]+/"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"(?i)\b(ssh-rsa|BEGIN (RSA|EC|OPENSSH) PRIVATE KEY)\b"),
]


def tracked_files():
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.name in EXCLUDED_FILES:
            continue
        if any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in TEXT_SUFFIXES:
            yield path


def read(path):
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ""


def test_no_secret_like_content():
    hits = []
    for path in tracked_files():
        text = read(path)
        for pattern in SECRET_PATTERNS:
            for m in pattern.finditer(text):
                hits.append(f"{path.relative_to(ROOT)}: {m.group(0)[:60]!r}")
    assert not hits, "Contenu suspect :\n" + "\n".join(hits)


def test_no_denylisted_terms():
    deny_file = ROOT / ".hygiene-denylist.txt"
    if not deny_file.exists():
        pytest.skip("Pas de .hygiene-denylist.txt local")
    terms = [t.strip().lower() for t in deny_file.read_text(encoding="utf-8").splitlines()
             if t.strip() and not t.startswith("#")]
    # Termes ENTIERS (pas de sous-chaîne : « sap » ne doit pas matcher « disappears »)
    patterns = {t: re.compile(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])") for t in terms}
    hits = []
    for path in tracked_files():
        low = read(path).lower()
        hits += [f"{path.relative_to(ROOT)}: {t!r}" for t, rx in patterns.items() if rx.search(low)]
    assert not hits, "Termes interdits trouvés :\n" + "\n".join(hits)
