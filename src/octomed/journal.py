"""Záznam činnosti. Každý proces píše do vlastního souboru, takže se o něj neperou.

Jeden řádek = jedna událost ve formátu JSON. Když počítač spadne uprostřed zápisu,
přijde se nejvýše o poslední řádky a zbytek zůstane čitelný.
"""
import json
import os
import time
from datetime import datetime

SYNC_SECONDS = 1.0


class Journal:
    def __init__(self, folder, process_name):
        self.name = process_name
        self.file = open(folder / f"{process_name}.jsonl", "a", encoding="utf-8")
        self.last_sync = 0.0

    def med_write(self, event, sync=False, **details):
        """Zapíše událost. Důležité události (sync=True) vynutí zápis až na disk."""
        record = {"time": datetime.now().isoformat(timespec="milliseconds"),
                  "process": self.name, "pid": os.getpid(), "event": event, **details}
        self.file.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.file.flush()                       # z programu do operačního systému
        if sync or time.monotonic() - self.last_sync > SYNC_SECONDS:
            os.fsync(self.file.fileno())        # z operačního systému na disk
            self.last_sync = time.monotonic()

    def med_close(self):
        self.file.close()


def med_read_run(folder):
    """Načte události všech procesů jednoho běhu a seřadí je podle času."""
    records = []
    for path in folder.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                record = json.loads(line)
                record["time"], record["process"], record["event"]   # neúplný záznam -> KeyError
                records.append(record)
            except (ValueError, KeyError, TypeError):
                continue                        # řádek poškozený pádem počítače
    return sorted(records, key=lambda record: record["time"])


def med_list_runs(log_folder):
    """Složky běhů od nejnovějšího."""
    if not log_folder.exists():
        return []
    return sorted((path for path in log_folder.iterdir() if path.is_dir()), reverse=True)


def med_run_ended(records):
    """Byl výpočet řádně uzavřen? Pokud ne, program spadl, nebo ještě běží."""
    return any(record["event"] == "konec_vypoctu" for record in records)
