"""
Ubicación y escritura segura de los datos locales (ajustes y progreso).

- Por defecto, la carpeta del proyecto (donde ya se guarda `historial_partituras.json`).
- El ejecutable de Windows usa `%LOCALAPPDATA%/Wynik`.
- `WYNIK_DATOS=<carpeta>` la cambia (pruebas, varias instalaciones).
- En Android la aplicación llama a `configurar_directorio(app.user_data_dir)`.

La escritura es atómica (archivo temporal + `os.replace`): un corte a mitad no deja un JSON
a medias. Un archivo ilegible se trata como vacío y se informa por consola.
"""

import json
import os
import sys
import tempfile
from typing import Any, Optional

DIRECTORIO_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_directorio: Optional[str] = None


def configurar_directorio(ruta: Optional[str]) -> None:
    global _directorio
    if ruta:
        os.makedirs(ruta, exist_ok=True)
    _directorio = ruta


def directorio_datos() -> str:
    ruta = _directorio or os.environ.get("WYNIK_DATOS")
    if ruta:
        return ruta
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
        ruta = os.path.join(base, "Wynik")
        os.makedirs(ruta, exist_ok=True)
        return ruta
    return DIRECTORIO_RAIZ


def ruta_dato(nombre: str) -> str:
    return os.path.join(directorio_datos(), nombre)


def ruta_cache(nombre: str) -> str:
    """Devuelve la ruta dentro de la carpeta .cache de datos, creándola si no existe."""
    directorio = os.path.join(directorio_datos(), ".cache")
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, nombre)


def leer_json(nombre: str, por_defecto: Any) -> Any:
    ruta = ruta_dato(nombre)
    if not os.path.exists(ruta):
        return por_defecto
    try:
        with open(ruta, "r", encoding="utf-8", errors="replace") as archivo:
            return json.load(archivo)
    except (OSError, json.JSONDecodeError) as error:
        print(f"[Wynik] No se pudo leer {nombre}: {error}")
        return por_defecto


def escribir_json(nombre: str, datos: Any, indent: int | None = 2) -> bool:
    ruta = ruta_dato(nombre)
    directorio = os.path.dirname(ruta)
    temporal = None
    try:
        os.makedirs(directorio, exist_ok=True)
        descriptor, temporal = tempfile.mkstemp(prefix=".wynik_", suffix=".json", dir=directorio)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            separadores = (",", ":") if indent is None else None
            json.dump(datos, archivo, ensure_ascii=False, indent=indent, separators=separadores)
        os.replace(temporal, ruta)
        temporal = None
        return True
    except OSError as error:
        print(f"[Wynik] No se pudo guardar {nombre}: {error}")
        return False
    finally:
        if temporal and os.path.exists(temporal):
            try:
                os.remove(temporal)
            except OSError:
                pass
