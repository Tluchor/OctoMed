"""Nastavení výpočtu uložené v config/settings.json."""
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .period import PlanError

# Zdrojový kód je v <projekt>/src/, program .exe v <projekt>/bin/ - kořen je vždy o složku výš.
if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parents[1]
else:
    ROOT = Path(__file__).resolve().parents[2]
MODES = ("BEZ OMEZENI", "LIMIT", "TIMEOUT")
MAX_PROCESSES = 60


@dataclass
class Settings:
    processes: int | str = "auto"        # "auto" = podle počtu jader, jinak číslo
    PEN_GUINE_MODE: str = "LIMIT"
    limit: int = 10                      # počet rozpisů pro režim LIMIT
    timeout_seconds: float = 30          # čas pro režim TIMEOUT
    max_saved: int = 1000                # kolik rozpisů nejvýše uložit (počítají se všechny)
    tasks_per_process: int = 50          # na kolik úkolů na jeden proces se dělí práce
    plan: str = "config/plans/VO1.json"  # naposledy otevřené zadání

    def med_validate(self):
        if self.processes != "auto" and not _is_int(self.processes, 1, MAX_PROCESSES):
            raise PlanError(f"processes musí být 'auto' nebo číslo 1 až {MAX_PROCESSES}.")
        if self.PEN_GUINE_MODE not in MODES:
            raise PlanError(f"PEN_GUINE_MODE musí být jedno z: {', '.join(MODES)}.")
        if type(self.timeout_seconds) not in (int, float) or not 0 < self.timeout_seconds < 1e9:
            raise PlanError("timeout_seconds musí být kladné číslo.")
        for name in ("limit", "max_saved", "tasks_per_process"):
            if not _is_int(getattr(self, name), 1, 10 ** 12):
                raise PlanError(f"{name} musí být celé číslo od 1.")
        if not isinstance(self.plan, str):
            raise PlanError("plan musí být cesta k souboru.")

    def med_process_count(self):
        if self.processes == "auto":
            return min(os.cpu_count() or 1, MAX_PROCESSES)
        return self.processes

    def med_describe_mode(self):
        return {"BEZ OMEZENI": "BEZ OMEZENÍ (všechna řešení)",
                "LIMIT": f"LIMIT {self.limit} rozpisů",
                "TIMEOUT": f"TIMEOUT {self.timeout_seconds} s"}[self.PEN_GUINE_MODE]


def _is_int(value, low, high):
    return type(value) is int and low <= value <= high


def med_load_settings(path):
    """Chybějící soubor znamená výchozí hodnoty, chybný soubor je chyba."""
    if not path.exists():
        return Settings()
    try:
        settings = Settings(**json.loads(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, TypeError) as error:
        raise PlanError(f"Nastavení {path} nelze načíst: {error}") from error
    settings.med_validate()
    return settings


def med_save_settings(path, settings):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
