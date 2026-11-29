// ==========================================
// DAYPILOT SCHEDULER & ACTIVITÉS
// ==========================================
function ChangeYear(nbYear) {
    dpYearDate += nbYear;
    dpYear.update(getYearConfig(dpYearDate));
}

function changeWeek(nbWeeks) {
    currentWeekStart = currentWeekStart.addDays(nbWeeks * 7);
    loadSchedulerData();
}
 
function goToCurrentWeek() {
    currentWeekStart = getMondayOf(DayPilot.Date.today());
    loadSchedulerData();
}

function getYearConfig(year) {
    const start = new DayPilot.Date(`${year}-01-01`).firstDayOfWeek(1);
    const nextYearStart = new DayPilot.Date(`${year + 1}-01-01`).firstDayOfWeek(1);
    const totalDays = Math.ceil((nextYearStart.getTime() - start.getTime()) / (1000 * 60 * 60 * 24));
    return { startDate: start, days: totalDays };
}

/**Détection des conflits avec congé */
function findCongeConflict(personIds, startStr, endStr) {
    if (!personIds || !personIds.length) return null;  // tâche non assignée : rien à bloquer
    const start = new DayPilot.Date(startStr);
    const end = new DayPilot.Date(endStr);
    return (state.absences || []).find(a => {
        if (!personIds.includes(a.person)) return false;
        return start.ticks < new DayPilot.Date(a.end).ticks && end.ticks > new DayPilot.Date(a.start).ticks;
    }) || null;
}

function congeConflictMessage(absence) {
    const start = new DayPilot.Date(absence.start).toString("d MMM yyyy");
    const end = new DayPilot.Date(absence.end).addDays(-1).toString("d MMM yyyy");
    return TT.t('conflict.onLeave', { person: absence.name, start, end });
}

function congeConflictForCell(tacheId, cellStart, cellEnd) {
    const task = findTask(tacheId);
    return findCongeConflict(taskPersons(task), cellStart.toString(), cellEnd.toString());
}

function sharedSchedulerHandlers() {
    return {
        height: 350,
        rowHeaderWidthAutoFit: true,
        rowHeaderWidthAutoFitMax: 500,

        onBeforeTimeHeaderRender: function (args) {
            var currentWeekEnd = currentWeekStart.addDays(7);
            if (args.header.level !== 1) return;
            if (args.header.start.ticks < currentWeekEnd.ticks &&
                args.header.end.ticks > currentWeekStart.ticks) {
                args.header.cssClass = "current-week-header";
            }
        },

        onBeforeEventRender: function (args) {
            args.data.barColor = args.data.color || DEFAULT_ACTIVITY_COLOR;   // couleur portée par l'option de catégorie
        },
 
        // A. CRÉATION (sélection d'une plage vide)
        timeRangeSelectedHandling: "Enabled",
        onTimeRangeSelected: function (args) {
            const task = findTask(args.resource);
            const conflict = findCongeConflict(taskPersons(task), args.start.toString(), args.end.toString());
            if (conflict) {
                showToast(congeConflictMessage(conflict), "warning");
                args.control.clearSelection();
                return;
            }
            openActivityModal({ parentId: args.resource, start: args.start.toString(), end: args.end.toString() });
            args.control.clearSelection();
        },
 
        // B. DÉPLACEMENT (drag & drop)
        eventMoveHandling: "Update",
        onEventMoved: async function (args) {
            const task = findTask(args.newResource);
            const conflict = findCongeConflict(taskPersons(task), args.newStart.toString(), args.newEnd.toString());
            if (conflict) {
                showToast(congeConflictMessage(conflict), "warning");
                await loadSchedulerData();  // annule le déplacement avec rechargement depuis la DB
                return;
            }
            try {
                await moveActivity(args.e.id(), args.newResource, args.newStart.toString(), args.newEnd.toString());
            } catch (e) {
                showToast(TT.failure("toast.failed.moveActivity", e), "error");
            } finally {
                await loadSchedulerData();
            }
        },
 
        // C. REDIMENSIONNEMENT
        eventResizeHandling: "Update",
        onEventResized: async function (args) {
            const task = findTask(args.e.resource());
            const conflict = findCongeConflict(taskPersons(task), args.newStart.toString(), args.newEnd.toString());
            if (conflict) {
                showToast(congeConflictMessage(conflict), "warning");
                await loadSchedulerData();  // annule le déplacement avec rechargement depuis la DB
                return;
            }
            try {
                await moveActivity(args.e.id(), args.e.resource(), args.newStart.toString(), args.newEnd.toString());
            } catch (e) {
                showToast(TT.failure("toast.failed.resizeActivity", e), "error");
            } finally {
                await loadSchedulerData();
            }
        },
 
        // D. ÉDITION / SUPPRESSION (clic sur un bloc existant)
        onEventClick: function (args) {
            openActivityModal({ activityId: args.e.id() });
        }
    };
}

/**Initialise plannificateur tache année*/
function initYearScheduler() {
    if (!document.getElementById("dpYear") || !document.getElementById("dpWeek")) return;
    // NB : la mise en évidence de la semaine en cours (surlignage de l'en-tête)
    // est gérée dans sharedSchedulerHandlers().onBeforeTimeHeaderRender, qui
    // recalcule les bornes de currentWeekStart à chaque rendu — rien à
    // précalculer ici.

    dpYear = new DayPilot.Scheduler("dpYear", {
        locale: TT.dayPilotLocale(),
        weekStarts: 1,
        scale: "Week",
        timeHeaders: [
            { groupBy: "Month", format: "MMMM yyyy" },
            { groupBy: "Week" }
        ],

        ...getYearConfig(dpYearDate),
        ...sharedSchedulerHandlers(),

        onBeforeCellRender: function (args) {
            var today = DayPilot.Date.today();
            if (today.ticks >= args.cell.start.ticks &&
                today.ticks < args.cell.end.ticks) {
                args.cell.cssClass = "current-week-cell";
            }
            if (congeConflictForCell(args.cell.resource, args.cell.start, args.cell.end)) {
                args.cell.cssClass = "conflit-week-cell";
                args.cell.disabled = true;
            }
        },
        
    });

    dpYear.init();
}

/**Initialise plannificateur tache semaine*/
function initWeekScheduler() {
    if (!document.getElementById("dpWeek")) return;
 
    dpWeek = new DayPilot.Scheduler("dpWeek", {
        locale: TT.dayPilotLocale(),
        weekStarts: 1,
        scale: "Day",
        days: 7,
        startDate: currentWeekStart,
        timeHeaders: [
            { groupBy: "Day", format: "d" }
        ],
        cellWidth: 100,
        ...sharedSchedulerHandlers(),
 
        // Surligne la colonne du jour courant, uniquement quand "aujourd'hui"
        // fait partie de la semaine actuellement affichée.
        onBeforeCellRender: function (args) {
            const today = DayPilot.Date.today();
            if (today.ticks >= args.cell.start.ticks && today.ticks < args.cell.end.ticks) {
                args.cell.cssClass = "current-week-cell";
            }
            if (congeConflictForCell(args.cell.resource, args.cell.start, args.cell.end)) {
                args.cell.cssClass = "conflit-week-cell";
                args.cell.disabled = true;
            }
        },
    });
 
    dpWeek.init();
    updateWeekRangeLabel();
}

function updateWeekRangeLabel() {
    const label = document.getElementById('weekRangeLabel');
    if (!label) return;
    const weekEnd = currentWeekStart.addDays(6);
    label.textContent = `${currentWeekStart.toString("d MMM")} - ${weekEnd.toString("d MMM yyyy")}`;
}

/**Chargement des activités*/
async function loadSchedulerData() {
    if (!dpYear && !dpWeek) return;
    const data = await api.getPlanningData(taskQuery());
    state.absences = await api.getAbsences();
    const events = data.events || [];
    if (dpYear) {
        dpYear.update({ resources: data.resources, events });
    }
    if (dpWeek) {
        const weekEnd = currentWeekStart.addDays(7);
        const weekEvents = events.filter(ev => {
            const s = new DayPilot.Date(ev.start);
            const e = new DayPilot.Date(ev.end);
            return s.ticks < weekEnd.ticks && e.ticks > currentWeekStart.ticks;
        });
        dpWeek.update({ resources: data.resources, events: weekEvents, startDate: currentWeekStart });
        updateWeekRangeLabel();
    }
}
