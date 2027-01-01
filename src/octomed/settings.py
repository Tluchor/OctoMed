"""Načtení nastavení výpočtu a zadání ze složky config."""
import json
import os
import sys
from pathlib import Path

from .period import PlanError

# Zdrojový kód je v <projekt>/src/octomed/, program .exe v <projekt>/bin/.
if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parents[1]
else:
    ROOT = Path(__file__).resolve().parents[2]


def med_load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise PlanError(f"Soubor {path} nelze načíst: {error}") from error


def med_load_settings(data):
    """Zkontroluje nastavení a místo "auto" doplní počet jader počítače."""
    settings = dict(data)
    if settings["processes"] == "auto":
        settings["processes"] = min(os.cpu_count(), 60)
    if settings["PEN_GUINE_MODE"] not in ("BEZ OMEZENI", "LIMIT", "TIMEOUT"):
        raise PlanError("PEN_GUINE_MODE musí být BEZ OMEZENI, LIMIT nebo TIMEOUT.")
    if type(settings["processes"]) is not int or not 1 <= settings["processes"] <= 60:
        raise PlanError("processes musí být \"auto\" nebo číslo 1 až 60.")
    if type(settings["limit"]) is not int or settings["limit"] < 1 or not settings["timeout_seconds"] > 0:
        raise PlanError("limit musí být celé číslo od 1 a timeout_seconds kladné číslo.")
    return settings
