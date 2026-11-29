"""Registre des types de champs. Les modules de ce dossier sont chargés automatiquement :
déposer un fichier ici (avec @register_type) suffit à ajouter un type."""

import importlib
import pkgutil

from teamtask.schema.types.base import (FieldType, FieldValueError, conversion, get_type, known_types,
                                        register_conversion, register_type)

# Types livrés : imports STATIQUES (indispensable pour qu'un exécutable PyInstaller les embarque).
from teamtask.schema.types import checkbox, conversions, datetime_types, number, person, select, text  # noqa: F401,E402

# Types ajoutés plus tard : tout autre fichier de ce dossier est découvert automatiquement (en mode source ;
# empaqueté, `--collect-submodules teamtask` — déjà fait par teamtask.spec — les embarque).
for _module in pkgutil.iter_modules(__path__):
    if _module.name != "base":
        importlib.import_module(f"{__name__}.{_module.name}")

__all__ = ["FieldType", "FieldValueError", "conversion", "get_type", "known_types",
           "register_conversion", "register_type"]
