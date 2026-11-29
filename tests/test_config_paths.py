"""Configuration centralisée et chemins indépendants du dossier courant."""
from pathlib import Path

from teamtask.api import Api
from teamtask.core.config import AppConfig, env_flag
from teamtask.core import paths
from teamtask.core.paths import default_data_dir, resource_path


def test_config_from_env(tmp_path):
    env = {"TEAMTASK_DATA_DIR": str(tmp_path / "d"), "TEAMTASK_SYNC_DIR": str(tmp_path / "s"),
           "TEAMTASK_LANG": "fr", "TEAMTASK_DEBUG": "1"}
    c = AppConfig.from_env(env)
    assert c.data_dir == tmp_path / "d"
    assert c.sync_dir_override == str(tmp_path / "s")
    assert (c.language, c.debug) == ("fr", True)
    assert c.db_path.parent == c.settings_file.parent == c.default_sync_dir.parent == c.data_dir


def test_config_defaults_use_user_data_dir():
    c = AppConfig.from_env({})
    assert c.data_dir == default_data_dir()
    assert (c.sync_dir_override, c.language, c.debug) == (None, None, False)


def test_env_flag_values():
    for v in ("1", "true", "YES", " on "):
        assert env_flag("X", {"X": v})
    for v in ("", "0", "false", "no"):
        assert not env_flag("X", {"X": v})
    assert not env_flag("X", {})


def test_bundled_resources_found_regardless_of_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert resource_path("gui/index.html").is_file()
    assert resource_path("locales/en.json").is_file()


def test_runtime_files_stay_in_data_dir(tmp_path, monkeypatch):
    """Aucune écriture dans le dossier courant : tout va dans le dossier de données."""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    data = tmp_path / "data"
    api = Api(AppConfig.for_data_dir(data, language="en"))
    api.create_record("task", {"title": "x"})
    assert list(cwd.iterdir()) == []
    assert (data / "teamtask.db").is_file()
    assert (data / "SYNC_DATA").is_dir()       # dossier de synchro par défaut


def test_sync_dir_env_override_beats_saved_setting(tmp_path):
    saved = tmp_path / "saved"
    forced = tmp_path / "forced"
    cfg = AppConfig.for_data_dir(tmp_path / "data", language="en")
    api = Api(cfg)
    assert api.save_settings({"sync_dir": str(saved)})["success"]
    api2 = Api(AppConfig.for_data_dir(tmp_path / "data", language="en"))
    assert Path(api2.get_settings()["sync_dir"]) == saved
    api3 = Api(AppConfig.for_data_dir(tmp_path / "data", language="en", sync_dir_override=str(forced)))
    assert Path(api3.get_settings()["sync_dir"]) == forced


def test_admin_flag_read_at_call_time(api, monkeypatch):
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    api.schema_apply(api.get_ui_schema()["revision"], [{"op": "set_settings", "settings": {"admins": ["someone-else"]}}])
    monkeypatch.setenv("TEAMTASK_ADMIN", "0")
    assert api.is_admin() is False
    monkeypatch.setenv("TEAMTASK_ADMIN", "true")
    assert api.is_admin() is True


def test_frozen_app_stores_data_next_to_the_executable(tmp_path, monkeypatch):
    exe = tmp_path / "TeamTask" / "TeamTask.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "executable", str(exe))
    assert paths.app_dir() == exe.parent
    assert paths.default_data_dir() == exe.parent
    assert AppConfig.from_env({}).data_dir == exe.parent


def test_falls_back_to_user_data_dir_when_exe_folder_is_read_only(tmp_path, monkeypatch):
    exe = tmp_path / "ProgramFiles" / "TeamTask.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setattr(paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(paths.sys, "executable", str(exe))
    monkeypatch.setattr(paths, "is_writable_dir", lambda p: False)
    assert paths.default_data_dir() == paths.default_user_data_dir()


def test_source_checkout_uses_data_folder_of_the_repository(monkeypatch):
    monkeypatch.delattr(paths.sys, "frozen", raising=False)
    assert paths.app_dir() == paths.project_root() / "data"


def test_is_writable_dir_has_no_side_effect(tmp_path):
    target = tmp_path / "not" / "created"
    assert paths.is_writable_dir(target) is True
    assert not (tmp_path / "not").exists()
