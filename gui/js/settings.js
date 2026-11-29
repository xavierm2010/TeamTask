// ==========================================
// PARAMÈTRES LOCAUX — dossier de synchronisation, langue (la configuration des champs et des listes est dans admin.js)
// ==========================================
/** Remplit le sélecteur de langue (langues découvertes dans locales/*.json par le backend). */
async function populateLanguageSelect() {
    const select = document.getElementById('languageSelect');
    if (!select) return;
    const { available } = await api.getLanguages();
    select.innerHTML = available
        .map(l => `<option value="${escapeHtml(l.code)}">${escapeHtml(l.name)}</option>`)
        .join('');
    select.value = TT.language;
}

async function openSettings() {
    const local = await api.getSettings();
    document.getElementById('syncPathInput').value = local.sync_dir;
    await populateLanguageSelect();
    document.getElementById('btnOpenAdmin').style.display = state.adminMode ? 'block' : 'none';
    document.getElementById('settingsModal').showModal();
}

async function saveSettingsClick() {
    await withLock(async () => {
        const newPath = document.getElementById('syncPathInput').value.trim();
        const selectedLanguage = document.getElementById('languageSelect').value;
        if (!newPath) { showToast(TT.t('settings.pathRequired'), "error"); return; }
        try {
            const result = await api.saveSettings({ sync_dir: newPath });
            if (!result.success) {
                showToast(result.error || TT.t('settings.pathSaveFailed'), "error");
                return;
            }
            // Changement de langue : mémorisé côté backend (textes d'erreur inclus), puis
            // rechargement de l'interface pour que TOUS les libellés suivent.
            if (selectedLanguage && selectedLanguage !== TT.language) {
                await api.setLanguage(selectedLanguage);
                location.reload();
                return;
            }
            document.getElementById('settingsModal').close();
            if (result.path_changed) {                     // un autre dossier = un autre jeu de données
                await pullUpdates();
                await refreshSchema();
                state.filters = defaultFilters();
                renderFilterBar();
                await loadTasks();
                state.absences = await api.getAbsences();
            }
        } catch (e) {
            showToast(TT.failure("toast.failed.saveSettings", e), "error");
        }
    });
}
