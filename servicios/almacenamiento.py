"""
Ubicación y escritura segura de los datos locales (ajustes y progreso).

- Por defecto, la carpeta del proyecto (donde ya se guarda `historial_partituras.json`).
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


def _directorio_empaquetado() -> str:
    """Directorio escribible por usuario cuando Wynik corre empaquetado (.app / .exe)."""
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support/Wynik")
    elif sys.platform == "win32":
        base = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Wynik")
    else:
        base = os.path.join(
            os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")),
            "Wynik",
        )
    os.makedirs(base, exist_ok=True)
    return base


def directorio_datos() -> str:
    if _directorio:
        return _directorio
    env_dir = os.environ.get("WYNIK_DATOS")
    if env_dir:
        return env_dir
    try:
        from kivy.utils import platform
        if platform in ("android", "ios"):
            from kivy.app import App
            app = App.get_running_app()
            if app is not None and getattr(app, "user_data_dir", None):
                os.makedirs(app.user_data_dir, exist_ok=True)
                return app.user_data_dir
            docs = os.path.expanduser("~/Documents")
            if os.path.isdir(docs):
                return docs
    except Exception:  # noqa: BLE001
        pass
    if getattr(sys, "frozen", False):
        return _directorio_empaquetado()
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


def escribir_json(nombre: str, datos: Any) -> bool:
    ruta = ruta_dato(nombre)
    directorio = os.path.dirname(ruta)
    try:
        os.makedirs(directorio, exist_ok=True)
        descriptor, temporal = tempfile.mkstemp(prefix=".wynik_", suffix=".json", dir=directorio)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)
        return True
    except OSError as error:
        print(f"[Wynik] No se pudo guardar {nombre}: {error}")
        return False
