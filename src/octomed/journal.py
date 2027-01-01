"""Záznam činnosti. Každý proces píše do vlastního souboru, takže se o něj neperou."""
import os
from datetime import datetime


class Journal:
    def __init__(self, folder, process_name):
        self.name = process_name
        self.file = open(folder / f"{process_name}.log", "a", encoding="utf-8")

    def med_write(self, event):
        """Jeden řádek = čas, proces, událost. Řádek přežije i výpadek proudu."""
        time = datetime.now().isoformat(timespec="milliseconds")
        self.file.write(f"{time} {self.name:<24} {event}\n")
        self.file.flush()               # z programu do operačního systému
        os.fsync(self.file.fileno())    # z operačního systému na disk


def med_read_run(folder):
    """Řádky všech procesů jednoho běhu seřazené podle času, kterým každý začíná."""
    return sorted(line for path in folder.glob("*.log")
                  for line in path.read_text(encoding="utf-8", errors="replace").splitlines())
