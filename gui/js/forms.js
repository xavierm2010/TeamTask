// ==========================================
// FORMULAIRES DYNAMIQUES — un contrôle par champ, choisi selon le TYPE du champ
// ==========================================
let _controlCounter = 0;

function el(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
        if (k === 'class') node.className = v;
        else if (k === 'text') node.textContent = v;
        else if (k in node && k !== 'list') node[k] = v;
        else node.setAttribute(k, v);
    }
    children.forEach(c => c && node.append(c));
    return node;
}

function isEmptyValue(v) {
    return v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0);
}

/** Options d'un champ de liste : actives + la valeur actuelle si elle a été désactivée depuis (jamais perdue). */
function selectChoices(field, current) {
    const currents = Array.isArray(current) ? current : (current ? [current] : []);
    if (field.type === 'person') {
        return state.schema.people
            .filter(p => p.active || currents.includes(p.id))
            .map(p => ({ value: p.id, label: p.active ? p.name : `${p.name} ${UIKit.messages.inactive}` }));
    }
    const set = optionsetOf(field);
    return set.options
        .filter(o => o.active || currents.includes(o.id))
        .map(o => ({ value: o.id, label: o.active ? o.label : `${o.label} ${UIKit.messages.inactive}` }));
}

/**
 * Crée le contrôle d'un champ.
 * @returns {{field, el: HTMLElement, get: () => any, set: (v) => void, input: HTMLElement}}
 *   get() : null si vide ; tableau pour les champs multiples.
 */
function createControl(field, initial, { mode = 'create' } = {}) {
    const id = `ctl-${field.key}-${++_controlCounter}`;
    const wrapper = el('div', { class: 'field' + (field.type === 'long_text' || field.type === 'multiselect' || (field.type === 'person' && field.is_list) ? ' span2' : '') });
    const label = el('label', { text: field.label + (field.required ? ' *' : ''), htmlFor: id });
    let input, get, set;

    switch (field.type) {
        case 'long_text':
            input = el('textarea', { id, rows: 6 });
            get = () => input.value.trim() || null;
            set = (v) => { input.value = v ?? ''; };
            break;
        case 'integer':
        case 'decimal':
            input = el('input', { id, type: 'number', step: field.type === 'integer' ? '1' : 'any' });
            if (field.params.min !== undefined) input.min = field.params.min;
            if (field.params.max !== undefined) input.max = field.params.max;
            get = () => (input.value === '' ? null : Number(input.value));
            set = (v) => { input.value = v ?? ''; };
            break;
        case 'date':
            input = el('input', { id, type: 'date' });
            get = () => input.value || null;
            set = (v) => { input.value = v ? String(v).slice(0, 10) : ''; };
            break;
        case 'datetime':
            input = el('input', { id, type: 'datetime-local' });
            get = () => input.value || null;
            set = (v) => { input.value = v ? String(v).slice(0, 16) : ''; };
            break;
        case 'checkbox':
            input = el('input', { id, type: 'checkbox' });
            get = () => input.checked;
            set = (v) => { input.checked = !!v; };
            break;
        case 'select':
        case 'person': {
            if (field.is_list) {                                  // personnes multiples : cases à cocher
                input = el('div', { class: 'checkbox-group', id });
                const boxes = () => [...input.querySelectorAll('input[type=checkbox]')];
                get = () => { const v = boxes().filter(b => b.checked).map(b => b.value); return v.length ? v : null; };
                set = (v) => {
                    const chosen = Array.isArray(v) ? v : (v ? [v] : []);
                    input.replaceChildren(...selectChoices(field, chosen).map(c => el('label', { class: 'checkbox-item' }, [
                        el('input', { type: 'checkbox', value: c.value, checked: chosen.includes(c.value) }), el('span', { text: c.label })])));
                };
                break;
            }
            input = el('select', { id });
            get = () => input.value || null;
            set = (v) => {
                input.replaceChildren(el('option', { value: '', text: field.type === 'person' ? TT.t('field.unassigned') : TT.t('select.placeholder') }),
                    ...selectChoices(field, v).map(c => el('option', { value: c.value, text: c.label })));
                input.value = v ?? '';
            };
            break;
        }
        case 'multiselect':
            input = el('div', { class: 'checkbox-group', id });
            get = () => { const v = [...input.querySelectorAll('input[type=checkbox]')].filter(b => b.checked).map(b => b.value); return v.length ? v : null; };
            set = (v) => {
                const chosen = Array.isArray(v) ? v : (v ? [v] : []);
                input.replaceChildren(...selectChoices(field, chosen).map(c => el('label', { class: 'checkbox-item' }, [
                    el('input', { type: 'checkbox', value: c.value, checked: chosen.includes(c.value) }), el('span', { text: c.label })])));
            };
            break;
        default:                                                  // short_text et tout type futur « texte »
            input = el('input', { id, type: 'text', maxLength: field.params.max_length || 255 });
            get = () => input.value.trim() || null;
            set = (v) => { input.value = v ?? ''; };
    }
    set(initial);
    if (mode === 'edit' && !field.editable) {
        input.setAttribute('disabled', 'disabled');
        input.querySelectorAll?.('input').forEach(i => i.setAttribute('disabled', 'disabled'));
    }
    wrapper.append(label, input);
    return { field, el: wrapper, input, get, set };
}

/** Remplit `container` avec les contrôles des champs visibles (`visibilityKey` : 'create' | 'detail' | 'list'). */
function buildForm(container, entity, visibilityKey, record, { skip = [], mode = 'create' } = {}) {
    container.replaceChildren();
    const controls = [];
    for (const field of activeFields(entity)) {
        if (!field.visibility[visibilityKey] || skip.includes(field.key)) continue;
        const initial = record ? record.data[field.key] : initialValue(field);
        const control = createControl(field, initial, { mode });
        container.append(control.el);
        controls.push(control);
    }
    return controls;
}

/** Valeur initiale d'un champ à la création : défaut du schéma (sauf jetons dynamiques, résolus par le backend). */
function initialValue(field) {
    const d = field.default;
    return typeof d === 'string' && d.startsWith('@') ? null : (d ?? null);
}

/** Valeurs à créer : tout ce qui n'est pas vide. */
function collectCreate(controls) {
    const values = {};
    for (const c of controls) {
        const v = c.get();
        if (!isEmptyValue(v) && !(c.field.type === 'checkbox' && v === false && !c.field.default)) values[c.field.key] = v;
    }
    return values;
}

/** Modifications : seulement ce qui diffère de l'enregistrement (vide -> null, effacement explicite). */
function collectChanges(controls, record) {
    const changes = {};
    for (const c of controls) {
        if (!c.field.editable) continue;
        const now = c.get();
        const before = record.data[c.field.key];
        const same = isEmptyValue(now) && isEmptyValue(before) || JSON.stringify(now) === JSON.stringify(before);
        if (!same) changes[c.field.key] = isEmptyValue(now) ? null : now;
    }
    return changes;
}

// ==========================================
// FENÊTRE « ENREGISTREMENT » — création / modification générique (tâche, activité, ...)
// ==========================================
let _modalState = null;

/**
 * @param {object} opts entity, record (null = création), parentId, fixed (valeurs imposées, non affichées),
 *                      title, visibilityKey, onSaved(record), allowDelete
 */
function openRecordModal(opts) {
    _modalState = { ...opts, controls: [] };
    document.getElementById('recordModalTitle').textContent = opts.title;
    const skip = Object.keys(opts.fixed || {});
    _modalState.controls = buildForm(document.getElementById('recordForm'), opts.entity,
        opts.visibilityKey || (opts.record ? 'detail' : 'create'), opts.record, { skip, mode: opts.record ? 'edit' : 'create' });
    document.getElementById('btnDeleteRecord').style.display = opts.record && opts.allowDelete ? 'block' : 'none';
    document.getElementById('recordModal').showModal();
}

async function saveRecordModal() {
    await withLock(async () => {
        const m = _modalState;
        if (!m) return;
        try {
            let record;
            if (m.record) {
                const changes = collectChanges(m.controls, m.record);
                record = Object.keys(changes).length ? await api.updateRecord(m.record.id, changes) : m.record;
            } else {
                record = await api.createRecord(m.entity, { ...collectCreate(m.controls), ...(m.fixed || {}) }, m.parentId);
            }
            document.getElementById('recordModal').close();
            if (m.onSaved) await m.onSaved(record);
        } catch (e) {
            showToast(TT.failure(m.record ? 'toast.failed.saveRecord' : 'toast.failed.createRecord', e), 'error');
        }
    });
}

async function deleteRecordModal() {
    await withLock(async () => {
        const m = _modalState;
        if (!m || !m.record) return;
        try {
            await api.deleteRecord(m.record.id);
            document.getElementById('recordModal').close();
            showToast(TT.t('toast.movedToTrash'), 'success');
            if (m.onDeleted) await m.onDeleted(m.record);
        } catch (e) {
            showToast(TT.failure('toast.failed.deleteRecord', e), 'error');
        }
    });
}
