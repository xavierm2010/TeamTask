"""
Paramètres des modules (planning, absences, charge), stockés dans les réglages PARTAGÉS du schéma
(`schema.settings["modules"]`) : modifiables dans la configuration, sans toucher au code.

Un module est utilisable quand le schéma lui fournit les RÔLES nécessaires (« disponible ») ET que
l'administrateur ne l'a pas désactivé (« activé »).
"""

import copy

from teamtask.core.errors import SchemaError
from teamtask.modules.roles import ABSENCE, ACTIVITY, TASK, field_with_role, role_keys

DEFAULTS = {
    "planning": {"enabled": True, "title": None},
    "absences": {"enabled": True, "title": None},
    "workload": {
        "enabled": True, "title": None,
        "working_days": [1, 2, 3, 4, 5],            # jours ISO (1 = lundi … 7 = dimanche) comptés comme travaillés
        "absence_percent_per_day": None,            # None = automatique : 100 % / nombre de jours travaillés
        "threshold_high": 70,                       # à partir de ce % : « charge élevée »
        "threshold_full": 100,                      # à partir de ce % : « charge pleine ou dépassée »
    },
}


def _bad(detail):
    raise SchemaError("err.schema.invalid", detail=detail)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_modules(raw):
    """Valide `settings["modules"]` ; lève SchemaError au premier défaut."""
    if raw is None:
        return
    if not isinstance(raw, dict):
        _bad("settings.modules must be an object")
    for name, values in raw.items():
        if name not in DEFAULTS:
            _bad(f"unknown module {name!r}")
        if not isinstance(values, dict):
            _bad(f"settings.modules.{name} must be an object")
        unknown = set(values) - set(DEFAULTS[name])
        if unknown:
            _bad(f"module {name}: unknown parameter(s) {sorted(unknown)}")
        cfg = {**DEFAULTS[name], **values}
        if not isinstance(cfg["enabled"], bool):
            _bad(f"module {name}: enabled must be true/false")
        title = cfg["title"]
        if not (title is None or (isinstance(title, str) and title.strip()) or
                (isinstance(title, dict) and title and all(isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in title.items()))):
            _bad(f"module {name}: title must be a text or one text per language")
        if name == "workload":
            days = cfg["working_days"]
            if (not isinstance(days, list) or not days or len(set(days)) != len(days)
                    or any(isinstance(d, bool) or not isinstance(d, int) or not 1 <= d <= 7 for d in days)):
                _bad("workload.working_days must be a non-empty list of distinct weekdays 1..7")
            pct = cfg["absence_percent_per_day"]
            if pct is not None and (not _is_number(pct) or not 0 < pct <= 100):
                _bad("workload.absence_percent_per_day must be empty (automatic) or a number in ]0, 100]")
            high, full = cfg["threshold_high"], cfg["threshold_full"]
            if not (_is_number(high) and _is_number(full) and 0 < high < full <= 1000):
                _bad("workload thresholds: 0 < threshold_high < threshold_full <= 1000")


def module_settings(schema, name):
    """Réglages effectifs d'un module : valeurs enregistrées par-dessus les défauts."""
    stored = (schema.settings.get("modules") or {}).get(name) or {}
    return {**copy.deepcopy(DEFAULTS[name]), **copy.deepcopy(stored)}


def available(schema, name):
    """Le schéma fournit-il les rôles dont ce module a besoin ?"""
    if name == "planning":
        return all(role_keys(schema, ACTIVITY, "start", "end").values()) and field_with_role(schema, TASK, "title") is not None
    if name == "absences":
        return all(role_keys(schema, ABSENCE, "resource", "start", "end").values())
    if name == "workload":
        return field_with_role(schema, ACTIVITY, "start") is not None
    return False


def enabled(schema, name):
    return available(schema, name) and bool(module_settings(schema, name)["enabled"])
