"""Garde-fous de packaging : l'exécutable doit embarquer tout ce que l'application lit."""
import re
from pathlib import Path

from teamtask.core.paths import REQUIRED_RESOURCES, missing_resources
from teamtask.schema.types import known_types

ROOT = Path(__file__).resolve().parent.parent
SPEC = (ROOT / "teamtask.spec").read_text(encoding="utf-8")


def test_all_required_resources_exist_in_the_repository():
    assert missing_resources() == []


def test_every_resource_folder_read_by_the_code_is_bundled_by_the_spec():
    """Si le code lit un nouveau dossier via resource_path(...), il doit figurer dans les `datas` du spec."""
    folders = set()
    for path in list((ROOT / "teamtask").rglob("*.py")) + [ROOT / "main.py"]:
        folders |= set(re.findall(r"""resource_path\(\s*["']([\w]+)[/"']""", path.read_text(encoding="utf-8")))
    folders |= {r.split("/")[0] for r in REQUIRED_RESOURCES}
    assert folders, "aucune ressource détectée ?"
    for folder in folders:
        assert f'"{folder}"' in SPEC.split("datas=")[1].split("hiddenimports")[0], f"{folder}/ n'est pas embarqué par teamtask.spec"


def test_spec_collects_dynamically_loaded_modules():
    assert 'collect_submodules("teamtask")' in SPEC and "console=False" in SPEC


def test_builtin_field_types_do_not_depend_on_dynamic_discovery():
    """Les types livrés sont importés statiquement (sinon PyInstaller ne les voit pas)."""
    init = (ROOT / "teamtask" / "schema" / "types" / "__init__.py").read_text(encoding="utf-8")
    for module in ("checkbox", "conversions", "datetime_types", "number", "person", "select", "text"):
        assert module in init.split("pkgutil.iter_modules")[0], module
    assert {"short_text", "select", "person", "date"} <= set(known_types())


def test_a_missing_bundled_schema_gives_a_clear_translated_error(monkeypatch, tmp_path):
    import pytest
    from teamtask.core import i18n
    from teamtask.core.errors import SchemaError
    from teamtask.schema import defaults
    monkeypatch.setattr(defaults, "resource_path", lambda p: tmp_path / "nope" / "default_schema.json")
    with pytest.raises(SchemaError, match="bundled with the application is missing"):
        defaults.default_schema()
    i18n.set_language("fr")
    with pytest.raises(SchemaError, match="embarqué avec l'application est introuvable"):
        defaults.default_schema()


def test_launcher_refuses_to_start_with_missing_files(monkeypatch, capsys):
    import importlib.util
    import sys
    import types
    import pytest
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    spec = importlib.util.spec_from_file_location("launcher_pkg", ROOT / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "missing_resources", lambda: ["config/default_schema.json"])
    with pytest.raises(SystemExit):
        module.main([])
    assert "config/default_schema.json" in capsys.readouterr().err


def test_documented_pyinstaller_command_bundles_everything_and_the_icon_exists():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    command = next(line for line in readme.splitlines() if line.startswith("pyinstaller --onefile"))
    for folder in {r.split("/")[0] for r in REQUIRED_RESOURCES} | {"teamtask"}:
        assert f'--add-data "{folder};{folder}"' in command, folder
    assert "--icon icon.ico" in command and "--noconsole" in command and "main.py" in command
    assert (ROOT / "icon.ico").is_file() and 'icon=str(ROOT / "icon.ico")' in SPEC
    assert (ROOT / "icon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"          # signature d'un fichier .ico
