"""Façade Api exposée au JavaScript (aucune logique : délégation uniquement)."""

import getpass

from teamtask.core import i18n
from teamtask.core.admin import is_admin_mode, require_admin
from teamtask.core.config import AppConfig
from teamtask.core.errors import BusinessRuleError, SchemaTooNewError
from teamtask.core.settings import SettingsStore
from teamtask.core.workspace import Workspace
from teamtask.modules.absences import AbsenceModule
from teamtask.modules.planning import PlanningModule, WorkloadSource
from teamtask.modules.settings import enabled as module_enabled, module_settings
from teamtask.modules.workload import WorkloadService
from teamtask.schema.model import SCHEMA_FORMAT
from teamtask.schema.validation import MISSING
from teamtask.services.admin import AdminService
from teamtask.services.importer import ImportService
from teamtask.services.records import RecordService
from teamtask.services.views import normalize_views
from teamtask.sync.connection import require_sync_connection


MAX_EXPORT_BYTES = 10_000_000


def _ask_save_path(suggested_name):
    """Boîte de dialogue « Enregistrer sous » native (pywebview). Retourne un chemin ou None."""
    import webview
    window = webview.windows[0]
    dialog = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
    result = window.create_file_dialog(dialog, save_filename=suggested_name)
    if not result:
        return None
    return result if isinstance(result, str) else result[0]


class Api:
    def __init__(self, config: AppConfig = None):
        self.config = config or AppConfig.from_env()
        self.config.ensure_dirs()

        self.settings = SettingsStore(self.config)
        i18n.set_language(i18n.resolve_language(
            self.config.language, self.settings.get_local_setting("language")))

        self.workspace = Workspace(self.config, self.settings)
        self.records = self.workspace.records
        self.sync = self.workspace.sync
        self.service = RecordService(self.workspace)
        self.admin = AdminService(self.workspace)
        self.importer = ImportService(self.workspace, self.service)
        self.absences = AbsenceModule(self.workspace)
        self.planning = PlanningModule(self.workspace)
        self.workload = WorkloadService(WorkloadSource(self.workspace), absences=self.absences,
                                        settings=lambda: module_settings(self.workspace.schema(), "workload"))
        self.service.guards.append(self.absences.guard)

    # ----- Administrateur -----
    def is_admin(self):
        """
        - variable TEAMTASK_ADMIN : toujours administrateur (récupération) ;
        - AUCUN administrateur défini dans la configuration partagée : tout le monde peut configurer ;
        - sinon : seuls les noms d'utilisateur du système listés.
        Simple confort : sans serveur, la vraie protection est celle des droits sur le dossier partagé.
        """
        if is_admin_mode():
            return True
        try:
            admins = self.workspace.schema().settings.get("admins", [])
        except Exception:
            return False
        return not admins or self._current_user().casefold() in {a.casefold() for a in admins}

    @staticmethod
    def _current_user():
        try:
            return getpass.getuser()
        except Exception:
            return ""

    def _refuse_admin_lockout(self, operations):
        """Refuse d'enregistrer une liste d'administrateurs qui exclurait celui qui la saisit (sauf TEAMTASK_ADMIN)."""
        if is_admin_mode():
            return
        for operation in operations or []:
            admins = (operation.get("settings") or {}).get("admins") if isinstance(operation, dict) and operation.get("op") == "set_settings" else None
            if admins and self._current_user().casefold() not in {str(a).casefold() for a in admins}:
                raise BusinessRuleError("err.admin.lockout", user=self._current_user())

    # ----- Langue de l'interface -----
    def get_languages(self):
        return {"current": i18n.get_language(), "available": i18n.available_languages()}

    def get_translations(self, language=None):
        return i18n.get_translations(language)

    def set_language(self, language):
        """Change la langue (textes des erreurs backend inclus) et la mémorise pour ce poste."""
        current = i18n.set_language(language)
        try:
            self.settings.set_local_setting("language", current)
        except Exception as e:
            print(f"[Settings] Langue non enregistrée : {e}")
        return i18n.get_translations(current)

    # ----- Paramètres locaux -----
    def get_settings(self):
        return self.settings.get_settings()

    def save_settings(self, new_config):
        result = self.settings.save_settings(new_config)
        if result.get("success"):
            self.workspace.switch_sync_dir(self.settings.sync_dir)
        return result

    def get_version_status(self):
        try:
            shared, status = self.workspace.schema().format, "current"
        except SchemaTooNewError:
            shared, status = None, "outdated"
        return {"status": status, "program_version": SCHEMA_FORMAT, "global_version": shared, "checked": True}

    # ----- Schéma et enregistrements (interface générée depuis le schéma) -----
    def get_ui_schema(self):
        ui = self.service.ui_schema()
        ui["current_user"] = self._current_user()
        ui["admin_open"] = not ui["settings"].get("admins")        # aucun administrateur défini : configuration ouverte à tous
        return ui

    def list_records(self, entity, query=None):
        return self.service.list(entity, query)

    def get_record(self, record_id):
        return self.service.get(record_id)

    @require_sync_connection
    def create_record(self, entity, values, parent_id=None):
        return self.service.create(entity, values, parent_id)

    @require_sync_connection
    def update_record(self, record_id, changes, options=None):
        options = options or {}
        return self.service.update(record_id, changes, options["parent_id"] if "parent_id" in options else MISSING)

    @require_sync_connection
    def delete_record(self, record_id):
        return self.service.delete(record_id)

    @require_sync_connection
    def restore_record(self, record_id):
        return self.service.restore(record_id)

    @require_admin
    @require_sync_connection
    def purge_record(self, record_id):
        return self.service.purge(record_id)

    def get_trash(self):
        return self.service.trash()

    # ----- Modules (rôles du schéma) -----
    def get_planning_data(self, query=None):
        query = query or {}
        return self.planning.scheduler_data(
            filters=query.get("filters"), search=query.get("search"),
            sort=[tuple(s) for s in query["sort"]] if query.get("sort") else None, language=i18n.get_language())

    def get_workload(self, year=None):
        schema = self.workspace.schema()
        if not module_enabled(schema, "workload"):                   # module désactivé ou rôles absents : grille vide
            cfg = module_settings(schema, "workload")
            return {"year": year, "weeks": [], "people": [], "rows": [], "matrix": {}, "absences": {},
                    "thresholds": {"high": cfg["threshold_high"], "full": cfg["threshold_full"]},
                    "current_week_key": None, "enabled": False}
        return {**self.workload.compute_weekly_load(year), "enabled": True}

    def get_absences(self):
        return self.absences.absences()

    def get_absence_scheduler_data(self):
        return self.absences.scheduler_data()

    # ----- Administration du schéma -----
    @require_admin
    def schema_preview(self, base_revision, operations):
        self._refuse_admin_lockout(operations)
        return self.admin.preview(base_revision, operations)

    @require_admin
    @require_sync_connection
    def schema_apply(self, base_revision, operations):
        self._refuse_admin_lockout(operations)
        return self.admin.apply(base_revision, operations)

    @require_admin
    def schema_history(self):
        return self.admin.history()

    @require_admin
    @require_sync_connection
    def schema_restore(self, revision, expected_revision):
        return self.admin.restore(revision, expected_revision)

    @require_admin
    @require_sync_connection
    def regenerate_display_ids(self, entity):
        return self.admin.regenerate_display_ids(entity)

    # ----- Enregistrement d'un fichier exporté (boîte de dialogue native) -----
    def save_text_file(self, suggested_name, content):
        if not isinstance(content, str) or len(content) > MAX_EXPORT_BYTES:
            raise BusinessRuleError("err.import.tooLarge")
        path = _ask_save_path(str(suggested_name or "export.json"))
        if not path:
            return {"saved": False}
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        return {"saved": True, "path": str(path)}

    # ----- Modèles de configuration -----
    @require_admin
    def template_export(self, name="", description=""):
        return self.admin.template_export(name, description)

    @require_admin
    def template_builtin(self):
        return self.admin.template_builtin()

    @require_admin
    def template_load_builtin(self, template_id):
        return self.admin.template_load_builtin(template_id)

    @require_admin
    def template_plan(self, template):
        return self.admin.template_plan(template)

    @require_admin
    @require_sync_connection
    def template_apply(self, template, mode, base_revision):
        return self.admin.template_apply(template, mode, base_revision)

    # ----- Import CSV -----
    def import_analyze(self, entity, content_b64, delimiter=None):
        return self.importer.analyze(entity, content_b64, delimiter)

    def import_preview(self, entity, content_b64, delimiter, mapping, options=None):
        return self.importer.preview(entity, content_b64, delimiter, mapping, options)

    @require_sync_connection
    def import_run(self, entity, content_b64, delimiter, mapping, options=None):
        return self.importer.run(entity, content_b64, delimiter, mapping, options)

    # ----- Vues enregistrées (propres à ce poste) -----
    def get_views(self, entity):
        views = self.settings.get_local_setting("views", {})
        return views.get(entity, []) if isinstance(views, dict) else []

    def save_views(self, entity, views):
        """Remplace la liste des vues d'une entité : [{id, name, filters, search, sort}] (validée, bornée)."""
        clean = normalize_views(self.workspace.schema(), entity, views)
        all_views = self.settings.get_local_setting("views", {})
        all_views = dict(all_views) if isinstance(all_views, dict) else {}
        all_views[entity] = clean
        self.settings.set_local_setting("views", all_views)
        return clean

    # ----- Synchronisation -----
    def check_for_updates(self):
        return self.sync.pull()

    def check_sync_integrity(self):
        return self.sync.verify_consistency()

    @require_sync_connection
    def reset_local_cache(self):
        """
        Bouton du toast d'intégrité : supprime local_cache_v2.db, la recrée vide, recharge le schéma
        partagé puis reconstruit tout depuis le dossier de sync.
        Équivalent de "couper TeamTask, supprimer la DB, relancer".
        """
        return self.sync.rebuild()
