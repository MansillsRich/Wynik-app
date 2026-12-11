"""
Wynik 
Punto de entrada de la aplicación de práctica musical con reconocimiento en tiempo real.
"""

import os
import sys
from pathlib import Path

# Forzar codificación UTF-8 en todo el entorno de ejecución
os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["PYTHONUTF8"] = "1"
if hasattr(sys, "reconfigure"):
    try:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Garantiza que el directorio raíz del proyecto forme parte de sys.path
RAIZ_PROYECTO = Path(__file__).resolve().parent
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))


def _convertir_desde_terminal(argumentos: list[str]) -> int:
    from argparse import ArgumentParser

    from servicios.omr_service import ErrorOMR, convertir_a_musicxml

    parser = ArgumentParser(prog="Wynik --convertir-omr")
    parser.add_argument("partitura")
    parser.add_argument("carpeta_salida")
    opciones = parser.parse_args(argumentos)
    try:
        salida = convertir_a_musicxml(opciones.partitura, opciones.carpeta_salida)
    except (ErrorOMR, OSError) as error:
        if sys.stderr is not None:
            print(error, file=sys.stderr)
        return 1
    if sys.stdout is not None:
        print(salida)
    return 0


if __name__ == "__main__" and sys.argv[1:2] == ["--convertir-omr"]:
    sys.exit(_convertir_desde_terminal(sys.argv[2:]))


from kivy.utils import platform

ESCRITORIO = platform not in ("android", "ios")

if ESCRITORIO:
    # Tamaño inicial de escritorio (antes de crear la ventana). La ventana se puede
    # redimensionar; la interfaz se adapta desde 360 × 340 (teléfono, apaisado).
    from kivy.config import Config
    Config.set("graphics", "width", "1040")
    Config.set("graphics", "height", "720")
    Config.set("graphics", "resizable", "1")

    # En Linux/escritorio, inicializar los proveedores de audio antes de crear la ventana
    # evita un interbloqueo (GIL deadlock) entre el filtro de eventos SDL2 de Kivy
    # y la detección de dispositivos de PulseAudio/PipeWire al cargar la guía de audio.
    from kivy.core.audio import SoundLoader  # noqa: E402
    for _cls in getattr(SoundLoader, "_classes", []):
        try:
            _cls.extensions()
        except Exception:
            pass

from kivy.core.window import Window  # noqa: E402
from vistas import WynikApp  # noqa: E402

if ESCRITORIO:
    Window.minimum_width, Window.minimum_height = 360, 340


def main():
    """Inicializa y ejecuta la aplicación Wynik."""
    app = WynikApp()
    app.run()


if __name__ == "__main__":
    main()
