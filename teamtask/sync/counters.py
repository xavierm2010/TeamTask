"""
Compteurs partagés entre postes, sans serveur : un numéro = un fichier `.claim` créé de façon atomique
(O_EXCL) dans le dossier de synchronisation. Deux postes ne peuvent jamais obtenir le même numéro.

Contrairement à l'ancien IdAllocator : pas de limite à 9999, une portée par (entité, valeur de portée),
et pas de balayage du dossier à chaque création (indice mémorisé après le premier appel).
"""

import hashlib
import os
import re
import threading
from pathlib import Path

from teamtask.core.errors import BusinessRuleError

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _dirname(text):
    return text if _SAFE_NAME.match(text) else "x_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


class ClaimCounters:
    MAX_ATTEMPTS = 100000

    def __init__(self, root):
        self.root = Path(root)
        self._hints = {}
        self._lock = threading.Lock()

    def next(self, entity, scope):
        folder = self.root / _dirname(entity) / _dirname(scope)
        folder.mkdir(parents=True, exist_ok=True)
        key = (entity, scope)
        with self._lock:
            number = self._hints.get(key)
            if number is None:
                number = self._highest(folder)
            for _ in range(self.MAX_ATTEMPTS):
                number += 1
                try:
                    os.close(os.open(folder / f"{number:09d}.claim", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                except FileExistsError:
                    continue                      # un autre poste l'a pris : on passe au suivant
                self._hints[key] = number
                return number
        raise BusinessRuleError("err.idAllocationFailed")

    @staticmethod
    def _highest(folder):
        numbers = [int(p.stem) for p in folder.glob("*.claim") if p.stem.isdigit()]
        return max(numbers, default=0)
