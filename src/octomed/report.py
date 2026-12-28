"""Převod výsledků a stavu výpočtu na text srozumitelný člověku."""
import csv

from .period import SHIFT_NAMES

WORKER_STATES = ("startuje", "počítá", "pauza", "hotovo")


def med_format_schedule(problem, schedule, number):
    """Tabulka jednoho rozpisu: řádek = den, sloupce = denní a noční služba."""
    cells = [", ".join(problem.med_team_names(team)) or "-" for team in schedule]
    width = max(len("Denní 07-19"), *(len(cell) for cell in cells[::2]))
    lines = [f"Rozpis č. {number}" + (f" (přání: {problem.med_score(schedule):+d})"
                                      if problem.preferences else ""),
             f"  {'Den':<14}{'Denní':<{width}}  Noční"]
    for slot, day, night in zip(problem.slots[::2], cells[::2], cells[1::2]):
        if slot.weekday == "po" and slot.day > 1:
            lines.append("")   # mezera mezi týdny
        lines.append(f"  {slot.weekday} {slot.date:%d.%m.%Y} {day:<{width}}  {night}")
    return "\n".join(lines)


def med_export_csv(path, problem, schedules):
    """Uloží rozpisy pro Excel (středníky, UTF-8 s BOM kvůli diakritice)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["rozpis", "datum", "den", "služba", "lékaři"])
        for number, schedule in enumerate(schedules, 1):
            for slot, team in zip(problem.slots, schedule):
                writer.writerow([number, slot.date.isoformat(), slot.weekday,
                                 SHIFT_NAMES[slot.shift], ", ".join(problem.med_team_names(team))])


def med_certainty(tally, slot, bit):
    """V jaké části nalezených rozpisů (0 až 1) má lékař danou směnu."""
    total = sum(tally[slot].values())
    return sum(count for team, count in tally[slot].items() if team & bit) / total if total else 0.0


def med_format_doctor(problem, schedule, tally, bit, complete):
    """Přehled směn jednoho lékaře a jejich jistota napříč všemi nalezenými rozpisy."""
    mine = [slot for slot in problem.slots if schedule[slot.index] & bit]
    nights = sum(slot.shift == "night" for slot in mine)
    weekends = sum(slot.weekday in ("so", "ne") for slot in mine)
    lines = [f"Lékař: {problem.med_team_names(bit)[0]}", "", "Služby ve vybraném rozpisu:"]
    lines += [f"  {slot}" for slot in mine] or ["  žádné"]
    lines += [f"  Celkem {len(mine)} služeb = {12 * len(mine)} hodin, "
              f"z toho {nights} nočních a {weekends} víkendových", "",
              f"Jistota směn (porovnáno {sum(tally[0].values())} rozpisů):"]
    total = sum(tally[0].values())
    for slot in problem.slots:
        served = sum(count for team, count in tally[slot.index].items() if team & bit)
        note = ""
        if complete:   # "vždy" a "nikdy" smíme tvrdit jen po prohledání všech možností
            note = "  <- slouží vždy" if served == total else "  <- neslouží nikdy" if not served else ""
        lines.append(f"  {str(slot):<18}{100 * med_certainty(tally, slot.index, bit):6.1f} %{note}")
    if not complete:
        lines.append("  Pozor: neprošly se všechny možnosti, jde jen o podíl v nalezených rozpisech.")
    return "\n".join(lines)


def dem_format_status(snapshot):
    """Stav celého výpočtu a tabulka činnosti pracovníků."""
    done, tasks = snapshot["tasks_done"], snapshot["tasks"]
    percent = 100 * done / tasks if tasks else 100
    speed = snapshot["nodes"] / snapshot["elapsed"] if snapshot["elapsed"] else 0
    lines = [f"Stav: {snapshot['state']} | zadání: {snapshot['plan']}",
             f"Nalezeno rozpisů: {snapshot['found']} | hotové úkoly: {done} z {tasks} ({percent:.0f} %)",
             f"Čas výpočtu: {snapshot['elapsed']:.1f} s | prozkoumáno {snapshot['nodes']} kroků "
             f"({speed:.0f} za sekundu)"]
    if snapshot["workers"]:
        lines.append(f"  {'Pracovník':<25}{'PID':>7}  {'činnost':<10}{'úkol':>8}{'hotovo':>8}"
                     f"{'kroků':>13}{'nalezeno':>13}")
    lines += [dem_format_worker(worker) for worker in snapshot["workers"]]
    return "\n".join(lines)


def dem_format_worker(worker):
    state = WORKER_STATES[worker["state"]]
    if not worker["alive"] and state != "hotovo":
        state = "ukončen"
    return (f"  {worker['name']:<25}{worker['pid']:>7}  {state:<10}{worker['task']:>8}"
            f"{worker['tasks_done']:>8}{worker['nodes']:>13}{worker['found']:>13}")
