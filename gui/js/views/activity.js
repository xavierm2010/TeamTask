// ==========================================
// ACTIVITÉS — créneaux planifiés sur une tâche (formulaire généré depuis le schéma)
// ==========================================
function activityRoleKeys() {
    const key = (role) => (fieldByRole('activity', role) || {}).key;
    return { start: key('start'), end: key('end'), category: key('category'), load: key('load') };
}

const dateOnly = (iso) => String(iso).split('T')[0];

/** Crée (parentId + start/end) ou modifie (activityId) une activité. */
async function openActivityModal({ parentId = null, start = null, end = null, activityId = null }) {
    const roles = activityRoleKeys();
    const refresh = async () => { await loadSchedulerData(); };
    if (activityId) {
        const record = await api.getRecord(activityId);
        openRecordModal({ entity: 'activity', record, title: TT.t('activity.edit'), visibilityKey: 'detail',
                          allowDelete: true, onSaved: refresh, onDeleted: refresh });
    } else {
        openRecordModal({ entity: 'activity', parentId, title: TT.t('activity.new'), visibilityKey: 'create',
                          fixed: { [roles.start]: dateOnly(start), [roles.end]: dateOnly(end) }, onSaved: refresh });
    }
    prefillLoadFromCategory(roles);
}

/** Pré-remplit la charge avec la valeur standard de la catégorie choisie (attribut `load` de l'option). */
function prefillLoadFromCategory(roles) {
    const controls = _modalState.controls;
    const category = controls.find(c => c.field.key === roles.category);
    const load = controls.find(c => c.field.key === roles.load);
    if (!category || !load) return;
    category.input.addEventListener('change', () => {
        const option = optionOf(category.field.optionset, category.get());
        if (option && option.attrs.load !== undefined && load.get() === null) load.set(option.attrs.load);
    });
}

/** Glisser-déposer / redimensionnement : met à jour les dates (et la tâche) ; le garde-fou « absence » est côté backend. */
async function moveActivity(id, parentId, start, end) {
    const roles = activityRoleKeys();
    await api.updateRecord(id, { [roles.start]: dateOnly(start), [roles.end]: dateOnly(end) }, { parent_id: parentId });
}
