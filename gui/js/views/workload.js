// ==========================================
// VUE CHARGE PAR PERSONNE / SEMAINE (seuils d'alerte : réglages du module Charge)
// ==========================================
function chargeLevelClass(charge) {
    const { high, full } = state.workloadThresholds;
    if (charge >= full) return 'charge-full';
    if (charge >= high) return 'charge-high';
    if (charge > 0) return 'charge-normal';
    return 'charge-none';
}

function changeWorkloadYear(delta) {
    state.workloadYear += delta;
    loadWorkloadView();
}

function goToCurrentWorkloadYear() {
    state.workloadYear = new Date().getFullYear();
    loadWorkloadView();
}

async function loadWorkloadView() {
    const container = document.getElementById('workloadTableContainer');
    const yearLabel = document.getElementById('workloadYearLabel');
    if (!container) return;
    if (yearLabel) yearLabel.textContent = state.workloadYear;

    const { weeks, people, matrix, absences, thresholds, current_week_key } = await api.getWorkload(state.workloadYear);
    state.workloadThresholds = thresholds;

    if (people.length === 0 || weeks.length === 0) {
        container.innerHTML = `<div class="task-list-empty">${escapeHtml(TT.t('workload.empty', { year: state.workloadYear }))}</div>`;
        return;
    }

    const headerCells = weeks.map(w => {
        const isCurrent = w === current_week_key;
        return `<th class="${isCurrent ? 'workload-current-week' : ''}">${escapeHtml(w.replace(`${state.workloadYear}-`, ''))}</th>`;
    }).join('');

    const bodyRows = people.map(tech => {
        const absenceWeeks = new Set((absences && absences[tech]) || []);
        const cells = weeks.map(w => {
            const charge = (matrix[tech] && matrix[tech][w]) || 0;
            const isCurrent = w === current_week_key;
            const onAbsence = absenceWeeks.has(w);
            const label = charge ? `${charge}%` : '—';
            return `<td class="workload-cell ${chargeLevelClass(charge)} ${isCurrent ? 'workload-current-week' : ''} ${onAbsence ? 'workload-conge' : ''}">${label}</td>`;
        }).join('');
        return `<tr><th class="workload-row-label">${escapeHtml(tech === UNASSIGNED_KEY ? TT.t('field.unassigned') : tech)}</th>${cells}</tr>`;
    }).join('');

    container.innerHTML = `
        <div class="workload-table-scroll">
            <table class="workload-table">
                <thead><tr><th class="workload-row-label">${escapeHtml(TT.t('workload.person'))}</th>${headerCells}</tr></thead>
                <tbody>${bodyRows}</tbody>
            </table>
        </div>
        <div class="workload-legend">
            <span class="workload-legend-item"><span class="workload-cell charge-normal"></span> ${escapeHtml(TT.t('workload.legend.light'))}</span>
            <span class="workload-legend-item"><span class="workload-cell charge-high"></span> ${escapeHtml(TT.t('workload.legend.high'))}</span>
            <span class="workload-legend-item"><span class="workload-cell charge-full"></span> ${escapeHtml(TT.t('workload.legend.full'))}</span>
            <span class="workload-legend-item"><span class="workload-cell workload-current-week"></span> ${escapeHtml(TT.t('workload.legend.currentWeek'))}</span>
            <span class="workload-legend-item"><span class="workload-cell workload-conge"></span> ${escapeHtml(TT.t('workload.legend.leave'))}</span>
        </div>
    `;
}
