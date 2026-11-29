// ==========================================
// VUES ENREGISTRÉES — un nom + les filtres et la recherche courants (propres à ce poste, aucune synchronisation)
// ==========================================
const viewsState = { list: [], currentId: '' };

async function loadViews() {
    try { viewsState.list = await api.getViews('task'); } catch (e) { viewsState.list = []; }
    if (!viewsState.list.some(v => v.id === viewsState.currentId)) viewsState.currentId = '';
    renderViewBar();
}

function renderViewBar() {
    const bar = document.getElementById('viewBar');
    if (!bar) return;
    bar.replaceChildren();
    const select = el('select', { id: 'viewSelect', title: TT.t('views.select') }, [
        el('option', { value: '', text: TT.t('views.all') }),
        ...viewsState.list.map(v => el('option', { value: v.id, text: v.name }))]);
    select.value = viewsState.currentId;
    select.addEventListener('change', () => applyView(select.value));
    const save = el('button', { type: 'button', class: 'btn gris', id: 'viewSaveBtn', title: TT.t('views.save') });
    save.append(document.createElement('star-icon'));            // icône déclarée dans ui-kit.js
    save.addEventListener('click', openViewModal);
    bar.append(select, save);
}

async function applyView(id) {
    viewsState.currentId = id;
    const view = viewsState.list.find(v => v.id === id);
    state.filters = view ? { ...defaultFiltersEmpty(), ...view.filters } : defaultFilters();
    state.searchText = view ? view.search : '';
    const search = document.getElementById('searchInput');
    if (search) search.value = state.searchText;
    renderFilterBar();
    await loadTasks();
}

/** Une vue enregistrée reproduit exactement ses filtres : on ne remet pas le filtre « actifs » par défaut en plus. */
function defaultFiltersEmpty() { return {}; }

function openViewModal() {
    const current = viewsState.list.find(v => v.id === viewsState.currentId);
    document.getElementById('viewName').value = current ? current.name : '';
    document.getElementById('btnViewSaveNew').style.display = current ? '' : 'none';
    document.getElementById('btnViewDelete').style.display = current ? '' : 'none';
    document.getElementById('viewModal').showModal();
}

async function saveCurrentView(asNew) {
    const name = document.getElementById('viewName').value.trim();
    if (!name) { showToast(TT.t('err.view.nameRequired'), 'warning'); return; }
    const snapshot = { name, filters: JSON.parse(JSON.stringify(state.filters)), search: state.searchText.trim(), sort: [] };
    const existing = viewsState.list.find(v => v.id === viewsState.currentId);
    let list;
    if (existing && !asNew) list = viewsState.list.map(v => (v.id === existing.id ? { ...snapshot, id: existing.id } : v));
    else list = [...viewsState.list, snapshot];
    await withLock(async () => {
        try {
            const saved = await api.saveViews('task', list);
            viewsState.list = saved;
            const wanted = saved.find(v => v.name === name);
            viewsState.currentId = wanted ? wanted.id : '';
        } catch (e) { showToast(TT.failure('toast.failed.views', e), 'error'); return; }
        document.getElementById('viewModal').close();
        renderViewBar();
        showToast(TT.t('views.saved'), 'success');
    });
}

async function deleteCurrentView() {
    const list = viewsState.list.filter(v => v.id !== viewsState.currentId);
    await withLock(async () => {
        try { viewsState.list = await api.saveViews('task', list); }
        catch (e) { showToast(TT.failure('toast.failed.views', e), 'error'); return; }
        document.getElementById('viewModal').close();
        viewsState.currentId = '';
        renderViewBar();
        showToast(TT.t('views.deleted'), 'success');
    });
    await applyView('');
}
