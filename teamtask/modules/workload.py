"""
Module Charge : charge hebdomadaire (en %) de chaque personne, dérivée des activités planifiées et des absences.

C'est une VUE dérivée des données (activités + paramètres du module), pas une donnée de base : elle reste isolée,
donc remplaçable sans toucher au reste. Elle ne connaît aucun nom de champ (voir WorkloadSource, qui lit les rôles) ;
ses paramètres (jours travaillés, charge d'une absence, seuils d'alerte) sont les réglages partagés du module
(modules/settings.py).
"""

from datetime import datetime, timedelta


def _as_percent(value):
    """Charge lue dans les données : entier >= 0, sinon None (une valeur invalide ne casse jamais le calcul)."""
    try:
        number = float(value)
        return int(number) if number >= 0 and number == int(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


class WorkloadService:
    # Clé technique des activités sans personne assignée ; l'interface la traduit à l'affichage.
    UNASSIGNED = "__UNASSIGNED__"

    def __init__(self, source, absences=None, settings=None):
        """`source` : WorkloadSource (planning.py) ; `absences` : module Absences (ou None) ;
        `settings` : fonction sans argument -> réglages du module (modules/settings.py), défauts si absente."""
        from teamtask.modules.settings import DEFAULTS
        self.source = source
        self.absence_module = absences
        self._settings = settings or (lambda: dict(DEFAULTS["workload"]))

    # ---------- calendrier ----------
    @staticmethod
    def _week_year_and_key(date_str):
        """(année ISO, "AAAA-Sxx") d'une date "AAAA-MM-JJ", ou (None, None) si elle est invalide."""
        try:
            year, week, _ = datetime.strptime(date_str, "%Y-%m-%d").isocalendar()
            return year, f"{year}-S{week:02d}"
        except (ValueError, TypeError):
            return None, None

    @staticmethod
    def _iso_weeks_in_year(year):
        """Nombre de semaines ISO de l'année (52 ou 53) : le 28 décembre est toujours dans la dernière."""
        return datetime(year, 12, 28).isocalendar()[1]

    def _all_weeks_of_year(self, year):
        return [f"{year}-S{w:02d}" for w in range(1, self._iso_weeks_in_year(year) + 1)]

    def _weeks_spanned(self, start_str, end_str=None):
        """Semaines touchées par [début, fin[ (fin EXCLUSIVE), dans l'ordre. Sans fin valide, seule la semaine du début."""
        try:
            start = datetime.strptime(start_str, "%Y-%m-%d")
        except (ValueError, TypeError):
            return []
        try:
            last = datetime.strptime(end_str, "%Y-%m-%d") - timedelta(days=1)
        except (ValueError, TypeError):
            last = start
        if last < start:
            last = start
        weeks = []
        cursor = start - timedelta(days=start.weekday())            # lundi de la première semaine
        while cursor <= last:
            weeks.append(self._week_year_and_key(cursor.strftime("%Y-%m-%d")))
            cursor += timedelta(days=7)
        return weeks

    @staticmethod
    def _number(value):
        """Entier si la valeur est ronde, sinon arrondi à une décimale (ex. 33,3 % par jour pour 3 jours travaillés)."""
        value = round(value, 1)
        return int(value) if value == int(value) else value

    # ---------- absences ----------
    def _absence_contribution(self, year):
        """
        {personne: {semaine: charge en %}} dérivé des absences : chaque jour TRAVAILLÉ d'absence consomme une part de la
        capacité de la semaine (réglage « charge d'une absence par jour », automatique par défaut : 100 % ÷ nombre de
        jours travaillés, donc une semaine complète d'absence = 100 %). Fin d'absence exclusive.
        """
        if self.absence_module is None:
            return {}
        cfg = self._settings()
        working_days = set(cfg["working_days"])
        per_day = cfg["absence_percent_per_day"] or (100 / len(working_days))
        result = {}
        for absence in self.absence_module.absences():
            person = absence["name"]
            if not person:
                continue
            try:
                day = datetime.strptime(absence["start"], "%Y-%m-%d")
                end = datetime.strptime(absence["end"], "%Y-%m-%d")
            except (ValueError, TypeError):
                continue
            while day < end:
                if day.isoweekday() in working_days:
                    day_year, week = self._week_year_and_key(day.strftime("%Y-%m-%d"))
                    if day_year == year:
                        weeks = result.setdefault(person, {})
                        weeks[week] = self._number(min(100, weeks.get(week, 0) + per_day))
                day += timedelta(days=1)
        return result

    # ---------- calcul ----------
    def compute_weekly_load(self, year=None):
        """
        {
            "year": 2026,
            "weeks": ["2026-S01", …],                          # TOUTES les semaines de l'année
            "people": ["Alice", …],                            # triés ; clé UNASSIGNED pour les activités sans personne
            "rows": [{"person": …, "week": …, "load": n}, …],  # cases non vides
            "matrix": {personne: {semaine: charge}},           # accès direct pour l'interface
            "absences": {personne: [semaines avec absence]},   # pour distinguer visuellement charge et absence
            "thresholds": {"high": 70, "full": 100},           # seuils d'alerte (réglages du module)
            "current_week_key": "2026-S47",                    # semaine courante (mise en évidence), ou None
        }
        """
        current_year, current_week_key = self._week_year_and_key(datetime.now().strftime("%Y-%m-%d"))
        year = year or current_year

        standard_load = self.source.charge_by_type()
        totals = {}                                              # {personne: {semaine: charge cumulée}}
        for activity in self.source.activities():
            person = activity["person"] or self.UNASSIGNED
            explicit = _as_percent(activity.get("load"))
            load = explicit if explicit is not None else standard_load.get(activity["category"], 0)
            for activity_year, week in self._weeks_spanned(activity["start"], activity.get("end")):
                if activity_year != year:
                    continue                                     # hors de l'année consultée
                weeks = totals.setdefault(person, {})
                weeks[week] = weeks.get(week, 0) + load

        # Les absences s'ajoutent APRÈS les activités dans la même matrice : les seuils d'alerte en tiennent compte
        # sans logique supplémentaire côté interface.
        absence_load = self._absence_contribution(year)
        for person, weeks in absence_load.items():
            totals.setdefault(person, {})
            for week, load in weeks.items():
                totals[person][week] = totals[person].get(week, 0) + load

        all_weeks = self._all_weeks_of_year(year)
        # Les personnes actives sont toujours affichées, plus toute personne désactivée qui a malgré tout de la charge.
        people = sorted(set(self.source.active_people()) | set(totals))
        rows = [{"person": p, "week": w, "load": totals.get(p, {}).get(w, 0)}
                for p in people for w in all_weeks if totals.get(p, {}).get(w, 0) > 0]
        cfg = self._settings()
        return {
            "year": year, "weeks": all_weeks, "people": people, "rows": rows, "matrix": totals,
            "absences": {p: sorted(weeks) for p, weeks in absence_load.items()},
            "thresholds": {"high": cfg["threshold_high"], "full": cfg["threshold_full"]},
            "current_week_key": current_week_key if year == current_year else None,
        }
