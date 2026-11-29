"""Cohérence interface <-> fichiers de langue (sans navigateur)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUI = ROOT / "gui"
EN = json.loads((ROOT / "locales" / "en.json").read_text(encoding="utf-8"))

JS_FILES = [p for p in (GUI / "js").rglob("*.js")]
USES = [
    re.compile(r"""(?:TT\.(?:t|failure)|\bT)\(\s*['"]([\w.]+)['"]\s*[,)]"""),
    re.compile(r"""data-i18n(?:-[a-z-]+)?=["']([\w.]+)["']"""),
    re.compile(r"""\b(?:labelKey|emptyKey):\s*['"]([\w.]+)['"]"""),
]


def used_keys():
    found = {}
    sources = JS_FILES + [GUI / "index.html"]
    for path in sources:
        if path.name == "i18n.js":      # ses commentaires contiennent des exemples de syntaxe
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in USES:
            for key in pattern.findall(text):
                found.setdefault(key, path.name)
    return found


def test_every_key_used_by_the_interface_exists():
    base = {k.rsplit("_", 1)[0] if k.endswith(("_one", "_other")) else k for k in EN}
    missing = {k: f for k, f in used_keys().items() if k not in EN and k not in base}
    assert not missing, f"clés absentes de locales/en.json : {missing}"


def test_no_leftover_hardcoded_french_in_markup_and_scripts():
    pattern = re.compile(r"[éèàêçôûîùÉ]|\b(Impossible|Enregistrer|Annuler|Supprimer|Aucun)\b")
    offenders = []
    for path in JS_FILES + [GUI / "index.html"]:
        if path.name == "i18n.js":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = re.sub(r"//.*$", "", line)          # commentaires de code exclus
            if code.strip().startswith(("*", "/*")):
                continue
            if pattern.search(code) and "'Terminé'" not in code and "'A faire'" not in code:
                offenders.append(f"{path.name}:{n}: {line.strip()[:80]}")
    assert not offenders, "\n".join(offenders)


def test_old_monolithic_script_is_gone():
    assert not (GUI / "script.js").exists()
    html = (GUI / "index.html").read_text(encoding="utf-8")
    assert "script.js'" not in html.replace("js/", "")
    scripts = re.search(r"var SCRIPTS = \[(.*?)\];", html, re.S).group(1)
    listed = re.findall(r"'([^']+)'", scripts)
    assert listed, "liste de scripts introuvable dans le chargeur"
    for src in listed:
        assert (GUI / src).is_file(), src
    # tout fichier JS applicatif présent sur le disque doit être chargé (sinon fonctions manquantes au démarrage)
    on_disk = {str(p.relative_to(GUI)).replace("\\", "/") for p in (GUI / "js").rglob("*.js")}
    assert on_disk <= set(listed), sorted(on_disk - set(listed))
    assert "<script src=" not in html, "les scripts doivent passer par le chargeur séquentiel (une requête à la fois)"


def test_dynamic_message_keys_exist():
    """Clés construites par concaténation (onglets de configuration, impacts) : vérifiées explicitement."""
    admin = (GUI / "js" / "admin.js").read_text(encoding="utf-8")
    tabs = re.search(r"ADMIN_TABS = \[(.*?)\]", admin).group(1)
    for tab in re.findall(r"'(\w+)'", tabs):
        assert f"admin.tab.{tab}" in EN, tab
    impactful = {"add_optionset", "add_option", "add_field", "deactivate_option", "merge_options", "change_type",
                 "archive_field", "purge_field", "default_cleared", "change_optionset"}
    for op in impactful:
        assert f"impact.{op}" in EN, op


def test_classes_toggled_by_the_scripts_exist_in_the_stylesheet():
    """Une classe basculée par le JS doit avoir une règle CSS : sinon « rien ne se passe » (ex. la description d'une tâche)."""
    css = (GUI / "style.css").read_text(encoding="utf-8")
    js = "\n".join(p.read_text(encoding="utf-8") for p in JS_FILES)
    toggled = set(re.findall(r"classList\.(?:toggle|add)\(\s*['\"]([\w-]+)['\"]", js))
    assert "is-open" in toggled
    missing = sorted(c for c in toggled if not re.search(r"\." + re.escape(c) + r"(?![\w-])", css))
    assert not missing, f"classes sans règle CSS : {missing}"

    for module in ("planning", "absences", "workload"):          # titres de cartes construits par concaténation dans admin.js
        assert f"admin.module.{module}" in EN, module
