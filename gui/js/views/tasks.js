// ==========================================
// TÂCHES — liste, filtres, détail, création (tout est généré depuis le schéma)
// ==========================================
/** Charge les tâches (filtres + recherche résolus par le backend) puis les affiche. */
async function loadTasks() {
    state.tasks = await api.listRecords('task', taskQuery());
    renderTasks();
}

function findTask(id) {
    return state.tasks.find(t => String(t.id) === String(id));
}

/** Champs affichés en colonnes sur chaque carte : visibles en liste, ni titre ni texte long. */
function listFields() {
    return activeFields('task').filter(f => f.visibility.list && f.role !== 'title' && f.type !== 'long_text');
}

function renderTasks() {
    const list = document.getElementById('taskList');
    if (!list) return;
    if (state.tasks.length === 0) {
        list.innerHTML = `<div class="task-list-empty">${escapeHtml(TT.t('tasks.empty'))}</div>`;
        return;
    }
    const fields = listFields();
    list.style.setProperty('--task-field-count', fields.length);
    list.innerHTML = state.tasks.map(t => taskRowHtml(t, fields)).join('');
}

function taskFieldText(task, field) {
    const text = formatValue(field, task.data[field.key]);
    if (text) return text;
    return field.type === 'person' ? TT.t('field.unassigned') : (field.type === 'date' ? TT.t('field.unscheduled') : '—');
}

function taskRowHtml(task, fields) {
    const done = isTaskDone(task);
    const titleField = fieldByRole('task', 'title');
    const infoFields = activeFields('task').filter(f => f.type === 'long_text' && f.visibility.list && task.data[f.key]);
    const info = infoFields.map(f => task.data[f.key]).join('\n\n');
    const { initial, final } = statusInfo();
    const columns = fields.map(f => `
        <div class="task-list-card-field">
            <span class="task-list-card-field-label">${escapeHtml(f.label)}</span>
            <span class="task-list-card-field-text">${escapeHtml(taskFieldText(task, f))}</span>
        </div>`).join('');

    return `
        <article class="task-list-card ${done ? 'terminer' : ''}" data-task-id="${escapeHtml(task.id)}" data-action="open-detail">
            <div class="task-list-card-grid">
                <div class="task-list-card-main-container">
                    <div class="task-list-card-header">
                        ${info ? `<span class="toggle-icon" data-action="toggle-info">▶</span>` : '<span class="toggle-icon disabled"></span>'}
                        <div class="task-list-card-text-titre ${done ? 'line-through' : ''}">
                            ${formatNumId(task) ? `<span class="task-numid-badge">${escapeHtml(formatNumId(task))}</span>` : ''}
                            ${escapeHtml(titleField ? task.data[titleField.key] : '')}
                        </div>
                    </div>
                    ${info ? `<div class="task-list-card-info">${escapeHtml(info)}</div>` : ''}
                </div>
                ${columns}
            </div>
            <div class="task-list-card-btn">
                ${initial && final ? `<button class="btn gris task-list-card-btn-template green" data-action="toggle-status" data-task-id="${escapeHtml(task.id)}" title="${escapeHtml(TT.t('tasks.toggleStatus'))}">✓</button>` : ''}
                <button class="btn gris task-list-card-btn-template red" data-action="delete-task" data-task-id="${escapeHtml(task.id)}" title="${escapeHtml(TT.t('common.delete'))}">✕</button>
            </div>
        </article>`;
}

// ---------- barre de filtres : un filtre par champ `filterable`, le widget dépend du TYPE du champ ----------
let _filterTimer = null;
function reloadTasksSoon() {                                   // saisie libre : on attend la fin de la frappe
    clearTimeout(_filterTimer);
    _filterTimer = setTimeout(loadTasks, 300);
}

function setFilter(key, value) {
    if (value === null) delete state.filters[key]; else state.filters[key] = value;
    reloadTasksSoon();
}

/** Plage « de … à … » pour les dates et les nombres. */
function rangeFilterControl(field) {
    const kind = field.type === 'datetime' ? 'datetime-local' : (field.type === 'date' ? 'date' : 'number');
    const current = (state.filters[field.key] || {}).range || [null, null];
    const wrapper = el('div', { class: 'filter-input', id: `filter-${field.key}` }, [el('span', { text: field.label })]);
    const inputs = [0, 1].map(i => {
        const input = el('input', { type: kind, value: current[i] ?? '' });
        if (kind === 'number') input.step = field.type === 'integer' ? '1' : 'any';
        input.dataset.bound = i === 0 ? 'from' : 'to';
        return input;
    });
    wrapper.append(inputs[0], el('span', { text: '–' }), inputs[1]);
    const update = () => {
        const values = inputs.map(i => (i.value === '' ? null : (kind === 'number' ? Number(i.value) : i.value)));
        setFilter(field.key, values.every(v => v === null) ? null : { range: values });
    };
    inputs.forEach(i => i.addEventListener('input', update));
    return wrapper;
}

/** Oui / non pour les cases à cocher. */
function checkboxFilterControl(field) {
    const current = state.filters[field.key];
    const select = el('select', {}, [
        el('option', { value: '', text: TT.t('filter.any') }), el('option', { value: 'true', text: TT.t('filter.yes') }), el('option', { value: 'false', text: TT.t('filter.no') })]);
    select.value = current && typeof current.eq === 'boolean' ? String(current.eq) : '';
    select.addEventListener('change', () => setFilter(field.key, select.value === '' ? null : { eq: select.value === 'true' }));
    return el('div', { class: 'filter-input', id: `filter-${field.key}` }, [el('span', { text: field.label }), select]);
}

/** Texte « contient » pour les champs texte courts marqués filtrables. */
function textFilterControl(field) {
    const input = el('input', { type: 'text', placeholder: field.label, value: (state.filters[field.key] || {}).contains || '' });
    input.addEventListener('input', () => setFilter(field.key, input.value.trim() ? { contains: input.value.trim() } : null));
    return el('div', { class: 'filter-input', id: `filter-${field.key}` }, [input]);
}

function listFilterControl(field) {
    const select = document.createElement('multi-select');
    select.id = `filter-${field.key}`;
    select.dataset.fieldKey = field.key;
    select.setAttribute('label', field.label);
    select.setOptions(filterItems(field), state.filters[field.key] || []);
    select.addEventListener('change', () => { state.filters[field.key] = select.value; loadTasks(); });
    return select;
}

function renderFilterBar() {
    const bar = document.getElementById('filterSelects');
    if (!bar) return;
    bar.replaceChildren();
    for (const field of filterFields('task')) {
        let control;
        switch (field.filter_widget) {
            case 'multiselect': control = listFilterControl(field); break;
            case 'range': case 'daterange': control = rangeFilterControl(field); break;
            case 'checkbox': control = checkboxFilterControl(field); break;
            default: control = textFilterControl(field);
        }
        bar.append(control);
        if (control.tagName === 'MULTI-SELECT') control.setOptions(filterItems(field), state.filters[field.key] || []);   // après insertion dans le DOM
    }
    const reset = document.createElement('button');
    reset.type = 'button';
    reset.className = 'btn gris icon';
    reset.id = 'resetFiltersBtn';
    reset.title = TT.t('filters.reset');
    reset.textContent = '✕';
    reset.addEventListener('click', () => {
        state.filters = defaultFilters();
        state.searchText = '';
        const search = document.getElementById('searchInput');
        if (search) search.value = '';
        renderFilterBar();
        loadTasks();
    });
    bar.append(reset);
}

// ---------- actions ----------
function openCreateTask() {
    openRecordModal({
        entity: 'task', title: TT.t('tasks.newTitle'), visibilityKey: 'create',
        onSaved: async () => { showToast(TT.t('toast.taskCreated'), 'success'); await loadTasks(); },
    });
}

/** Bascule rapide entre l'état initial et l'état final de la liste des statuts. */
async function toggleStatus(id) {
    await withLock(async () => {
        const task = findTask(id);
        const { field, initial, final } = statusInfo();
        if (!task || !field || !initial || !final) return;
        const target = isTaskDone(task) ? initial : final;
        try {
            await api.updateRecord(id, { [field.key]: target.id });
        } catch (e) {
            showToast(TT.failure('toast.failed.updateStatus', e), 'error');
            return;
        }
        await loadTasks();
    });
}

/** Suppression = corbeille (restaurable) : aucune confirmation nécessaire. */
async function deleteTaskById(id) {
    await withLock(async () => {
        try {
            await api.deleteRecord(id);
        } catch (e) {
            showToast(TT.failure('toast.failed.deleteTask', e), 'error');
            return;
        }
        showToast(TT.t('toast.movedToTrash'), 'success');
        await loadTasks();
        if (state.activeView === 'scheduler') await loadSchedulerData();
    });
}

// ---------- panneau de détail ----------
let _detailControls = [];

function openDetail(id) {
    const task = findTask(id);
    if (!task) return;
    state.detailTaskId = id;
    _detailControls = buildForm(document.getElementById('detailBody'), 'task', 'detail', task, { mode: 'edit' });
    document.getElementById('detailNumIdBadge').textContent = formatNumId(task);
    document.getElementById('detailPanel').classList.add('active');
}

function closeDetail() {
    document.getElementById('detailPanel').classList.remove('active');
    state.detailTaskId = null;
}

async function saveChanges() {
    await withLock(async () => {
        const task = findTask(state.detailTaskId);
        if (!task) return;
        const changes = collectChanges(_detailControls, task);
        try {
            if (Object.keys(changes).length) await api.updateRecord(task.id, changes);
        } catch (e) {
            showToast(TT.failure('toast.failed.saveChanges', e), 'error');
            return;
        }
        closeDetail();
        await loadTasks();
    });
}
