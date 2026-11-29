// ==========================================
// CONFIGURATION (administrateur) — champs, listes, identifiants, personnes, historique
// Chaque action = une liste d'OPÉRATIONS envoyée au backend : aperçu d'impact, puis application.
// ==========================================
const ADMIN_TABS = ['fields', 'lists', 'modules', 'ids', 'people', 'templates', 'history', 'admins'];
const adminState = { tab: 'fields', entity: 'task', optionset: null, editing: null, pending: null, history: [], languages: [], template: null, templatePlan: null, builtins: [] };
const T = (key, params) => TT.t(key, params);
const esc = escapeHtml;

async function openAdmin() {
    if (!state.adminMode) { showToast(T('err.adminRequired'), 'warning'); return; }
    adminState.languages = (await api.getLanguages()).available;
    adminState.editing = null;
    adminState.pending = null;
    await renderAdmin();
    document.getElementById('adminModal').showModal();
}

async function renderAdmin() {
    const body = document.getElementById('adminBody');
    document.getElementById('adminTabs').innerHTML = ADMIN_TABS.map(t =>
        `<button class="btn ${t === adminState.tab ? '' : 'gris'}" data-admin="tab" data-tab="${t}">${esc(T('admin.tab.' + t))}</button>`).join('');
    const renderers = { fields: adminFieldsHtml, lists: adminListsHtml, modules: adminModulesHtml, ids: adminIdsHtml, people: adminPeopleHtml, templates: adminTemplatesHtml, history: adminHistoryHtml, admins: adminAdminsHtml };
    body.innerHTML = await renderers[adminState.tab]();
    if (adminState.tab === 'fields' && adminState.editing) refreshFieldEditorControls();
    renderImpact();
}

// ---------- aperçu d'impact puis application ----------
function impactLine(i) {
    const n = i.affected || 0;
    const key = 'impact.' + i.op;
    const text = TT.t(key, { count: n, fields: (i.fields || []).join(', ') });
    return text === key ? `${i.op}${n ? ` (${n})` : ''}` : text;
}

function renderImpact() {
    const box = document.getElementById('adminImpact');
    const p = adminState.pending;
    if (!p) { box.style.display = 'none'; box.innerHTML = ''; return; }
    box.style.display = 'block';
    box.innerHTML = `<strong>${esc(T('admin.impact.title'))}</strong><ul>${p.impact.map(i => `<li>${esc(impactLine(i))}</li>`).join('')}</ul>
        <button class="btn" data-admin="apply">${esc(T('admin.apply'))}</button>
        <button class="btn gris" data-admin="cancel-pending">${esc(T('common.cancel'))}</button>`;
}

/** Aperçu d'abord ; s'il touche des données, l'administrateur voit « N enregistrements concernés » avant d'appliquer. */
async function adminSubmit(ops) {
    await withLock(async () => {
        try {
            const preview = await api.schemaPreview(state.schema.revision, ops);
            if (preview.impact.some(i => (i.affected || 0) > 0 || i.op === 'default_cleared' || i.op === 'purge_field')) {
                adminState.pending = { ops, impact: preview.impact };
                renderImpact();
                return;
            }
            await api.schemaApply(state.schema.revision, ops);
        } catch (e) {
            showToast(TT.failure('toast.failed.saveConfig', e), 'error');
            return;
        }
        await afterSchemaChange();
    });
}

async function adminApplyPending() {
    const p = adminState.pending;
    if (!p) return;
    await withLock(async () => {
        try { await api.schemaApply(state.schema.revision, p.ops); }
        catch (e) { showToast(TT.failure('toast.failed.saveConfig', e), 'error'); return; }
        adminState.pending = null;
        await afterSchemaChange();
    });
}

async function afterSchemaChange() {
    adminState.editing = null;
    adminState.pending = null;
    await refreshSchema();
    state.adminMode = await api.isAdmin();
    state.filters = { ...defaultFilters(), ...Object.fromEntries(Object.entries(state.filters).filter(([k]) => fieldOf('task', k))) };
    renderFilterBar();
    await loadTasks();
    await renderAdmin();
    showToast(T('admin.saved'), 'success');
}

// ---------- helpers de formulaire ----------
function labelInputs(prefix, raw) {
    const dict = typeof raw === 'string' ? { [adminState.languages[0]?.code || 'en']: raw } : (raw || {});
    return adminState.languages.map(l => `<label class="admin-lang"><span>${esc(l.name)}</span>
        <input type="text" id="${prefix}-${l.code}" value="${esc(dict[l.code] || '')}"></label>`).join('');
}

function readLabel(prefix) {
    const out = {};
    adminState.languages.forEach(l => {
        const v = document.getElementById(`${prefix}-${l.code}`).value.trim();
        if (v) out[l.code] = v;
    });
    return out;
}

const val = (id) => document.getElementById(id);
const checked = (id) => val(id).checked;
const optionsHtml = (items, selected) => items.map(([v, l]) => `<option value="${esc(v)}" ${v === selected ? 'selected' : ''}>${esc(l)}</option>`).join('');

// ---------- onglet CHAMPS ----------
async function adminFieldsHtml() {
    const entities = Object.entries(state.schema.entities);
    const e = state.schema.entities[adminState.entity];
    const fields = e.fields.slice().sort((a, b) => a.order - b.order);
    const active = fields.filter(f => !f.archived);
    const flag = (f, k) => f.visibility[k] ? '●' : '○';
    const rows = fields.map(f => {
        const idx = active.indexOf(f);
        return `<tr class="${f.archived ? 'archived' : ''}">
            <td>${esc(f.label)}${f.required ? ' *' : ''}<br><small>${esc(f.key)}</small></td>
            <td>${esc(f.type)}${f.optionset ? ` <small>(${esc(f.optionset)})</small>` : ''}</td>
            <td>${flag(f, 'list')} ${flag(f, 'create')} ${flag(f, 'detail')}</td>
            <td>${esc(f.role || '')}</td>
            <td class="admin-actions">
                ${f.archived ? `<button class="btn" data-admin="restore-field" data-key="${esc(f.key)}">${esc(T('admin.restore'))}</button>
                                <button class="btn red" data-admin="purge-field" data-key="${esc(f.key)}">${esc(T('admin.purge'))}</button>`
                : `<button class="btn gris" data-admin="field-up" data-key="${esc(f.key)}" ${idx <= 0 ? 'disabled' : ''}><arrowUp-icon></arrowUp-icon></button>
                   <button class="btn gris" data-admin="field-down" data-key="${esc(f.key)}" ${idx === active.length - 1 ? 'disabled' : ''}><arrowDown-icon></arrowDown-icon></button>
                   <button class="btn" data-admin="edit-field" data-key="${esc(f.key)}">${esc(T('admin.edit'))}</button>
                   <button class="btn gris" data-admin="archive-field" data-key="${esc(f.key)}">${esc(T('admin.archive'))}</button>`}
            </td></tr>`;
    }).join('');
    return `<div class="admin-subtabs">${entities.map(([k, en]) =>
            `<button class="btn ${k === adminState.entity ? '' : 'gris'}" data-admin="entity" data-entity="${k}">${esc(en.label)}</button>`).join('')}</div>
        <table class="admin-table"><thead><tr><th>${esc(T('admin.field'))}</th><th>${esc(T('admin.type'))}</th>
            <th title="${esc(T('admin.visibility.hint'))}">${esc(T('admin.visibility'))}</th><th>${esc(T('admin.role'))}</th><th></th></tr></thead>
            <tbody>${rows}</tbody></table>
        <button class="btn" data-admin="new-field">+ ${esc(T('admin.addField'))}</button>
        ${adminState.editing ? fieldEditorHtml() : ''}`;
}

function fieldEditorHtml() {
    const { entity, key } = adminState.editing;
    const isNew = key === null;
    const f = isNew ? { key: '', label: {}, type: 'short_text', required: false, default: null, optionset: null, params: {},
        visibility: { list: true, create: true, detail: true }, editable: true, filterable: true, searchable: false, sortable: true, role: null }
        : state.schema.entities[entity].fields.find(x => x.key === key);
    adminState.editorDefault = f.default;                          // valeur initiale du contrôle « défaut » (voir refreshFieldEditorControls)
    const types = state.schema.types.map(t => [t.name, t.name]);
    const sets = Object.values(state.schema.optionsets).map(s => [s.id, s.label]);
    const roles = state.schema.roles.map(r => [r, r]);
    return `<div class="admin-editor"><h3>${esc(isNew ? T('admin.addField') : f.label)}</h3>
        ${isNew ? `<label class="admin-lang"><span>${esc(T('admin.key'))}</span><input type="text" id="af-key" placeholder="my_field"></label>` : ''}
        ${labelInputs('af-label', f.label_raw ?? f.label)}
        <label class="admin-lang"><span>${esc(T('admin.type'))}</span>
            <select id="af-type">${optionsHtml(types, f.type)}</select></label>
        <label class="admin-lang" id="af-set-wrap"><span>${esc(T('admin.list'))}</span>
            <select id="af-set"><option value=""></option>${optionsHtml(sets, f.optionset)}</select></label>
        <label class="admin-lang" id="af-default-wrap"><span>${esc(T('admin.default'))}</span><span id="af-default-slot" style="flex:1"></span></label>
        <label class="admin-lang"><span>${esc(T('admin.role'))}</span><select id="af-role"><option value=""></option>${optionsHtml(roles, f.role)}</select></label>
        <div class="admin-checks">
            <label><input type="checkbox" id="af-required" ${f.required ? 'checked' : ''}> ${esc(T('admin.required'))}</label>
            <label><input type="checkbox" id="af-editable" ${f.editable ? 'checked' : ''}> ${esc(T('admin.editable'))}</label>
            <label><input type="checkbox" id="af-v-list" ${f.visibility.list ? 'checked' : ''}> ${esc(T('admin.visible.list'))}</label>
            <label><input type="checkbox" id="af-v-create" ${f.visibility.create ? 'checked' : ''}> ${esc(T('admin.visible.create'))}</label>
            <label><input type="checkbox" id="af-v-detail" ${f.visibility.detail ? 'checked' : ''}> ${esc(T('admin.visible.detail'))}</label>
            <label><input type="checkbox" id="af-filterable" ${f.filterable ? 'checked' : ''}> ${esc(T('admin.filterable'))}</label>
            <label><input type="checkbox" id="af-searchable" ${f.searchable ? 'checked' : ''}> ${esc(T('admin.searchable'))}</label>
            <label><input type="checkbox" id="af-sortable" ${f.sortable ? 'checked' : ''}> ${esc(T('admin.sortable'))}</label>
        </div>
        <div class="admin-checks">
            <label id="af-p-max_length-wrap">${esc(T('admin.param.max_length'))} <input type="number" id="af-p-max_length" value="${f.params.max_length ?? ''}"></label>
            <label id="af-p-min-wrap">${esc(T('admin.param.min'))} <input type="number" id="af-p-min" value="${f.params.min ?? ''}"></label>
            <label id="af-p-max-wrap">${esc(T('admin.param.max'))} <input type="number" id="af-p-max" value="${f.params.max ?? ''}"></label>
            <label id="af-p-multiple-wrap"><input type="checkbox" id="af-p-multiple" ${f.params.multiple ? 'checked' : ''}> ${esc(T('admin.param.multiple'))}</label>
        </div>
        <button class="btn" data-admin="save-field">${esc(T('common.save'))}</button>
        <button class="btn gris" data-admin="cancel-edit">${esc(T('common.cancel'))}</button></div>`;
}

const show = (id, visible) => { const e = val(id); if (e) e.style.display = visible ? '' : 'none'; };

/** Valeur actuellement saisie dans le contrôle « défaut » (brute), ou la valeur initiale s'il n'existe pas encore. */
function currentDefaultRaw() {
    const control = val('af-default');
    if (!control) return adminState.editorDefault;
    if (control.dataset.kind === 'checkbox') return control.value === '' ? null : control.value === 'true';
    return control.value === '' ? null : control.value;
}

/**
 * Adapte l'éditeur de champ au TYPE choisi : la liste n'apparaît que pour les types à liste, les paramètres que pour
 * les types qui les acceptent, et le contrôle de la valeur par défaut est celui du type (ou absent : un champ
 * « personne » n'a pas de valeur par défaut).
 */
function refreshFieldEditorControls() {
    if (!adminState.editing) return;
    const typeName = val('af-type').value;
    const info = state.schema.types.find(t => t.name === typeName) || { params: [], needs_optionset: false };
    const previous = currentDefaultRaw();
    show('af-set-wrap', info.needs_optionset);
    for (const p of ['max_length', 'min', 'max', 'multiple']) show(`af-p-${p}-wrap`, info.params.includes(p));

    const setId = val('af-set').value;
    const slot = val('af-default-slot');
    let control = '';
    if (typeName === 'person') {
        control = '';                                                   // pas de valeur par défaut pour une personne
    } else if (info.needs_optionset) {
        const set = state.schema.optionsets[setId];
        control = set ? `<select id="af-default"><option value=""></option>${optionsHtml(set.options.filter(o => o.active).map(o => [o.id, o.label]), Array.isArray(previous) ? previous[0] : previous)}</select>` : '';
    } else if (typeName === 'checkbox') {
        control = `<select id="af-default" data-kind="checkbox"><option value=""></option>
            <option value="true" ${previous === true ? 'selected' : ''}>✓</option><option value="false" ${previous === false ? 'selected' : ''}>✗</option></select>`;
    } else if (typeName === 'integer' || typeName === 'decimal') {
        control = `<input type="number" id="af-default" step="${typeName === 'integer' ? 1 : 'any'}" value="${esc(previous ?? '')}">`;
    } else if (typeName === 'date' || typeName === 'datetime') {
        control = `<input type="text" id="af-default" placeholder="${typeName === 'date' ? '@today' : '@now'}" value="${esc(previous ?? '')}">`;
    } else {
        control = `<input type="text" id="af-default" value="${esc(previous ?? '')}">`;
    }
    slot.innerHTML = control;
    show('af-default-wrap', control !== '');                           // jamais d'intitulé sans champ
    adminState.editorDefault = control === '' ? null : previous;
}

function readFieldEditor() {
    const typeName = val('af-type').value;
    const info = state.schema.types.find(t => t.name === typeName) || { params: [], needs_optionset: false };
    const params = {};
    for (const p of ['max_length', 'min', 'max']) {
        const v = val('af-p-' + p).value;
        if (v !== '' && info.params.includes(p)) params[p] = Number(v);
    }
    if (info.params.includes('multiple')) params.multiple = checked('af-p-multiple');
    let def = val('af-default') ? currentDefaultRaw() : null;
    if (def !== null && ['integer', 'decimal'].includes(typeName)) def = Number(def);
    return {
        label: readLabel('af-label'), type: typeName, optionset: info.needs_optionset ? (val('af-set').value || null) : null, params, default: def,
        role: val('af-role').value || null, required: checked('af-required'), editable: checked('af-editable'),
        visibility: { list: checked('af-v-list'), create: checked('af-v-create'), detail: checked('af-v-detail') },
        filterable: checked('af-filterable'), searchable: checked('af-searchable'), sortable: checked('af-sortable'),
    };
}

async function saveFieldEditor() {
    const { entity, key } = adminState.editing;
    const d = readFieldEditor();
    if (key === null) {
        const newKey = val('af-key').value.trim();
        const { type, optionset, ...rest } = d;
        const definition = { key: newKey, type, ...rest };
        if (optionset) definition.optionset = optionset;
        return adminSubmit([{ op: 'add_field', entity, definition }]);
    }
    const current = state.schema.entities[entity].fields.find(f => f.key === key);
    const ops = [];
    if (d.optionset && d.optionset !== current.optionset && d.type === current.type) ops.push({ op: 'change_optionset', entity, key, optionset_id: d.optionset });
    if (d.type !== current.type) ops.push({ op: 'change_type', entity, key, new_type: d.type, params: d.params });
    const { type, optionset, ...changes } = d;
    if (d.type !== current.type) delete changes.params;           // déjà transmis par change_type
    ops.push({ op: 'update_field', entity, field_key: key, changes });
    return adminSubmit(ops);
}

// ---------- onglet LISTES ----------
async function adminListsHtml() {
    const sets = Object.values(state.schema.optionsets);
    if (!adminState.optionset || !state.schema.optionsets[adminState.optionset]) adminState.optionset = sets[0]?.id;
    const set = state.schema.optionsets[adminState.optionset];
    const semantic = (o) => `<select id="ol-sem-${esc(o.id)}"><option value="">—</option>
        <option value="initial" ${o.semantic === 'initial' ? 'selected' : ''}>${esc(T('admin.semantic.initial'))}</option>
        <option value="final" ${o.semantic === 'final' ? 'selected' : ''}>${esc(T('admin.semantic.final'))}</option></select>`;
    const rows = set ? set.options.map((o, i) => `<tr class="${o.active ? '' : 'archived'}">
        <td>${labelInputs('ol-label-' + o.id, o.label_raw)}</td>
        <td><input type="checkbox" id="ol-active-${esc(o.id)}" ${o.active ? 'checked' : ''} title="${esc(T('admin.active'))}"></td>
        <td>${semantic(o)}</td>
        <td><input type="color" id="ol-color-${esc(o.id)}" value="${esc(o.attrs.color || '#999999')}" title="${esc(T('admin.attr.color'))}">
            <input type="number" id="ol-load-${esc(o.id)}" value="${esc(o.attrs.load ?? '')}" placeholder="%" title="${esc(T('admin.attr.load'))}" style="width:4.5em">
            <input type="text" id="ol-code-${esc(o.id)}" value="${esc(o.attrs.code || '')}" placeholder="code" title="${esc(T('admin.attr.code'))}" style="width:5em"></td>
        <td class="admin-actions">
            <button class="btn gris" data-admin="opt-up" data-id="${esc(o.id)}" ${i === 0 ? 'disabled' : ''}><arrowUp-icon></arrowUp-icon></button>
            <button class="btn gris" data-admin="opt-down" data-id="${esc(o.id)}" ${i === set.options.length - 1 ? 'disabled' : ''}><arrowDown-icon></arrowDown-icon></button>
            <button class="btn" data-admin="opt-save" data-id="${esc(o.id)}">${esc(T('common.save'))}</button>
            <select id="ol-merge-${esc(o.id)}"><option value="">${esc(T('admin.mergeInto'))}</option>${optionsHtml(set.options.filter(x => x.id !== o.id && x.active).map(x => [x.id, x.label]), '')}</select>
            <button class="btn gris" data-admin="opt-merge" data-id="${esc(o.id)}">${esc(T('admin.merge'))}</button>
            <button class="btn red" data-admin="opt-remove" data-id="${esc(o.id)}" title="${esc(T('admin.removeHint'))}">✕</button>
        </td></tr>`).join('') : '';
    return `<div class="admin-subtabs">${sets.map(s => `<button class="btn ${s.id === adminState.optionset ? '' : 'gris'}" data-admin="optionset" data-id="${esc(s.id)}">${esc(s.label)}</button>`).join('')}
            <input type="text" id="new-list-key" placeholder="${esc(T('admin.newListKey'))}" style="width:9rem">
            <button class="btn" data-admin="new-optionset">+ ${esc(T('admin.addList'))}</button></div>
        ${set ? `<h3>${esc(set.label)} <small>(${esc(set.id)})</small></h3>
            <div class="admin-editor"><strong>${esc(T('admin.renameList'))}</strong> ${labelInputs('ol-setlabel', set.label_raw)}
                <button class="btn" data-admin="set-rename">${esc(T('common.save'))}</button>
                <button class="btn red" data-admin="set-remove">${esc(T('admin.removeList'))}</button></div>
            <table class="admin-table"><thead><tr><th>${esc(T('admin.label'))}</th><th>${esc(T('admin.active'))}</th><th>${esc(T('admin.semantic'))}</th>
                <th>${esc(T('admin.attrs'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table>
            <div class="admin-editor"><strong>+ ${esc(T('admin.addOption'))}</strong> ${labelInputs('ol-new', {})}
                <button class="btn" data-admin="opt-add">${esc(T('admin.add'))}</button></div>` : ''}`;
}

function readOptionAttrs(id) {
    const attrs = {};
    const color = val('ol-color-' + id).value, load = val('ol-load-' + id).value, code = val('ol-code-' + id).value.trim();
    const set = state.schema.optionsets[adminState.optionset];
    const old = set.options.find(o => o.id === id).attrs;
    if (color && (color !== '#999999' || old.color)) attrs.color = color;
    if (load !== '') attrs.load = Number(load);
    if (code) attrs.code = code;
    return attrs;
}

// ---------- onglet MODULES ----------
const MODULE_ROLES = { planning: 'start, end (activity) · title (task)', absences: 'resource, start, end (absence)', workload: 'start (activity)' };
const MODULE_NAMES = ['planning', 'absences', 'workload'];

async function adminModulesHtml() {
    const dayName = (iso) => new Intl.DateTimeFormat(TT.language, { weekday: 'long' }).format(new Date(2024, 0, iso));   // 1er janvier 2024 = lundi
    const cards = MODULE_NAMES.map(name => {
        const m = state.schema.modules[name];
        const p = m.params;
        const extra = name !== 'workload' ? '' : `
            <div class="admin-lang"><span>${esc(T('admin.workload.days'))}</span><div class="admin-checks">${[1, 2, 3, 4, 5, 6, 7].map(d =>
                `<label><input type="checkbox" id="mod-workload-day-${d}" ${p.working_days.includes(d) ? 'checked' : ''}> ${esc(dayName(d))}</label>`).join('')}</div></div>
            <label class="admin-lang"><span>${esc(T('admin.workload.percent'))}</span><input type="number" id="mod-workload-pct" min="1" max="100" step="any" value="${esc(p.absence_percent_per_day ?? '')}"></label>
            <label class="admin-lang"><span>${esc(T('admin.workload.high'))}</span><input type="number" id="mod-workload-high" min="1" value="${esc(p.threshold_high)}"></label>
            <label class="admin-lang"><span>${esc(T('admin.workload.full'))}</span><input type="number" id="mod-workload-full" min="1" value="${esc(p.threshold_full)}"></label>`;
        return `<div class="admin-editor"><h3>${esc(T('admin.module.' + name))}</h3>
            ${m.available ? '' : `<div class="admin-impact">${esc(T('admin.modules.unavailable', { roles: MODULE_ROLES[name] }))}</div>`}
            <label><input type="checkbox" id="mod-${name}-enabled" ${m.enabled ? 'checked' : ''}> ${esc(T('admin.modules.enabled'))}</label>
            <div><small>${esc(T('admin.modules.title'))}</small>${labelInputs(`mod-${name}-title`, m.title_raw || {})}</div>${extra}</div>`;
    }).join('');
    return `<p class="admin-help">${esc(T('admin.modules.help'))}</p>${cards}
        <button class="btn" data-admin="modules-save">${esc(T('common.save'))}</button>`;
}

function readModules() {
    const title = (name) => { const t = readLabel(`mod-${name}-title`); return Object.keys(t).length ? t : null; };
    const modules = {};
    for (const name of MODULE_NAMES) modules[name] = { enabled: checked(`mod-${name}-enabled`), title: title(name) };
    const pct = val('mod-workload-pct').value;
    Object.assign(modules.workload, {
        working_days: [1, 2, 3, 4, 5, 6, 7].filter(d => checked(`mod-workload-day-${d}`)),
        absence_percent_per_day: pct === '' ? null : Number(pct),
        threshold_high: Number(val('mod-workload-high').value), threshold_full: Number(val('mod-workload-full').value),
    });
    return modules;
}

// ---------- onglet IDENTIFIANTS ----------
async function adminIdsHtml() {
    const cards = Object.entries(state.schema.entities).filter(([k]) => ['task'].includes(k) || state.schema.entities[k].has_display_id).map(([k, e]) => {
        const scopes = [['global', T('admin.scope.global')], ['year', T('admin.scope.year')],
            ...e.fields.filter(f => !f.archived && f.required && ['select', 'person', 'short_text'].includes(f.type) && !f.is_list)
                .map(f => ['field:' + f.key, T('admin.scope.field', { field: f.label })])];
        return `<div class="admin-editor"><h3>${esc(e.label)}</h3>
            <label class="admin-lang"><span>${esc(T('admin.template'))}</span><input type="text" id="id-template-${k}" value="${esc(e.id.template || '')}" placeholder="TASK-{seq:5}"></label>
            <label class="admin-lang"><span>${esc(T('admin.scope'))}</span><select id="id-scope-${k}">${optionsHtml(scopes, e.id.scope)}</select></label>
            <label><input type="checkbox" id="id-recalc-${k}" ${e.id.recalculate_on_change ? 'checked' : ''}> ${esc(T('admin.recalculate'))}</label>
            <button class="btn" data-admin="id-save" data-entity="${k}">${esc(T('common.save'))}</button>
            <button class="btn gris" data-admin="id-regenerate" data-entity="${k}">${esc(T('admin.regenerate'))}</button></div>`;
    }).join('');
    return `<p class="admin-help">${esc(T('admin.ids.help'))}</p>${cards}`;
}

// ---------- onglet PERSONNES ----------
async function adminPeopleHtml() {
    const rows = state.schema.people.map(p => `<tr><td><input type="text" id="pp-name-${esc(p.id)}" value="${esc(p.name)}"></td>
        <td><input type="checkbox" id="pp-active-${esc(p.id)}" ${p.active ? 'checked' : ''}></td>
        <td class="admin-actions"><button class="btn" data-admin="person-save" data-id="${esc(p.id)}">${esc(T('common.save'))}</button>
            <button class="btn red" data-admin="person-delete" data-id="${esc(p.id)}">${esc(T('common.delete'))}</button></td></tr>`).join('');
    return `<p class="admin-help">${esc(T('admin.people.help'))}</p>
        <table class="admin-table"><thead><tr><th>${esc(T('admin.name'))}</th><th>${esc(T('admin.active'))}</th><th></th></tr></thead><tbody>${rows}</tbody></table>
        <div class="admin-editor"><input type="text" id="pp-new" placeholder="${esc(T('admin.name'))}"> <button class="btn" data-admin="person-add">+ ${esc(T('admin.addPerson'))}</button></div>`;
}

// ---------- onglet HISTORIQUE ----------
async function adminHistoryHtml() {
    adminState.history = await api.schemaHistory();
    return `<p class="admin-help">${esc(T('admin.history.help'))}</p><table class="admin-table"><thead><tr><th>${esc(T('admin.revision'))}</th><th>${esc(T('admin.date'))}</th><th></th></tr></thead><tbody>
        ${adminState.history.map(h => `<tr><td>${h.revision}${h.current ? ` (${esc(T('admin.current'))})` : ''}</td><td>${esc(String(h.updated_at).replace('T', ' ').slice(0, 19))}</td>
            <td>${h.current ? '' : `<button class="btn" data-admin="history-restore" data-rev="${h.revision}">${esc(T('admin.restoreRevision'))}</button>`}</td></tr>`).join('')}</tbody></table>`;
}

// ---------- onglet MODÈLES (export / import de la structure, sans données) ----------
async function adminTemplatesHtml() {
    adminState.builtins = await api.templateBuiltin();
    const lang = TT.language;
    const label = (v) => (v && typeof v === 'object') ? (v[lang] || v.en || Object.values(v)[0] || '') : (v || '');
    const plan = adminState.templatePlan;
    let planHtml = '';
    if (plan) {
        planHtml = `<div class="admin-impact" id="tpl-plan"><strong>${esc(T('admin.templates.plan', { added: plan.operations.length, skipped: plan.skipped.length }))}</strong>
            <ul>${plan.impact.map(i => `<li>${esc(impactLine(i))}</li>`).join('')}</ul>
            <button class="btn" data-admin="tpl-merge" ${plan.operations.length ? '' : 'disabled'}>${esc(T('admin.templates.merge'))}</button>
            <button class="btn gris" data-admin="tpl-replace" ${plan.can_replace ? '' : 'disabled'} title="${esc(plan.can_replace ? '' : T('admin.templates.replaceDisabled'))}">${esc(T('admin.templates.replace'))}</button>
            <button class="btn gris" data-admin="tpl-cancel">${esc(T('common.cancel'))}</button></div>`;
    }
    return `<p class="admin-help">${esc(T('admin.templates.help'))}</p>
        <h3>${esc(T('admin.templates.export'))}</h3>
        <label class="admin-lang"><span>${esc(T('admin.templates.name'))}</span><input type="text" id="tpl-name"></label>
        <label class="admin-lang"><span>${esc(T('admin.templates.description'))}</span><input type="text" id="tpl-desc"></label>
        <button class="btn" data-admin="tpl-export">${esc(T('admin.templates.exportBtn'))}</button>
        <h3>${esc(T('admin.templates.import'))}</h3>
        <label class="admin-lang"><span>${esc(T('admin.templates.file'))}</span><input type="file" id="tpl-file" accept=".json,application/json"></label>
        <label class="admin-lang"><span>${esc(T('admin.templates.builtin'))}</span>
            <select id="tpl-builtin"><option value=""></option>${optionsHtml(adminState.builtins.map(b => [b.id, label(b.name)]), '')}</select></label>
        ${planHtml}`;
}

async function adminTemplateLoad(loader) {
    await withLock(async () => {
        try {
            adminState.template = await loader();
            adminState.templatePlan = await api.templatePlan(adminState.template);
        } catch (e) {
            adminState.template = adminState.templatePlan = null;
            showToast(TT.failure('toast.failed.template', e), 'error');
        }
    });
    await renderAdmin();
}

async function adminTemplateApply(mode) {
    await withLock(async () => {
        try { await api.templateApply(adminState.template, mode, state.schema.revision); }
        catch (e) { showToast(TT.failure('toast.failed.template', e), 'error'); return; }
        adminState.template = adminState.templatePlan = null;
        await afterSchemaChange();
    });
}

async function adminTemplateExport() {
    const name = val('tpl-name').value.trim();
    try {
        const template = await api.templateExport(name, val('tpl-desc').value.trim());
        const file = (name || 'teamtask-template').replace(/[^\w.-]+/g, '_') + '.json';
        const result = await api.saveTextFile(file, JSON.stringify(template, null, 1));
        if (result.saved) showToast(T('admin.templates.saved'), 'success');
    } catch (e) { showToast(TT.failure('toast.failed.template', e), 'error'); }
}

// ---------- onglet ADMINISTRATEURS ----------
async function adminAdminsHtml() {
    const admins = (state.schema.settings.admins || []).join('\n');
    return `${state.schema.admin_open ? `<div class="admin-impact"><strong>${esc(T('admin.admins.open'))}</strong></div>` : ''}
        <p class="admin-help">${esc(T('admin.admins.help'))}</p>
        <p><strong>${esc(T('admin.admins.user', { user: state.schema.current_user }))}</strong></p>
        <textarea id="admins-list" rows="6" style="width:100%">${esc(admins)}</textarea>
        <button class="btn" data-admin="admins-save">${esc(T('common.save'))}</button>`;
}

// ---------- délégation des clics ----------
async function adminClick(target) {
    const a = target.dataset.admin;
    const d = target.dataset;
    const entity = adminState.entity;
    const e = () => state.schema.entities[entity];
    const activeKeys = () => e().fields.filter(f => !f.archived).sort((x, y) => x.order - y.order).map(f => f.key);
    const move = (keys, key, delta) => { const i = keys.indexOf(key); [keys[i], keys[i + delta]] = [keys[i + delta], keys[i]]; return keys; };
    const optionIds = () => state.schema.optionsets[adminState.optionset].options.map(o => o.id);
    const setId = adminState.optionset;

    switch (a) {
        case 'tab': adminState.tab = d.tab; adminState.editing = null; adminState.pending = null; return renderAdmin();
        case 'entity': adminState.entity = d.entity; adminState.editing = null; return renderAdmin();
        case 'optionset': adminState.optionset = d.id; return renderAdmin();
        case 'cancel-pending': adminState.pending = null; return renderAdmin();
        case 'apply': return adminApplyPending();
        case 'new-field': adminState.editing = { entity, key: null }; return renderAdmin();
        case 'edit-field': adminState.editing = { entity, key: d.key }; return renderAdmin();
        case 'cancel-edit': adminState.editing = null; return renderAdmin();
        case 'save-field': return saveFieldEditor();
        case 'archive-field': return adminSubmit([{ op: 'archive_field', entity, key: d.key }]);
        case 'restore-field': return adminSubmit([{ op: 'restore_field', entity, key: d.key }]);
        case 'purge-field': return adminSubmit([{ op: 'purge_field', entity, key: d.key }]);
        case 'field-up': return adminSubmit([{ op: 'reorder_fields', entity, ordered_keys: move(activeKeys(), d.key, -1) }]);
        case 'field-down': return adminSubmit([{ op: 'reorder_fields', entity, ordered_keys: move(activeKeys(), d.key, 1) }]);
        case 'opt-up': return adminSubmit([{ op: 'reorder_options', set_id: setId, ordered_ids: move(optionIds(), d.id, -1) }]);
        case 'opt-down': return adminSubmit([{ op: 'reorder_options', set_id: setId, ordered_ids: move(optionIds(), d.id, 1) }]);
        case 'opt-save': {
            const o = state.schema.optionsets[setId].options.find(x => x.id === d.id);
            const ops = [{ op: 'rename_option', set_id: setId, option_id: d.id, label: readLabel('ol-label-' + d.id) },
                         { op: 'set_option_semantic', set_id: setId, option_id: d.id, semantic: val('ol-sem-' + d.id).value || null },
                         { op: 'set_option_attrs', set_id: setId, option_id: d.id, attrs: readOptionAttrs(d.id) }];
            if (checked('ol-active-' + d.id) !== o.active) ops.push({ op: 'set_option_active', set_id: setId, option_id: d.id, active: checked('ol-active-' + d.id) });
            return adminSubmit(ops);
        }
        case 'opt-merge': {
            const into = val('ol-merge-' + d.id).value;
            if (!into) return;
            return adminSubmit([{ op: 'merge_options', set_id: setId, from_id: d.id, into_id: into }]);
        }
        case 'opt-remove': return adminSubmit([{ op: 'remove_option', set_id: setId, option_id: d.id }]);
        case 'opt-add': return adminSubmit([{ op: 'add_option', set_id: setId, label: readLabel('ol-new') }]);
        case 'set-rename': return adminSubmit([{ op: 'rename_optionset', set_id: setId, label: readLabel('ol-setlabel') }]);
        case 'set-remove': adminState.optionset = null; return adminSubmit([{ op: 'remove_optionset', set_id: setId }]);
        case 'new-optionset': {
            const id = val('new-list-key').value.trim();
            if (!id) return;
            adminState.optionset = id;                          // la nouvelle liste devient la liste affichée
            return adminSubmit([{ op: 'add_optionset', set_id: id, label: { en: id }, options: [] }]);
        }
        case 'id-save': {
            const k = d.entity;
            return adminSubmit([{ op: 'set_id_config', entity: k, template: val('id-template-' + k).value.trim() || null,
                                  scope: val('id-scope-' + k).value, recalculate_on_change: checked('id-recalc-' + k) }]);
        }
        case 'id-regenerate': {
            if (!await showConfirm({ message: T('admin.regenerate.confirm'), variant: 'danger' })) return;
            try { const n = await api.regenerateDisplayIds(d.entity); await loadTasks(); showToast(T('admin.regenerated', { count: n }), 'success'); }
            catch (err) { showToast(TT.failure('toast.failed.saveConfig', err), 'error'); }
            return;
        }
        case 'person-add': {
            const name = val('pp-new').value.trim();
            if (!name) return;
            return adminPerson(() => api.createRecord('person', { [personKey('title')]: name }));
        }
        case 'person-save':
            return adminPerson(() => api.updateRecord(d.id, { [personKey('title')]: val('pp-name-' + d.id).value.trim(), [personKey('active')]: checked('pp-active-' + d.id) }));
        case 'person-delete': return adminPerson(() => api.deleteRecord(d.id));
        case 'history-restore':
            try { await api.schemaRestore(Number(d.rev), state.schema.revision); } catch (err) { showToast(TT.failure('toast.failed.saveConfig', err), 'error'); return; }
            return afterSchemaChange();
        case 'tpl-export': return adminTemplateExport();
        case 'tpl-merge': return adminTemplateApply('merge');
        case 'tpl-replace': return adminTemplateApply('replace');
        case 'tpl-cancel': adminState.template = adminState.templatePlan = null; return renderAdmin();
        case 'modules-save': return adminSubmit([{ op: 'set_settings', settings: { modules: readModules() } }]);
        case 'admins-save': {
            const admins = val('admins-list').value.split('\n').map(s => s.trim()).filter(Boolean);
            return adminSubmit([{ op: 'set_settings', settings: { admins } }]);
        }
    }
}

const personKey = (role) => fieldByRole('person', role).key;

async function adminPerson(action) {
    await withLock(async () => {
        try { await action(); } catch (e) { showToast(TT.failure('toast.failed.saveConfig', e), 'error'); return; }
        await refreshSchema();
        renderFilterBar();
        await loadTasks();
        await renderAdmin();
    });
}

function registerAdminEvents() {
    document.getElementById('adminModal').addEventListener('click', (event) => {
        const target = event.target.closest('[data-admin]');
        if (target) adminClick(target);
    });
    document.getElementById('adminModal').addEventListener('change', (event) => {
        if (event.target.id === 'af-type' || event.target.id === 'af-set') refreshFieldEditorControls();   // contrôles adaptés au type
        else if (event.target.id === 'tpl-file' && event.target.files[0]) adminTemplateLoad(async () => event.target.files[0].text().then(JSON.parse));
        else if (event.target.id === 'tpl-builtin' && event.target.value) adminTemplateLoad(() => api.templateLoadBuiltin(event.target.value));
    });
}
