// ==========================================
// INITIALISATION
// ==========================================
let dpYear;
let dpWeek;
let dpConge;
let dpYearDate = new Date().getFullYear();
let dpCongeYearDate = new Date().getFullYear();
let currentWeekStart = getMondayOf(DayPilot.Date.today());
let currentWeekStartFix = getMondayOf(DayPilot.Date.today());

function getMondayOf(date) {
    const dow = date.getDayOfWeek(); // 0 = dimanche ... 6 = samedi
    const diff = (dow === 0) ? -6 : 1 - dow;
    return date.addDays(diff);
}

/**
 * Point d'entrée : appelé par le chargeur de index.html quand TOUS les scripts sont chargés et que l'API Python
 * est prête (voir le chargeur séquentiel : le serveur local de pywebview n'aime pas les requêtes en parallèle).
 */
async function startApp() {
    // La langue doit être chargée AVANT tout rendu (libellés, locale DayPilot).
    try {
        await TT.init(() => api.getTranslations());
    } catch (e) {
        document.body.classList.remove('i18n-pending');   // ne jamais laisser l'interface masquée
        console.error('Chargement des traductions impossible', e);
    }
    registerEventDelegation();
    registerAdminEvents();
    registerImportEvents();
    checkVersionStatus();
    state.adminMode = await api.isAdmin();
    await pullUpdates();
    await refreshSchema();                      // champs, listes et personnes : tout l'écran en est généré
    state.filters = defaultFilters();
    renderFilterBar();
    initYearScheduler();
    initWeekScheduler();
    initCongeScheduler();
    await loadViews();
    await loadTasks();
    switchView('tasks');
    // Cache local des absences (voir findCongeConflict) : chargé dès le démarrage
    // pour que le blocage client soit actif dès la première ouverture du planning.
    state.absences = await api.getAbsences();

    checkSyncIntegrity(); // ne bloque pas le démarrage : simple notification
    // Vérification de la synchro toute les 5 minutes
    setInterval(() => { if (!document.hidden) checkSyncIntegrity(); }, 5 * 60 * 1000);

    // La synchronisation est suspendue quand l'onglet est caché, pour éviter
    // de solliciter le disque partagé inutilement.
    setInterval(async () => {
        if (document.hidden) return;
        const hasUpdates = await pullUpdates();
        if (hasUpdates) {
            const revision = state.schema.revision;
            await refreshSchema();              // la configuration a pu changer sur un autre poste
            if (state.schema.revision !== revision) renderFilterBar();
            await loadTasks();
            state.absences = await api.getAbsences();
            if (state.activeView === 'scheduler') {
                await loadSchedulerData();
            } else if (state.activeView === 'workload') {
                await loadWorkloadView();
            } else if (state.activeView === 'conges') {
                await loadCongeSchedulerData();
            }
        }
    }, 5000);
}

// ==========================================
// VERSION — comparaison programme <-> paramètres globaux partagés
// ==========================================
// SETTINGS_FORMAT_VERSION (teamtask/core/defaults.py) est la version du format des
// paramètres partagés. Au démarrage, le backend l'a comparée à celle du fichier
// global_settings.json (dossier de sync) : si le fichier partagé était en retard,
// il vient d'être mis à jour ; s'il est en avance, un autre poste tourne déjà
// avec une version plus récente de TeamTask.
/**Compare la version local et SYNC_DATA */
async function checkVersionStatus() {
    try {
        const versionStatus = await api.getVersionStatus();
        if (versionStatus && versionStatus.status === 'outdated') {
            showToast(
                TT.t('toast.newVersion'),
                "warning",
                0 // ne disparaît pas tout seul : information importante, à fermer manuellement
            );
        }
    } catch (e) {
        showToast(TT.failure("toast.failed.checkVersion", e), "error");
    }
}

// ==========================================
// INTÉGRITÉ — comparaison DB locale <-> dossier SYNC_DATA
// ==========================================
let lastIntegritySignature = null;
async function checkSyncIntegrity() {
    try {
        const report = await api.checkSyncIntegrity();
        if (!report || report.ok === null || report.ok === undefined) return; // vérification impossible
        if (report.ok) { lastIntegritySignature = null; return; }

        const signature = JSON.stringify([report.missing_in_db, report.missing_in_folder]);
        if (signature === lastIntegritySignature) return; // déjà signalé
        lastIntegritySignature = signature;

        const count = (o) => Object.values(o || {}).reduce((n, ids) => n + ids.length, 0);
        const nDb = count(report.missing_in_db);
        const nFolder = count(report.missing_in_folder);
        console.warn("Local DB <-> sync folder mismatch:", report);

        const parts = [];
        if (nDb) parts.push(TT.t('integrity.missingLocal', { count: nDb }));
        if (nFolder) parts.push(TT.t('integrity.missingFolder', { count: nFolder }));
        showToast(
            TT.t('integrity.mismatch', { details: parts.join(" ; ") }) + ".",
            "error",
            0, // reste affiché jusqu'à fermeture manuelle
            { label: TT.t('integrity.advice'), onClick: resetLocalCache }
        );
    } catch (e) {
        showToast(TT.failure("toast.failed.checkIntegrity", e), "error");
    }
}

/** Supprime local_cache_v2.db et la reconstruit depuis le dossier de synchronisation. */
async function resetLocalCache() {
    const ok = await showConfirm({
        message: TT.t('integrity.resync')
    });
    if (!ok) return;

    setSyncIndicator(true);
    try {
        const report = await api.resetLocalCache();
        lastIntegritySignature = null;
        await refreshSchema();
        renderFilterBar();
        await loadTasks();
        state.absences = await api.getAbsences();
        switchView(state.activeView); // recharge la vue affichée
        if (report && report.ok === false) {
            showToast(TT.t('integrity.resyncWarning'), "warning");
            checkSyncIntegrity();
        } else {
            showToast(TT.t('integrity.resyncSuccess'), "success");
        }
    } catch (e) {
        showToast(TT.failure("toast.failed.resync", e), "error");
    } finally {
        setSyncIndicator(false);
    }
}

// ==========================================
// GESTION DES VUES (ONGLETS)
// ==========================================
function switchView(viewName) {
    if (VIEW_MODULE[viewName] && !moduleUsable(VIEW_MODULE[viewName])) return;   // module désactivé ou sans les rôles requis
    state.activeView = viewName;

    // --- MISE EN ÉVIDENCE DU BOUTON ACTIF ---
    const buttons = document.querySelectorAll('.panel-left .btn[data-view]');
    buttons.forEach(btn => {
        if (btn.getAttribute('data-view') === viewName) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    const viewTasks = document.getElementById('view-tasks');
    const viewScheduler = document.getElementById('view-scheduler');
    const viewWorkload = document.getElementById('view-workload');
    const viewConges = document.getElementById('view-conges');
    const viewTrash = document.getElementById('view-trash');
    if (viewTrash) viewTrash.style.display = viewName === 'trash' ? 'block' : 'none';

    if (viewTasks) viewTasks.style.display = viewName === 'tasks' ? 'block' : 'none';
    if (viewScheduler) viewScheduler.style.display = viewName === 'scheduler' ? 'block' : 'none';
    if (viewWorkload) viewWorkload.style.display = viewName === 'workload' ? 'block' : 'none';
    if (viewConges) viewConges.style.display = viewName === 'conges' ? 'block' : 'none';

    if (viewName === 'scheduler') {
        loadSchedulerData();
        if (dpYear) dpYear.scrollTo(currentWeekStart);
    } else if (viewName === 'workload') {
        loadWorkloadView();
    } else if (viewName === 'trash') {
        loadTrash();
    } else if (viewName === 'conges') {
        loadCongeSchedulerData();
        if (dpConge) dpConge.scrollTo(currentWeekStart);
    }
}
