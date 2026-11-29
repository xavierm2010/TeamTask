// ==========================================
// VUE ABSENCES — planning annuel par personne
// ==========================================
function ChangeCongeYear(nbYear) {
    dpCongeYearDate += nbYear;
    const label = document.getElementById('congeYearLabel');
    if (label) label.textContent = dpCongeYearDate;
    dpConge.update(getYearConfig(dpCongeYearDate));
}

function goToCurrentCongeYear() {
    dpCongeYearDate = new Date().getFullYear();
    const label = document.getElementById('congeYearLabel');
    if (label) label.textContent = dpCongeYearDate;
    dpConge.update(getYearConfig(dpCongeYearDate));
    if (dpConge) dpConge.scrollTo(currentWeekStart);
}

/**Initialise plannificateur congé*/
function initCongeScheduler() {
    if (!document.getElementById("dpConge")) return;

    dpConge = new DayPilot.Scheduler("dpConge", {
        locale: TT.dayPilotLocale(),
        weekStarts: 1,
        scale: "Week",
        timeHeaders: [
            { groupBy: "Month", format: "MMMM yyyy" },
            { groupBy: "Week" }
        ],
        height: 500,
        rowHeaderWidthAutoFit: true,
        rowHeaderWidthAutoFitMax: 250,
        ...getYearConfig(dpCongeYearDate),

        contextMenu: new DayPilot.Menu({
            items: [{ text: TT.t('common.delete'), onClick: (args) => { deleteConge(args.source.id()) }},]
        }),

        onBeforeTimeHeaderRender: function (args) {
            var currentWeekEnd = currentWeekStartFix.addDays(7);
            if (args.header.level !== 1) return;
            if (args.header.start.ticks < currentWeekEnd.ticks &&
                args.header.end.ticks > currentWeekStartFix.ticks) {
                args.header.cssClass = "current-week-header";
            }
        },

        eventColor: "#E67E22",
        onBeforeEventRender: function (args) {
            args.data.barColor = "#E67E22";
        },

        onBeforeCellRender: function (args) {
            const today = DayPilot.Date.today();
            if (today.ticks >= args.cell.start.ticks && today.ticks < args.cell.end.ticks) {
                args.cell.cssClass = "current-week-cell";
            }
        },

        // Création : sélection d'une plage vide sur la ligne d'une personne.
        timeRangeSelectedHandling: "Enabled",
        onTimeRangeSelected: function (args) {
            saveConge(args.resource, args.start.toString(), args.end.toString());
            args.control.clearSelection();
        },

        // Déplacement (drag & drop) : un congé peut être glissé sur une autre
        // semaine ou vers une autre personne (changement de ressource).
        eventMoveHandling: "Update",
        onEventMoved: async function (args) {
            try {
                await updateAbsence(args.e.id(), args.newResource, args.newStart.toString(), args.newEnd.toString());
            } catch (e) {
                showToast(TT.failure("toast.failed.moveLeave", e), "error");
            } finally {
                await loadCongeSchedulerData();
                state.absences = await api.getAbsences();  // le blocage du planning doit refléter le nouveau congé
            }
        },

        // Redimensionnement (extension/réduction de la période).
        eventResizeHandling: "Update",
        onEventResized: async function (args) {
            try {
                await updateAbsence(args.e.id(), args.e.resource(), args.newStart.toString(), args.newEnd.toString());
            } catch (e) {
                showToast(TT.failure("toast.failed.resizeLeave", e), "error");
            } finally {
                await loadCongeSchedulerData();
                state.absences = await api.getAbsences();
            }
        },

    });

    dpConge.init();
    const label = document.getElementById('congeYearLabel');
    if (label) label.textContent = dpCongeYearDate;
}

async function loadCongeSchedulerData() {
    if (!dpConge) return;
    const data = await api.getAbsenceSchedulerData();
    const events = (data.events || []).map(ev => ({
        ...ev,
    }));
    dpConge.update({ resources: data.resources, events });
}

/** Valeurs d'une absence à partir des RÔLES du schéma (personne, début, fin). */
function absenceValues(personId, start, end) {
    const f = (role) => fieldByRole('absence', role).key;
    return { [f('resource')]: personId, [f('start')]: start.split('T')[0], [f('end')]: end.split('T')[0] };
}

async function updateAbsence(id, personId, start, end) {
    await api.updateRecord(id, absenceValues(personId, start, end));
}

async function saveConge(personId, start, end) {
    await withLock(async () => {
        try {
            await api.createRecord('absence', absenceValues(personId, start, end));
        } catch (e) {
            showToast(TT.failure("toast.failed.saveLeave", e), "error");
            return;
        }

        await loadCongeSchedulerData();
        state.absences = await api.getAbsences();
        if (state.activeView === 'workload') {
            await loadWorkloadView();
        }
    });
}

async function deleteConge(id) {
    await withLock(async () => {
        try {
            await api.deleteRecord(id);
        } catch (e) {
            showToast(TT.failure("toast.failed.deleteLeave", e), "error");
            return;
        }

        await loadCongeSchedulerData();
        state.absences = await api.getAbsences();
        if (state.activeView === 'workload') {
            await loadWorkloadView();
        }
    });
}
