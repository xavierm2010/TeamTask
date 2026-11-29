// ==========================================
// DÉLÉGATION D'ÉVÉNEMENTS
// ==========================================
function registerEventDelegation() {
    const taskList = document.getElementById('taskList');
    if (taskList) taskList.addEventListener('click', async (event) => {
        const actionEl = event.target.closest('[data-action]');
        if (!actionEl) return;
        const card = actionEl.closest('[data-task-id]');
        const id = card ? card.dataset.taskId : null;
        switch (actionEl.dataset.action) {
            case 'toggle-info':          // la classe `is-open` (sur le conteneur) est celle qu'attend le CSS : affiche la description, tourne la flèche
                event.stopPropagation();
                actionEl.closest('.task-list-card-main-container').classList.toggle('is-open');
                break;
            case 'toggle-status': event.stopPropagation(); await toggleStatus(actionEl.dataset.taskId); break;
            case 'delete-task': event.stopPropagation(); await deleteTaskById(actionEl.dataset.taskId); break;
            case 'open-detail': openDetail(id); break;
        }
    });

    const trash = document.getElementById('trashContainer');
    if (trash) trash.addEventListener('click', (event) => {
        const b = event.target.closest('[data-trash-action]');
        if (!b) return;
        if (b.dataset.trashAction === 'restore') restoreFromTrash(b.dataset.id);
        else purgeFromTrash(b.dataset.id);
    });

    const search = document.getElementById('searchInput');
    let timer = null;
    if (search) search.addEventListener('input', () => {
        clearTimeout(timer);
        timer = setTimeout(() => { state.searchText = search.value; loadTasks(); }, 250);   // la recherche est résolue par le backend
    });
}
