"""Données d'exemple fictives (`python main.py --demo`) : découvrir l'application sans rien configurer."""

from datetime import date, timedelta


def seed_demo(api, today=None):
    """Remplit une instance vide (schéma de départ) avec quelques tâches, activités et une absence."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    day = lambda weeks, weekday=0: (monday + timedelta(weeks=weeks, days=weekday)).isoformat()

    ui = api.get_ui_schema()
    task_fields = {f["key"] for f in ui["entities"]["task"]["fields"] if not f["archived"]}

    def options(optionset):
        return [o["id"] for o in ui["optionsets"].get(optionset, {}).get("options", []) if o["active"]]

    status = ui["optionsets"]["status"]["options"]
    initial = next((o["id"] for o in status if o["semantic"] == "initial"), None)
    final = next((o["id"] for o in status if o["semantic"] == "final"), None)
    middle = next((o["id"] for o in status if o["id"] not in (initial, final)), initial)

    people = [p["id"] for p in ui["people"]]
    if not people:
        people = [api.create_record("person", {"name": f"Member {i}"})["id"] for i in (1, 2, 3)]
    groups, categories, priorities, kinds = options("group"), options("category"), options("priority"), options("activity_type")

    samples = [("Prepare the quarterly review", 2, middle), ("Fix the login redirect", 1, initial),
               ("Write the onboarding guide", 3, initial), ("Evaluate the new reporting tool", 4, initial),
               ("Archive last year's documents", 0, final)]
    created = []
    for index, (title, weeks, state) in enumerate(samples):
        values = {"title": title, "status": state, "due_date": day(weeks, 4), "assignee": people[index % len(people)],
                  "group": groups[index % len(groups)] if groups else None,
                  "category": categories[index % len(categories)] if categories else None,
                  "priority": priorities[index % len(priorities)] if priorities else None}
        created.append(api.create_record("task", {k: v for k, v in values.items() if v is not None and k in task_fields}))
    for index, task in enumerate(created[:4]):
        api.create_record("activity", {"activity_type": kinds[index % len(kinds)], "start_date": day(index, 0),
                                       "end_date": day(index, 3)}, task["id"])
    # Une absence pour la dernière personne, sur une semaine sans activité pour elle.
    api.create_record("absence", {"person": people[-1], "start_date": day(5, 0), "end_date": day(5, 5)})
    return len(created)
