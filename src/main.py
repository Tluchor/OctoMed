"""Vstupní bod aplikace OctoMed."""
import multiprocessing
import sys

from octomed.console import Console
from octomed.period import PlanError


def _main():
    sys.stdout.reconfigure(errors="replace")   # nezobrazitelný znak nesmí shodit program
    try:
        Console().med_run()
    except PlanError as error:
        input(f"Chyba: {error}\nOpravte soubor a spusťte program znovu. Enter ukončí program.")


if __name__ == "__main__":           # bez podmínky by každý nový proces spustil celou aplikaci
    multiprocessing.freeze_support()  # nutné, aby se v .exe správně spouštěly další procesy
    _main()
