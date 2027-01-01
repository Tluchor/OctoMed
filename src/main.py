"""Vstupní bod aplikace OctoMed."""
import multiprocessing

from octomed.console import Console

if __name__ == "__main__":            # bez podmínky by každý nový proces spustil celou aplikaci
    multiprocessing.freeze_support()  # nutné, aby se v .exe správně spouštěly další procesy
    Console().med_run()
