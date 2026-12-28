"""Společné pomůcky testů."""
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from octomed.hospital_octopus import hospitalOctopus  # noqa: E402
from octomed.problem import med_build_problem, med_load_plan  # noqa: E402
from octomed.settings import Settings  # noqa: E402

ONE_PER_DAY = {"type": "count", "doctors": ["*"], "max": 1, "per": "day"}
REST = {"type": "sequence", "doctors": ["*"], "first": "night", "then": "day"}


def med_plan(names, days, rules=(), count=1, start="2027-01-04"):
    return {"name": "test", "start_date": start, "days": days,
            "doctors": [{"name": name} for name in names],
            "staffing": [{"shift": "any", "min": count, "max": count}], "rules": list(rules)}


def med_example(name):
    return med_build_problem(med_load_plan(ROOT / "config" / "plans" / f"{name}.json"))


def med_all_solutions(problem):
    """Všechna řešení jedním procesem, stejným způsobem jako pracovník."""
    schedules = [()]
    for _ in problem.slots:
        schedules = [done + (team,) for done in schedules for team in problem.med_options(done)]
    return schedules


class Run:
    """Jeden paralelní výpočet, na jehož konec umí test počkat."""

    def __init__(self, folder):
        self.finished = threading.Event()
        self.octopus = hospitalOctopus(Path(folder), self.finished.set)

    def med_start(self, problem, **settings):
        self.finished.clear()
        self.octopus.med_start(problem, Settings(**{"processes": 3, **settings}))
        return self.octopus

    def med_wait(self, seconds=60):
        assert self.finished.wait(seconds), "výpočet neskončil včas"
        return self.octopus.shared.nocturnalCounter.value
