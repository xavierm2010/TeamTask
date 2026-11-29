// ==========================================
// CORBEILLE — tout ce qui est supprimé reste restaurable
// ==========================================
async function loadTrash() {
    const items = await api.getTrash();
    const container = document.getElementById('trashContainer');
    if (!container) return;
    if (!items.length) {
        container.innerHTML = `<div class="task-list-empty">${escapeHtml(TT.t('trash.empty'))}</div>`;
        return;
    }
    container.innerHTML = `<table class="admin-table"><thead><tr>
            <th>${escapeHtml(TT.t('trash.item'))}</th><th>${escapeHtml(TT.t('trash.type'))}</th><th>${escapeHtml(TT.t('trash.deletedAt'))}</th><th></th>
        </tr></thead><tbody>${items.map(i => `<tr>
            <td>${escapeHtml(i.summary)}</td><td>${escapeHtml(i.entity_label)}</td>
            <td>${escapeHtml(String(i.deleted_at || '').replace('T', ' ').slice(0, 16))}</td>
            <td class="admin-actions">
                <button class="btn" data-trash-action="restore" data-id="${escapeHtml(i.id)}">${escapeHtml(TT.t('trash.restore'))}</button>
                ${state.adminMode ? `<button class="btn red" data-trash-action="purge" data-id="${escapeHtml(i.id)}">${escapeHtml(TT.t('trash.purge'))}</button>` : ''}
            </td></tr>`).join('')}</tbody></table>`;
}

async function restoreFromTrash(id) {
    await withLock(async () => {
        try { await api.restoreRecord(id); } catch (e) { showToast(TT.failure('toast.failed.restore', e), 'error'); return; }
        await loadTrash();
        await loadTasks();
        state.absences = await api.getAbsences();
    });
}

async function purgeFromTrash(id) {
    // Destruction définitive : la seule action pour laquelle une confirmation est demandée.
    if (!await showConfirm({ message: TT.t('confirm.purge'), variant: 'danger' })) return;
    await withLock(async () => {
        try { await api.purgeRecord(id); } catch (e) { showToast(TT.failure('toast.failed.purge', e), 'error'); return; }
        await loadTrash();
    });
}
