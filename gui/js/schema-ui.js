// ==========================================
// SCHÉMA CÔTÉ INTERFACE — helpers de lecture (aucun nom de champ codé en dur)
// ==========================================
function schemaEntity(entity) {
    return state.schema && state.schema.entities[entity];
}

/** Champs actifs d'une entité, dans l'ordre configuré. */
function activeFields(entity) {
    const e = schemaEntity(entity);
    return e ? e.fields.filter(f => !f.archived) : [];
}

function fieldOf(entity, key) {
    return activeFields(entity).find(f => f.key === key) || null;
}

/** Le champ qui porte un rôle (ex. 'title', 'status', 'resource') — les modules et l'interface ne connaissent que des rôles. */
function fieldByRole(entity, role) {
    return activeFields(entity).find(f => f.role === role) || null;
}

function optionsetOf(field) {
    return field && field.optionset ? state.schema.optionsets[field.optionset] : null;
}

function optionOf(optionsetId, optionId) {
    const set = state.schema.optionsets[optionsetId];
    return set ? set.options.find(o => o.id === optionId) || null : null;
}

function personName(personId) {
    const p = state.schema.people.find(x => x.id === personId);
    return p ? p.name : '';
}

/** Valeur d'un champ -> texte affichable ('' si vide). */
function formatValue(field, value) {
    if (value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)) return '';
    switch (field.type) {
        case 'select': { const o = optionOf(field.optionset, value); return o ? o.label : String(value); }
        case 'multiselect': return value.map(v => { const o = optionOf(field.optionset, v); return o ? o.label : v; }).join(', ');
        case 'person': return (Array.isArray(value) ? value : [value]).map(personName).filter(Boolean).join(', ');
        case 'date': return TT.formatDate(value, String(value));
        case 'datetime': return String(value).replace('T', ' ').slice(0, 16);
        case 'checkbox': return value ? '✓' : '✗';
        default: return String(value);
    }
}

function titleOf(record) {
    const f = fieldByRole(record.entity, 'title');
    return f ? (record.data[f.key] || '') : '';
}

/** Identifiant affiché (figé à la création, voir identifiants dans la configuration). */
function formatNumId(record) {
    return record && record.display_id ? record.display_id : '';
}

/** Personnes (identifiants) responsables d'une tâche, via le rôle « resource ». */
function taskPersons(task) {
    const f = task && fieldByRole('task', 'resource');
    const v = f ? task.data[f.key] : null;
    return v ? (Array.isArray(v) ? v : [v]) : [];
}

/** Options d'un statut : état initial / final portés par la liste (jamais de nom codé en dur). */
function statusInfo() {
    const field = fieldByRole('task', 'status');
    const set = optionsetOf(field);
    const opts = set ? set.options : [];
    const pick = (semantic) => opts.find(o => o.semantic === semantic && o.active) || null;
    return { field, initial: pick('initial'), final: pick('final') };
}

function isTaskDone(task) {
    const { field, final } = statusInfo();
    return !!(field && final && task.data[field.key] === final.id);
}

/** Valeur initiale d'un filtre : « actifs » (tout sauf l'état final) quand la liste de statuts en possède un. */
function defaultFilters() {
    const { field, final } = statusInfo();
    return field && final ? { [field.key]: [ACTIVE_ONLY] } : {};
}

/** Champs proposés comme filtres : TOUT champ marqué `filterable` (le widget dépend du type : listes, plages, oui/non, texte). */
function filterFields(entity) {
    return activeFields(entity).filter(f => f.filterable);
}

/** Filtres de l'interface -> filtres du moteur (« actifs » = toutes les options non finales ou vide). */
function engineFilters(entity, uiFilters) {
    const result = {};
    for (const [key, values] of Object.entries(uiFilters || {})) {
        const field = fieldOf(entity, key);
        if (!field || values === null || values === undefined) continue;
        if (!Array.isArray(values)) {                          // filtres de plage / oui-non / texte : déjà au format du moteur
            if (Array.isArray(values.range) && values.range.some(v => v !== null && v !== '')) result[key] = { range: values.range.map(v => (v === '' ? null : v)) };
            else if (typeof values.eq === 'boolean') result[key] = { eq: values.eq };
            else if (typeof values.contains === 'string' && values.contains.trim()) result[key] = { contains: values.contains.trim() };
            continue;
        }
        if (!values.length) continue;
        if (values.includes(ACTIVE_ONLY)) {
            const set = optionsetOf(field);
            const ids = set.options.filter(o => o.semantic !== 'final').map(o => o.id);
            result[key] = { in: [...ids, null] };
        } else if (values.includes('__none__')) {
            result[key] = { in: [null, ...values.filter(v => v !== '__none__')] };
        } else {
            result[key] = { in: values };
        }
    }
    return result;
}

/** Requête de liste des tâches : filtres + recherche + tri par défaut (premier champ date, sinon création). */
function taskQuery() {
    const dateField = activeFields('task').find(f => f.type === 'date' && f.sortable);
    return {
        filters: engineFilters('task', state.filters),
        search: state.searchText.trim() || null,
        sort: dateField ? [[dateField.key, 'asc']] : [['created_at', 'asc']],
    };
}

/** Éléments du MultiSelect de filtre d'un champ (listes : options actives + « Actifs » ; personnes : + « non assigné »). */
function filterItems(field) {
    if (field.type === 'person') {
        return [{ value: '__none__', label: TT.t('field.unassigned'), exclusive: true },
                ...state.schema.people.filter(p => p.active).map(p => ({ value: p.id, label: p.name }))];
    }
    const set = optionsetOf(field);
    const items = set.options.filter(o => o.active).map(o => ({ value: o.id, label: o.label }));
    if (set.options.some(o => o.semantic === 'final')) {
        items.unshift({ value: ACTIVE_ONLY, label: TT.t('filter.activeOnly'), exclusive: true });
    }
    return items;
}

// ---------- modules : visibilité et titres (réglages partagés de la configuration) ----------
const VIEW_MODULE = { scheduler: 'planning', workload: 'workload', conges: 'absences' };

/** Un module est utilisable s'il est activé ET si le schéma lui fournit ses rôles. */
function moduleUsable(name) {
    const m = state.schema && state.schema.modules[name];
    return !!(m && m.available && m.enabled);
}

/** Applique les réglages des modules : boutons de navigation masqués, titres personnalisés. */
function applyModules() {
    TT.applyTranslations();                                   // repart des textes par défaut (un titre supprimé redevient celui d'origine)
    document.querySelectorAll('.panel-left .btn[data-view]').forEach(btn => {
        const name = VIEW_MODULE[btn.dataset.view];
        if (name) btn.style.display = moduleUsable(name) ? '' : 'none';
    });
    document.querySelectorAll('[data-module-title]').forEach(node => {
        const m = state.schema.modules[node.dataset.moduleTitle];
        if (!m || !m.title) return;
        if (node.hasAttribute('data-i18n-title')) node.title = m.title; else node.textContent = m.title;
    });
    const current = VIEW_MODULE[state.activeView];
    if (current && !moduleUsable(current)) switchView('tasks');
}

/** Recharge le schéma (champs, listes, personnes). À appeler après toute modification de configuration. */
async function refreshSchema() {
    state.schema = await api.getUiSchema();
    applyModules();
    return state.schema;
}
