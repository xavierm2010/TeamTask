"""
Internationalisation (backend).

Les textes vivent dans `locales/<code>.json` (un fichier par langue, clés plates à
points, paramètres `{nom}`), partagés avec l'interface : le JavaScript reçoit le
dictionnaire complet via Api.get_translations(). AJOUTER UNE LANGUE = ajouter un
fichier JSON (clé `_meta.name` = nom affiché dans le sélecteur).

Repli : langue courante -> anglais -> clé brute (jamais d'exception).
"""

import json
import locale
import os
import re

from teamtask.core.paths import resource_path

DEFAULT_LANGUAGE = "en"
_CODE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")

_cache = {}
_current = DEFAULT_LANGUAGE


def locales_dir():
    return resource_path("locales")


def _load(code):
    if code in _cache:
        return _cache[code]
    messages = {}
    if _CODE_RE.match(code or ""):
        path = locales_dir() / f"{code}.json"
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                messages = {k: v for k, v in data.items() if isinstance(v, str)}
        except (OSError, ValueError):
            messages = {}
    _cache[code] = messages
    return messages


def reload():
    _cache.clear()


def available_languages():
    """[{"code": "en", "name": "English"}, ...] — découvert dans le dossier locales/."""
    result = []
    try:
        names = sorted(os.listdir(locales_dir()))
    except OSError:
        names = []
    for filename in names:
        code, ext = os.path.splitext(filename)
        if ext != ".json" or not _CODE_RE.match(code):
            continue
        messages = _load(code)
        if messages:
            result.append({"code": code, "name": messages.get("_meta.name", code)})
    return result


def normalize_language(code):
    """'fr_BE', 'fr-BE', 'FR' -> 'fr' si disponible ; None si inconnue."""
    if not code:
        return None
    base = str(code).replace("_", "-").split(".")[0].strip()
    codes = {lang["code"] for lang in available_languages()}
    for candidate in (base, base.split("-")[0].lower()):
        if candidate in codes:
            return candidate
    return None


def detect_system_language():
    try:
        code = locale.getlocale()[0] or os.environ.get("LANG", "")
    except (ValueError, TypeError):
        code = os.environ.get("LANG", "")
    return normalize_language(code)


def resolve_language(env_language=None, saved_language=None):
    """TEAMTASK_LANG > réglage enregistré > langue du système > anglais."""
    return (normalize_language(env_language)
            or normalize_language(saved_language)
            or detect_system_language()
            or DEFAULT_LANGUAGE)


def set_language(code):
    global _current
    _current = normalize_language(code) or DEFAULT_LANGUAGE
    return _current


def get_language():
    return _current


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _plural_suffix(code, count):
    if count is None:
        return None
    one = (count in (0, 1)) if code == "fr" else (count == 1)
    return "_one" if one else "_other"


def t(key, **params):
    """Traduit `key` ; `count=` sélectionne la forme `key_one` / `key_other` si elle existe."""
    suffix = _plural_suffix(_current, params.get("count"))
    candidates = [key + suffix, key] if suffix else [key]
    for code in (_current, DEFAULT_LANGUAGE):
        messages = _load(code)
        for candidate in candidates:
            if candidate in messages:
                try:
                    return messages[candidate].format_map(_SafeDict(params))
                except (ValueError, IndexError):
                    return messages[candidate]
    return key


def get_translations(code=None):
    """Dictionnaire complet pour l'interface : langue demandée par-dessus l'anglais."""
    code = normalize_language(code) or _current
    return {"language": code, "messages": {**_load(DEFAULT_LANGUAGE), **_load(code)}}
