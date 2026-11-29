"""Fixtures communes : fabriquent des instances Api isolées (base locale + dossier
de synchronisation temporaires) ; plusieurs « postes » peuvent partager un dossier."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from teamtask.api import Api  # noqa: E402
from teamtask.core import i18n  # noqa: E402
from teamtask.core.config import AppConfig  # noqa: E402
from tests import scenario_facade as legacy  # noqa: E402
from teamtask.core.errors import BusinessRuleError, SyncConnectionError  # noqa: E402
from teamtask.schema.defaults import default_schema  # noqa: E402


@pytest.fixture(scope="session")
def tt():
    """Raccourci vers les symboles du paquet utilisés par les tests."""
    return SimpleNamespace(
        Api=lambda config: legacy.ScenarioFacade(Api(config)), default_schema=default_schema, BusinessRuleError=BusinessRuleError,
        SyncConnectionError=SyncConnectionError,
        FILTER_NO_TECHNICIEN=legacy.FILTER_NO_TECHNICIEN, FILTER_STATUS_ACTIVE_ONLY=legacy.FILTER_STATUS_ACTIVE_ONLY,
    )


GENERIC_SETTINGS = {
    "Groupe": ["Group A", "Group B"],
    "Type": ["Feature", "Bug"],
    "Status": ["A faire", "En cours", "Terminé"],
    "Priorite": ["High", "Low"],
    "Technicien": [["Member 1", "1"], ["Member 2", "1"], ["Member 3", "0"]],
    "ActiviteType": [["Meeting", 10, "#4A90D9"], ["Development", 50, "#27AE60"]],
}


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch):
    """Tests déterministes : mode admin, langue anglaise, aucune variable TEAMTASK_* héritée."""
    for name in ("TEAMTASK_DATA_DIR", "TEAMTASK_SYNC_DIR", "TEAMTASK_LANG", "TEAMTASK_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    i18n.reload()
    i18n.set_language("en")


@pytest.fixture
def make_api(tmp_path):
    """Fabrique des postes Api isolés ; `shared` permet de partager un dossier de synchro."""

    def _make(name="poste1", shared=None, settings=GENERIC_SETTINGS):
        config = AppConfig.for_data_dir(tmp_path / name, language="en")
        api = legacy.ScenarioFacade(Api(config))
        sync_dir = str(shared or (tmp_path / "shared"))
        assert api.save_settings({"sync_dir": sync_dir})["success"]
        api.save_global_settings(dict(settings))
        api.sync.pull()
        api.sync_dir = sync_dir
        return api

    return _make


@pytest.fixture
def api(make_api):
    return make_api()
