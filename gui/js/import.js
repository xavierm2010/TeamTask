// ==========================================
// IMPORT CSV — fichier -> association colonnes/champs -> rapport à blanc -> import (une seule opération)
// ==========================================
const importState = { entity: 'task', b64: null, analysis: null, mapping: {}, delimiter: null, report: null };

function bufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = '';
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(binary);
}

function openImport() {
    document.getElementById('settingsModal').close();
    Object.assign(importState, { entity: 'task', b64: null, analysis: null, mapping: {}, delimiter: null, report: null });
    renderImport();
    document.getElementById('importModal').showModal();
}

function importFieldChoices() {
    return activeFields(importState.entity).filter(f => f.editable);
}

function renderImport() {
    const body = document.getElementById('importBody');
    const entities = Object.entries(state.schema.entities).map(([k, e]) => [k, e.label]);
    let html = `<div class="field"><label for="imp-entity">${escapeHtml(TT.t('import.entity'))}</label>
        <select id="imp-entity">${optionsHtml(entities, importState.entity)}</select></div>
        <div class="field"><label for="imp-file">${escapeHtml(TT.t('import.file'))}</label>
        <input type="file" id="imp-file" accept=".csv,.txt,text/csv"></div>`;
    const a = importState.analysis;
    if (a) {
        const fields = importFieldChoices();
        const rows = a.headers.map((h, i) => `<tr><td>${escapeHtml(h)}</td>
            <td><small>${escapeHtml((a.sample[0] || [])[i] || '')}</small></td>
            <td><select data-imp-col="${i}"><option value="">${escapeHtml(TT.t('import.ignore'))}</option>
            ${optionsHtml(fields.map(f => [f.key, f.label]), importState.mapping[String(i)])}</select></td></tr>`).join('');
        html += `<p>${escapeHtml(TT.t('import.found', { count: a.total }))}</p>
            <div class="field"><label for="imp-delim">${escapeHtml(TT.t('import.delimiter'))}</label>
            <select id="imp-delim">${optionsHtml([[',', ','], [';', ';'], ['\t', 'Tab'], ['|', '|']], importState.delimiter || a.delimiter)}</select></div>
            <div class="field"><label for="imp-dates">${escapeHtml(TT.t('import.dateOrder'))}</label>
            <select id="imp-dates"><option value="dmy">${escapeHtml(TT.t('import.dmy'))}</option><option value="mdy">${escapeHtml(TT.t('import.mdy'))}</option></select></div>
            <table class="admin-table"><thead><tr><th>${escapeHtml(TT.t('import.column'))}</th><th>${escapeHtml(TT.t('import.example'))}</th><th>${escapeHtml(TT.t('import.field'))}</th></tr></thead><tbody>${rows}</tbody></table>
            <label><input type="checkbox" id="imp-skip"> ${escapeHtml(TT.t('import.skipInvalid'))}</label>
            <p class="admin-help">${escapeHtml(TT.t('import.multiHelp'))}</p>
            <div class="modal-actions"><button class="btn gris" id="imp-check">${escapeHtml(TT.t('import.check'))}</button>
            <button class="btn" id="imp-run">${escapeHtml(TT.t('import.run'))}</button></div>`;
    }
    const r = importState.report;
    if (r) {
        html += `<div class="admin-impact" id="imp-report"><strong>${escapeHtml(TT.t('import.report', { valid: r.valid, invalid: r.invalid }))}</strong>
            <ul>${r.errors.map(e => `<li>${escapeHtml(TT.t('import.line', { line: e.line }))} — ${e.errors.map(x => escapeHtml(x.message)).join(' ; ')}</li>`).join('')}</ul></div>`;
    }
    body.innerHTML = html;
    const dates = document.getElementById('imp-dates');
    if (dates && importState.dateOrder) dates.value = importState.dateOrder;
    const skip = document.getElementById('imp-skip');
    if (skip) skip.checked = !!importState.skip;
}

function readImportOptions() {
    importState.dateOrder = document.getElementById('imp-dates').value;
    importState.skip = document.getElementById('imp-skip').checked;
    const mapping = {};
    document.querySelectorAll('[data-imp-col]').forEach(s => { if (s.value) mapping[s.dataset.impCol] = s.value; });
    importState.mapping = mapping;
    return { date_order: importState.dateOrder, on_error: importState.skip ? 'skip' : 'abort' };
}

async function importAnalyze(delimiter) {
    try {
        const a = await api.importAnalyze(importState.entity, importState.b64, delimiter || null);
        importState.analysis = a;
        importState.delimiter = a.delimiter;
        importState.mapping = a.mapping;
        importState.report = null;
    } catch (e) {
        importState.analysis = null;
        showToast(TT.failure('toast.failed.import', e), 'error');
    }
    renderImport();
}

async function importFileChosen(file) {
    if (!file) return;
    importState.b64 = bufferToBase64(await file.arrayBuffer());
    await importAnalyze(null);
}

async function importCheck() {
    const options = readImportOptions();
    try { importState.report = await api.importPreview(importState.entity, importState.b64, importState.delimiter, importState.mapping, options); }
    catch (e) { showToast(TT.failure('toast.failed.import', e), 'error'); return; }
    renderImport();
}

async function importRun() {
    const options = readImportOptions();
    await withLock(async () => {
        let result;
        try { result = await api.importRun(importState.entity, importState.b64, importState.delimiter, importState.mapping, options); }
        catch (e) { showToast(TT.failure('toast.failed.import', e), 'error'); return; }
        document.getElementById('importModal').close();
        showToast(TT.t('import.done', { created: result.created, skipped: result.skipped }), 'success');
        await refreshSchema();
        await loadTasks();
    });
}

function registerImportEvents() {
    const modal = document.getElementById('importModal');
    modal.addEventListener('change', (event) => {
        const t = event.target;
        if (t.id === 'imp-entity') { importState.entity = t.value; if (importState.b64) importAnalyze(importState.delimiter); else renderImport(); }
        else if (t.id === 'imp-file') importFileChosen(t.files[0]);
        else if (t.id === 'imp-delim') { importState.delimiter = t.value; importAnalyze(t.value); }
    });
    modal.addEventListener('click', (event) => {
        if (event.target.id === 'imp-check') importCheck();
        else if (event.target.id === 'imp-run') importRun();
    });
}
