"""
Servicio para la persistencia del historial de partituras recientes en JSON.

El archivo está en el directorio de datos (`servicios.almacenamiento`): por defecto la carpeta
del proyecto, como en la versión inicial; `WYNIK_DATOS` lo cambia (pruebas) y en Android es
el directorio de datos de la aplicación.
"""

import json
import os
import unicodedata
from typing import Dict, List, Optional

from .almacenamiento import DIRECTORIO_RAIZ, ruta_dato

NOMBRE_HISTORIAL = "historial_partituras.json"
# Ruta por defecto sin WYNIK_DATOS (se conserva el nombre de la versión inicial).
HISTORIAL_PATH_DEFAULT = os.path.join(DIRECTORIO_RAIZ, NOMBRE_HISTORIAL)


def _ruta(ruta_archivo: Optional[str]) -> str:
    return ruta_archivo or ruta_dato(NOMBRE_HISTORIAL)


def cargar_historial(ruta_archivo: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Carga la lista de partituras guardadas en el historial.
    Retorna una lista de diccionarios con formato:
    [{"nombre": "the-entertainer", "ruta": "/ruta/al/archivo.mxl"}, ...]
    """
    ruta = _ruta(ruta_archivo)
    if os.path.exists(ruta):
        try:
            with open(ruta, "r", encoding="utf-8") as archivo:
                datos = json.load(archivo)
                if isinstance(datos, list):
                    validos = [d for d in datos if isinstance(d, dict) and "ruta" in d and "nombre" in d and os.path.exists(d["ruta"])]
                    if validos:
                        return validos
        except (json.JSONDecodeError, OSError) as error:
            print(f"[HistorialService] Error al leer historial: {error}")

    # Sembrar con canciones de ejemplos incluidas con la app si no hay historial
    ejemplos_dir = os.path.join(DIRECTORIO_RAIZ, "ejemplos")
    resultado = []
    if os.path.isdir(ejemplos_dir):
        for nombre in sorted(os.listdir(ejemplos_dir)):
            if nombre.lower().endswith((".xml", ".musicxml", ".mxl")):
                nombre_base = os.path.splitext(nombre)[0]
                nombre_norm = unicodedata.normalize("NFC", nombre_base)
                resultado.append({"nombre": nombre_norm, "ruta": os.path.join(ejemplos_dir, nombre)})
    return resultado


def guardar_historial(historial: List[Dict[str, str]], ruta_archivo: Optional[str] = None) -> None:
    """
    Guarda la lista de partituras en el archivo de historial de forma atómica.
    """
    import tempfile
    ruta = _ruta(ruta_archivo)
    directorio = os.path.dirname(os.path.abspath(ruta)) or "."
    temporal = None
    try:
        os.makedirs(directorio, exist_ok=True)
        descriptor, temporal = tempfile.mkstemp(prefix=".historial_", suffix=".json", dir=directorio)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(historial, archivo, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)
        temporal = None
    except OSError as error:
        print(f"[HistorialService] Error al guardar historial: {error}")
    finally:
        if temporal and os.path.exists(temporal):
            try:
                os.remove(temporal)
            except OSError:
                pass


def agregar_al_historial(
    historial: List[Dict[str, str]],
    nombre: str,
    ruta: str,
    ruta_archivo: Optional[str] = None
) -> List[Dict[str, str]]:
    """
    Agrega una partitura al historial si no se encuentra ya presente y guarda los cambios.
    Normaliza el nombre y ruta a formato canónico Unicode (NFC).
    """
    nombre_norm = unicodedata.normalize("NFC", str(nombre))
    ruta_norm = unicodedata.normalize("NFC", str(ruta))
    ya_estaba = any(unicodedata.normalize("NFC", str(entrada.get("ruta", ""))) == ruta_norm for entrada in historial)
    if not ya_estaba:
        nuevo_historial = list(historial)
        nuevo_historial.append({"nombre": nombre_norm, "ruta": ruta_norm})
        guardar_historial(nuevo_historial, ruta_archivo)
        return nuevo_historial
    return historial


def eliminar_del_historial(
    historial: List[Dict[str, str]],
    ruta: str,
    ruta_archivo: Optional[str] = None,
    borrar_archivo_fisico: bool = True
) -> List[Dict[str, str]]:
    """
    Elimina una partitura del historial y guarda los cambios en JSON.
    Si `borrar_archivo_fisico` es True y el archivo no pertenece a la carpeta de
    ejemplos empaquetada con la app, se elimina el archivo del almacenamiento local.
    """
    nuevo_historial = [entrada for entrada in historial if entrada.get("ruta") != ruta]
    guardar_historial(nuevo_historial, ruta_archivo)

    if borrar_archivo_fisico and ruta and os.path.isfile(ruta):
        ejemplos_dir = os.path.abspath(os.path.join(DIRECTORIO_RAIZ, "ejemplos"))
        ruta_abs = os.path.abspath(ruta)
        if not ruta_abs.startswith(ejemplos_dir):
            try:
                os.remove(ruta)
            except OSError as error:
                print(f"[HistorialService] No se pudo borrar el archivo físico {ruta}: {error}")

    return nuevo_historial


def detalle_de_entrada(ruta: str, progreso: Optional[Dict] = None) -> str:
    """Texto secundario de una partitura en «Mis partituras»: la carpeta que la contiene (la
    ruta completa no cabe en una pantalla de teléfono) y, si ya se practicó, las sesiones y la
    mejor precisión (`progreso`, una entrada de `progreso_service.resumen_por_partitura`)."""
    if not ruta or not os.path.exists(ruta):
        return "Archivo no encontrado"
    carpeta = os.path.basename(os.path.dirname(os.path.abspath(ruta))) or os.path.dirname(ruta)
    texto = f"Carpeta «{carpeta}»"
    if progreso and progreso.get("sesiones"):
        sesiones = int(progreso["sesiones"])
        texto += (f" · {sesiones} {'sesión' if sesiones == 1 else 'sesiones'}"
                  f" · mejor {round(100 * float(progreso.get('mejor', 0.0)))} %")
    return texto
