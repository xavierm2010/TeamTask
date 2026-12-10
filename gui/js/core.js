/*
 * TeamTask — frontend.
 *
 * Architecture :
 *   api.*      -> seul point de contact avec pywebview.api (aucun appel direct ailleurs).
 *   state      -> source de vérité unique (schéma, tâches, filtres, vue active, absences).
 *   render*()  -> lit `state` et met à jour le DOM. Ne fait JAMAIS d'appel API.
 *   handlers   -> réagissent aux events DOM (délégation), modifient `state` via les
 *                 actions, puis déclenchent le rendu concerné.
 *
 * 4 vues (panel-left) : Tâches, Planning (scheduler annuel + hebdo), Charge par
 * personne (workload) et Absences — chacune avec son propre chargement
 * (loadTasks / loadSchedulerData / loadWorkloadView / loadCongeSchedulerData),
 * rafraîchi par le polling de synchronisation toutes les 5s (voir pullUpdates).
 *
 * Règle à respecter en cas de modification : une fonction de rendu ne doit jamais
 * appeler l'API, et un appel API ne doit jamais manipuler le DOM directement.
 */

// Clé renvoyée par le module Charge pour les activités sans personne assignée (WorkloadService.UNASSIGNED).
const UNASSIGNED_KEY = "__UNASSIGNED__";

// Valeur spéciale d'un filtre de liste : « tout sauf l'état final » (voir schema-ui.js : activeFilterItem).
const ACTIVE_ONLY = "__active__";

// ==========================================
// COUCHE API — seul point d'accès à pywebview.api
// ==========================================
const api = {
    // Schéma et enregistrements (génériques : aucun nom de champ ici)
    getUiSchema: () => pywebview.api.get_ui_schema(),
    listRecords: (entity, query) => pywebview.api.list_records(entity, query || {}),
    getRecord: (id) => pywebview.api.get_record(id),
    createRecord: (entity, values, parentId) => pywebview.api.create_record(entity, values, parentId || null),
    updateRecord: (id, changes, options) => pywebview.api.update_record(id, changes, options || null),
    deleteRecord: (id) => pywebview.api.delete_record(id),
    restoreRecord: (id) => pywebview.api.restore_record(id),
    purgeRecord: (id) => pywebview.api.purge_record(id),
    getTrash: () => pywebview.api.get_trash(),

    // Modules (rôles du schéma)
    getPlanningData: (query) => pywebview.api.get_planning_data(query || {}),
    getWorkload: (year) => pywebview.api.get_workload(year || null),
    getAbsences: () => pywebview.api.get_absences(),
    getAbsenceSchedulerData: () => pywebview.api.get_absence_scheduler_data(),

    // Administration du schéma
    schemaPreview: (revision, ops) => pywebview.api.schema_preview(revision, ops),
    schemaApply: (revision, ops) => pywebview.api.schema_apply(revision, ops),
    schemaHistory: () => pywebview.api.schema_history(),
    schemaRestore: (revision, expected) => pywebview.api.schema_restore(revision, expected),
    regenerateDisplayIds: (entity) => pywebview.api.regenerate_display_ids(entity),

    // Modèles de configuration, import CSV, vues enregistrées, enregistrement de fichier
    templateExport: (name, description) => pywebview.api.template_export(name || '', description || ''),
    templateBuiltin: () => pywebview.api.template_builtin(),
    templateLoadBuiltin: (id) => pywebview.api.template_load_builtin(id),
    templatePlan: (template) => pywebview.api.template_plan(template),
    templateApply: (template, mode, revision) => pywebview.api.template_apply(template, mode, revision),
    importAnalyze: (entity, b64, delimiter) => pywebview.api.import_analyze(entity, b64, delimiter || null),
    importPreview: (entity, b64, delimiter, mapping, options) => pywebview.api.import_preview(entity, b64, delimiter, mapping, options || {}),
    importRun: (entity, b64, delimiter, mapping, options) => pywebview.api.import_run(entity, b64, delimiter, mapping, options || {}),
    getViews: (entity) => pywebview.api.get_views(entity),
    saveViews: (entity, views) => pywebview.api.save_views(entity, views),
    saveTextFile: (name, content) => pywebview.api.save_text_file(name, content),

    isAdmin: () => pywebview.api.is_admin(),
    getLanguages: () => pywebview.api.get_languages(),
    getTranslations: (language) => pywebview.api.get_translations(language || null),
    setLanguage: (language) => pywebview.api.set_language(language),
    getSettings: () => pywebview.api.get_settings(),
    saveSettings: (cfg) => pywebview.api.save_settings(cfg),
    getVersionStatus: () => pywebview.api.get_version_status(),
    checkForUpdates: () => pywebview.api.check_for_updates(),
    checkSyncIntegrity: () => pywebview.api.check_sync_integrity(),
    resetLocalCache: () => pywebview.api.reset_local_cache(),
};

// ==========================================
// ÉTAT — source de vérité unique côté JS
// ==========================================
const state = {
    schema: null,             // schéma pour l'interface (api.getUiSchema) : champs, listes, personnes, identifiants
    tasks: [],                // enregistrements « task » affichés (filtres appliqués)
    activeView: 'tasks',
    detailTaskId: null,       // tâche affichée dans le panneau de détail
    filters: {},              // { clé de champ: [valeurs] } — construit depuis le schéma (voir tasks.js)
    searchText: '',           // recherche plein texte (résolue par le backend)
    workloadYear: new Date().getFullYear(),
    workloadThresholds: { high: 70, full: 100 },   // seuils d'alerte (réglages du module Charge, renvoyés par le backend)
    absences: [],             // [{id, person, name, start, end}] — cache pour le blocage côté client (planning)
    adminMode: false,         // administrateur : purge, configuration du schéma
};

const DEFAULT_ACTIVITY_COLOR = "#999999";

// Verrou anti double-clic (un seul appel API "mutant" à la fois)
let _apiLock = false;
async function withLock(fn) {
    if (_apiLock) return;
    _apiLock = true;
    try {
        await fn();
    } finally {
        _apiLock = false;
    }
}

// ==========================================
// UTILITAIRES SÉCURITÉ (anti-XSS)
// ==========================================
function escapeHtml(str) {
    if (str == null) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// ==========================================
// INDICATEUR DE SYNCHRONISATION
// ==========================================
function setSyncIndicator(active) {
    const el = document.getElementById('syncIndicator');
    if (el) el.classList.toggle('active', active);
}
/**Lance la synchronisation des nouveau fichiers json (checkForUpdates)*/
async function pullUpdates() {
    setSyncIndicator(true);
    try {
        return await api.checkForUpdates();
    } finally {
        setSyncIndicator(false);
    }
}
