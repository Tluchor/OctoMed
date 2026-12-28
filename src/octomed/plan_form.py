"""Formulář v konzoli: převod slovního zadání na pravidla uložená v JSON."""
from datetime import date, timedelta

from .period import WEEKDAYS, PlanError, med_plain
from .problem import med_build_problem, med_describe_staffing
from .rules import RULE_TYPES, med_create_rule

SHIFT_WORDS = {"": "any", "d": "day", "n": "night"}
GROUPS = {"vikend": ["so", "ne"], "vsedni": ["po", "ut", "st", "ct", "pa"]}


def med_new_plan():
    """Průvodce novým zadáním."""
    today = date.today()
    monday = today + timedelta(days=-today.weekday() % 7)
    plan = {"name": _ask("Název zadání", "Nové zadání"),
            "start_date": _ask_until("Začátek období RRRR-MM-DD", _parse_date, monday.isoformat()),
            "days": _ask_number("Počet dnů", 7), "doctors": [], "staffing": [], "rules": []}
    print("Lékaři. Kvalifikace pište do závorky: Adam (chirurgie, interna); Barbora; Cyril")
    plan["doctors"] = _ask_until("Seznam oddělený středníky", _parse_doctors)
    print("Obsazení služeb (obecné první, výjimky přidejte potom v úpravách).")
    for shift in ("day", "night"):
        count = _ask_number(f"Kolik lékařů na {'denní' if shift == 'day' else 'noční'} službě", 1)
        plan["staffing"].append({"shift": shift, "min": count, "max": count})
    if _ask_yes("Smí mít lékař nejvýše jednu službu denně?"):
        plan["rules"].append({"type": "count", "doctors": ["*"], "max": 1, "per": "day"})
    if _ask_yes("Zakázat denní službu den po noční?"):
        plan["rules"].append({"type": "sequence", "doctors": ["*"], "first": "night", "then": "day"})
    return med_edit_plan(plan)


def med_edit_plan(plan):
    """Úpravy zadání. Neplatná změna se ohlásí a neuloží. Vrátí upravené zadání."""
    actions = {"1": ("Přidat pravidlo", _add_rule), "2": ("Smazat pravidlo", _delete_rule),
               "3": ("Přidat obsazení (výjimku)", _add_staffing),
               "4": ("Smazat obsazení", _delete_staffing),
               "5": ("Změnit lékaře", _change_doctors), "6": ("Změnit období a název", _change_period)}
    while True:
        print("\n" + med_describe_plan(plan))
        print("\n" + " | ".join(f"{key} {title}" for key, (title, _) in actions.items()) + " | Enter hotovo")
        choice = input("Úprava> ").strip()
        if not choice:
            return plan
        if choice not in actions:
            print("Neznámá volba.")
            continue
        try:
            changed = {**plan, **actions[choice][1](plan)}
            med_build_problem(changed)
            plan = changed
        except (PlanError, ValueError) as error:
            print(f"Změna nebyla provedena: {error}")


def med_describe_plan(plan):
    """Celé zadání česky, aby ho šlo porovnat s tím, co řekl učitel."""
    problem = med_build_problem(plan)
    lines = [f"ZADÁNÍ: {problem.name}",
             f"Období: {problem.slots[0].date:%d.%m.%Y} ({problem.slots[0].weekday}), {plan['days']} dnů",
             "Lékaři:"]
    for doctor in problem.doctors:
        skills = ", ".join(doctor["qualifications"])
        lines.append(f"  {doctor['name']}" + (f" ({skills})" if skills else ""))
    lines.append("Obsazení (platí poslední vyhovující řádek):")
    lines += [f"  {number}. {med_describe_staffing(entry)}" for number, entry in enumerate(plan["staffing"], 1)]
    lines.append("Pravidla:")
    lines += [f"  {number}. {rule.med_describe()}" for number, rule in enumerate(problem.rules, 1)] or ["  žádná"]
    return "\n".join(lines)


# ----- jednotlivé úpravy: každá vrátí jen změněnou část zadání -----

def _add_rule(plan):
    types = list(RULE_TYPES)
    for number, name in enumerate(types, 1):
        print(f"  {number}. {RULE_TYPES[name].title}")
    index = _ask_number("Číslo druhu pravidla") - 1
    if not 0 <= index < len(types):
        raise PlanError("Takový druh pravidla není.")
    rule = {"type": types[index]}
    for field in RULE_TYPES[types[index]].fields:   # formulář se řídí položkami pravidla
        value = QUESTIONS[field](plan)
        if value not in (None, {}):
            rule[field] = value
    print("Rozumím tomu takto:", med_create_rule(rule, plan["doctors"]).med_describe())
    return {"rules": plan["rules"] + [rule]} if _ask_yes("Přidat?") else {}


def _delete_rule(plan):
    return {"rules": _without(plan["rules"], _ask_number("Číslo pravidla"))}


def _add_staffing(plan):
    entry = {"shift": _ask_shift(), "min": _ask_number("Nejméně lékařů")}
    entry["max"] = _ask_number("Nejvýše lékařů", entry["min"])
    require = {}
    while name := _ask("Povinná kvalifikace (Enter = žádná další)", ""):
        require[name] = _ask_number("Nejméně kolik lékařů ji musí mít", 1)
    entry.update({"require": require} if require else {})
    when = _ask_when()
    entry.update({"when": when} if when else {})
    return {"staffing": plan["staffing"] + [entry]}


def _delete_staffing(plan):
    return {"staffing": _without(plan["staffing"], _ask_number("Číslo obsazení"))}


def _change_doctors(plan):
    current = "; ".join(doctor["name"] + (f" ({', '.join(doctor['qualifications'])})"
                                          if doctor.get("qualifications") else "") for doctor in plan["doctors"])
    print("Nyní:", current)
    return {"doctors": _ask_until("Nový úplný seznam", _parse_doctors, current)}


def _change_period(plan):
    return {"name": _ask("Název zadání", plan["name"]),
            "start_date": _ask_until("Začátek období RRRR-MM-DD", _parse_date, plan["start_date"]),
            "days": _ask_number("Počet dnů", plan["days"])}


# ----- otázky -----

def _ask(prompt, default=None):
    answer = input(f"  {prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return answer or default or ""


def _ask_until(prompt, parse, default=None):
    """Ptá se tak dlouho, dokud funkce `parse` odpověď nepřijme."""
    while True:
        try:
            return parse(_ask(prompt, default))
        except ValueError as error:
            print(f"  Chyba: {error}")


def _ask_number(prompt, default=None):
    return _ask_until(prompt, _parse_number, None if default is None else str(default))


def _ask_yes(prompt):
    return med_plain(input(f"  {prompt} [A/n]: ")) not in ("n", "ne")


def _ask_shift(prompt="Směna: d = denní, n = noční, Enter = obě"):
    return _ask_until(prompt, _parse_shift)


def _ask_doctors(plan, prompt="Lékaři (čárkami; * = všichni, @chirurgie = s kvalifikací)"):
    known = {med_plain(doctor["name"]): doctor["name"] for doctor in plan["doctors"]}
    names = _parse_list(_ask(prompt))
    return [known.get(med_plain(name), name) for name in names]


def _ask_when(with_exception=True):
    when = {}
    if days := _ask_until("Dny v týdnu (po,ut,...; vikend; vsedni; Enter = všechny)", _parse_weekdays):
        when["weekdays"] = days
    if weeks := _ask_until("Týdny období (např. 1,2 nebo 2-4; Enter = všechny)", _parse_numbers):
        when["weeks"] = weeks
    if numbers := _ask_until("Pořadová čísla dnů období (např. 1,5-7; Enter = všechny)", _parse_numbers):
        when["days"] = numbers
    if with_exception and med_plain(_ask("Přidat výjimku, kdy to neplatí? a/N")) in ("a", "ano"):
        when["except"] = _ask_when(with_exception=False)
    return when


def _ask_optional_number(prompt):
    return _ask_until(prompt + " (Enter = neomezeno)", lambda text: _parse_number(text) if text else None)


def _ask_per(_):
    words = {"d": "day", "t": "week", "o": "period"}
    return _ask_until("Počítat za: d = den, t = týden, o = celé období", lambda text: _pick(words, text))


QUESTIONS = {   # položka pravidla -> otázka, která ji zjistí
    "doctors": _ask_doctors,
    "partners": lambda plan: _ask_doctors(plan, "S kým smí sloužit (stačí jeden z nich)"),
    "shift": lambda plan: _ask_shift("Jen pro směnu: d = denní, n = noční, Enter = obě"),
    "when": lambda plan: _ask_when(),
    "min": lambda plan: _ask_optional_number("Nejméně"),
    "max": lambda plan: _ask_optional_number("Nejvýše"),
    "per": _ask_per,
    "first": lambda plan: _ask_shift("Po které službě: d = denní, n = noční"),
    "then": lambda plan: _ask_shift("Na kterou nesmí nastoupit: d, n, Enter = žádnou"),
    "days": lambda plan: _ask_number("Kolik následujících dnů", 1),
}


# ----- převod textu na data; při chybě vyvolají ValueError -----

def _pick(words, text):
    if med_plain(text) not in words:
        raise ValueError(f"napište jedno z: {', '.join(word or 'Enter' for word in words)}")
    return words[med_plain(text)]


def _parse_shift(text):
    return _pick(SHIFT_WORDS, text)


def _parse_date(text):
    return date.fromisoformat(text).isoformat()


def _parse_number(text):
    if not text.isdecimal():
        raise ValueError("zadejte celé číslo od 0")
    return int(text)


def _parse_list(text):
    return [part.strip() for part in text.split(",") if part.strip()]


def _parse_weekdays(text):
    result = []
    for word in map(med_plain, _parse_list(text)):
        if word not in GROUPS and word not in WEEKDAYS:
            raise ValueError(f"neznámý den '{word}'")
        result += GROUPS.get(word, [word])
    return result


def _parse_numbers(text):
    """'1,3-5' -> [1, 3, 4, 5]"""
    result = []
    for part in _parse_list(text):
        first, _, last = part.partition("-")
        low, high = _parse_number(first.strip()), _parse_number(last.strip() or first.strip())
        if not 1 <= low <= high <= 366:
            raise ValueError(f"neplatný rozsah '{part}'")
        result += range(low, high + 1)
    return result


def _parse_doctors(text):
    doctors = []
    for part in filter(None, map(str.strip, text.split(";"))):
        name, _, skills = part.partition("(")
        doctors.append({"name": name.strip(), "qualifications": _parse_list(skills.rstrip(") "))})
    if not doctors:
        raise ValueError("zadejte alespoň jednoho lékaře")
    return doctors


def _without(items, number):
    if not 1 <= number <= len(items):
        raise PlanError("Takové číslo v seznamu není.")
    return items[:number - 1] + items[number:]
