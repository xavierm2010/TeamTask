"""Internationalisation : cohérence des fichiers de langue, repli, erreurs traduites."""
import json
import re
from pathlib import Path

import pytest

from teamtask.api import Api
from teamtask.core import i18n
from teamtask.core.config import AppConfig
from teamtask.core.errors import BusinessRuleError

LOCALES = Path(__file__).resolve().parent.parent / "locales"
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def load(code):
    return json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))


def locale_codes():
    return sorted(p.stem for p in LOCALES.glob("*.json"))


def test_english_and_french_are_available():
    codes = {l["code"] for l in i18n.available_languages()}
    assert {"en", "fr"} <= codes
    assert {l["code"]: l["name"] for l in i18n.available_languages()}["fr"] == "Français"


@pytest.mark.parametrize("code", [c for c in locale_codes() if c != "en"])
def test_every_language_has_exactly_the_english_keys(code):
    en, other = load("en"), load(code)
    assert set(other) == set(en), (
        f"{code}: manquantes={sorted(set(en) - set(other))} en trop={sorted(set(other) - set(en))}")


@pytest.mark.parametrize("code", [c for c in locale_codes() if c != "en"])
def test_placeholders_match_english(code):
    en, other = load("en"), load(code)
    bad = {k: (sorted(set(PLACEHOLDER.findall(en[k]))), sorted(set(PLACEHOLDER.findall(other[k]))))
           for k in en if set(PLACEHOLDER.findall(en[k])) != set(PLACEHOLDER.findall(other[k]))}
    assert not bad, bad


@pytest.mark.parametrize("code", locale_codes())
def test_no_empty_messages_and_valid_meta(code):
    data = load(code)
    assert data["_meta.name"].strip()
    assert all(isinstance(v, str) and v.strip() for v in data.values())


def test_translation_params_and_fallbacks():
    i18n.set_language("fr")
    assert "Marie" in i18n.t("err.personOnLeave", person="Marie")
    assert "congé" in i18n.t("err.personOnLeave", person="Marie")
    assert i18n.t("does.not.exist") == "does.not.exist"          # clé inconnue -> clé
    assert i18n.t("err.schema.unknownField").count("{field}") == 1     # paramètre manquant -> laissé tel quel


def test_missing_key_in_current_language_falls_back_to_english(tmp_path, monkeypatch):
    (tmp_path / "en.json").write_text(json.dumps({"_meta.name": "English", "a": "English A", "b": "B"}))
    (tmp_path / "de.json").write_text(json.dumps({"_meta.name": "Deutsch", "a": "Deutsch A"}))
    monkeypatch.setattr(i18n, "locales_dir", lambda: tmp_path)
    i18n.reload()
    assert i18n.set_language("de") == "de"
    assert (i18n.t("a"), i18n.t("b")) == ("Deutsch A", "B")
    assert {l["code"] for l in i18n.available_languages()} == {"en", "de"}   # une langue = un fichier
    i18n.reload()


def test_plural_forms(tmp_path, monkeypatch):
    (tmp_path / "en.json").write_text(json.dumps({"n_one": "{count} task", "n_other": "{count} tasks", "_meta.name": "E"}))
    (tmp_path / "fr.json").write_text(json.dumps({"n_one": "{count} tâche", "n_other": "{count} tâches", "_meta.name": "F"}))
    monkeypatch.setattr(i18n, "locales_dir", lambda: tmp_path)
    i18n.reload()
    i18n.set_language("en")
    assert [i18n.t("n", count=c) for c in (0, 1, 2)] == ["0 tasks", "1 task", "2 tasks"]
    i18n.set_language("fr")
    assert [i18n.t("n", count=c) for c in (0, 1, 2)] == ["0 tâche", "1 tâche", "2 tâches"]
    i18n.reload()


def test_normalize_and_resolution_order():
    assert i18n.normalize_language("fr_BE.UTF-8") == "fr"
    assert i18n.normalize_language("FR") == "fr"
    assert i18n.normalize_language("xx") is None
    assert i18n.normalize_language("../../etc/passwd") is None     # pas de traversée de chemin
    assert i18n.resolve_language("fr", "en") == "fr"                # env > réglage
    assert i18n.resolve_language(None, "fr") == "fr"                # réglage
    assert i18n.resolve_language("xx", "zz") in {l["code"] for l in i18n.available_languages()}


def test_backend_errors_follow_the_language():
    err = BusinessRuleError("err.personOnLeave", person="Alex")
    i18n.set_language("en")
    assert str(err) == "Not possible: Alex is on leave during this period. Choose another date or another person."
    i18n.set_language("fr")
    assert str(err).startswith("Impossible : Alex est en congé")


def test_real_business_error_is_translated(api, tt):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.save_task_edit({"id": t["id"], "Technicien": "Member 1"})
    api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    act = {"Tache_id": t["id"], "Start_Date": "2026-11-18", "End_Date": "2026-11-19", "Type": "Meeting"}
    api.set_language("fr")
    with pytest.raises(BusinessRuleError, match="est en congé"):
        api.add_activity(act)
    api.set_language("en")
    with pytest.raises(BusinessRuleError, match="is on leave"):
        api.add_activity(act)


def test_language_is_saved_per_workstation(tmp_path):
    cfg = AppConfig.for_data_dir(tmp_path / "p")           # pas de langue imposée
    api = Api(cfg)
    api.set_language("fr")
    assert Api(cfg).get_languages()["current"] == "fr"
    assert Api(AppConfig.for_data_dir(tmp_path / "p", language="en")).get_languages()["current"] == "en"  # env > réglage


def test_get_translations_returns_complete_dictionary():
    res = Api.get_translations(object.__new__(Api), "fr")
    assert res["language"] == "fr"
    assert set(res["messages"]) >= set(load("en"))                  # complété par l'anglais


def test_every_message_code_used_by_the_backend_exists_in_english():
    """Toute clé `err.*` citée dans le code du backend (récursivement) doit exister dans les fichiers de langue."""
    root = Path(__file__).resolve().parent.parent / "teamtask"
    used = set()
    for path in root.rglob("*.py"):
        used |= set(re.findall(r"""["'](err\.[A-Za-z0-9_.]+)["']""", path.read_text(encoding="utf-8")))
    missing = sorted(k for k in used if k not in load("en"))
    assert not missing, missing


def test_no_dead_message_code_is_left_in_the_language_files():
    root = Path(__file__).resolve().parent.parent / "teamtask"
    source = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py"))
    dead = sorted(k for k in load("en") if k.startswith("err.") and k not in source)
    assert not dead, dead
