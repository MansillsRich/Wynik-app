"""
Servicio OMR (Optical Music Recognition) usando Audiveris en modo CLI (-batch).

Permite convertir partituras en PDF o imagen a MusicXML (.mxl / .xml) para que
puedan cargarse con `servicios.partitura_service`.

Multiplataforma:
- Escritorio (Linux, Windows, macOS): invoca el binario de Audiveris si está disponible.
- Android: deshabilitado por completo (Audiveris requiere JVM 25 SE y binarios de escritorio).
"""

import os
import shutil
import subprocess
import sys
from typing import Optional

from servicios.almacenamiento import DIRECTORIO_RAIZ, ruta_cache

EXTENSIONES_OMR = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


class ErrorOMR(Exception):
    """Error al convertir una partitura PDF o imagen a MusicXML."""


def es_plataforma_android() -> bool:
    """Detecta si el proceso se ejecuta en Android sin importar Kivy."""
    if sys.platform == "android" or hasattr(sys, "getandroidapilevel"):
        return True
    return any(var in os.environ for var in ("ANDROID_ARGUMENT", "ANDROID_PRIVATE", "ANDROID_BOOTLOGO"))


def es_plataforma_ios() -> bool:
    """Detecta si el proceso se ejecuta en iOS sin requerir Kivy."""
    if sys.platform == "ios":
        return True
    if os.environ.get("KIVY_PLATFORM") == "ios":
        return True
    try:
        from kivy.utils import platform
        return platform == "ios"
    except Exception:  # noqa: BLE001
        return False


def omr_soportado_en_plataforma() -> bool:
    """Indica si la plataforma actual soporta conversión OMR local."""
    return not es_plataforma_android()


def _nombre_ejecutable_audiveris() -> str:
    return "Audiveris.bat" if os.name == "nt" else "Audiveris"


def buscar_binario_audiveris(ruta_explicita: Optional[str] = None) -> Optional[str]:
    """Localiza el ejecutable de Audiveris en escritorio, o devuelve None en móvil/si no existe."""
    if es_plataforma_android() or es_plataforma_ios():
        return None

    ejecutable = _nombre_ejecutable_audiveris()
    candidatos = [
        ruta_explicita,
        os.environ.get("WYNIK_AUDIVERIS_BIN"),
        os.path.join(DIRECTORIO_RAIZ, ".cache", "audiveris", "app-5.11.0", "bin", ejecutable),
        shutil.which(ejecutable),
        shutil.which("audiveris"),
    ]
    for ruta in candidatos:
        if ruta and os.path.isfile(ruta):
            return os.path.abspath(ruta)
    return None


def omr_disponible(ruta_explicita: Optional[str] = None) -> bool:
    """Devuelve True si la plataforma admite conversión OMR (Audiveris o PDF digital nativo)."""
    if not omr_soportado_en_plataforma():
        return False
    if es_plataforma_ios():
        return True
    return buscar_binario_audiveris(ruta_explicita) is not None or True


def es_archivo_omr(ruta_archivo: str) -> bool:
    """Verifica si la extensión del archivo corresponde a PDF o imagen soportada por OMR."""
    if not ruta_archivo:
        return False
    _, extension = os.path.splitext(ruta_archivo.lower())
    return extension in EXTENSIONES_OMR


def filtros_selector_partitura(permitir_omr: Optional[bool] = None) -> tuple[list[str], str]:
    """Devuelve (filtros, mensaje) para el selector de partituras según soporte OMR."""
    filtros = ["*.xml", "*.musicxml", "*.mxl"]
    if permitir_omr is None:
        if not omr_soportado_en_plataforma():
            return filtros, "Elige un archivo MusicXML (.musicxml, .xml o .mxl)."
        if buscar_binario_audiveris() is not None:
            filtros.extend(["*.pdf", "*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp"])
            return filtros, "Elige un archivo MusicXML (.musicxml, .xml, .mxl) o PDF/imagen."
        filtros.append("*.pdf")
        return filtros, "Elige un archivo MusicXML (.musicxml, .xml, .mxl) o PDF digital."
    if bool(permitir_omr):
        filtros.extend(["*.pdf", "*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp"])
        return filtros, "Elige un archivo MusicXML (.musicxml, .xml, .mxl) o PDF/imagen."
    return filtros, "Elige un archivo MusicXML (.musicxml, .xml o .mxl)."


def _buscar_musicxml_generado(carpeta_salida: str) -> Optional[str]:
    """Busca el archivo MusicXML (.mxl, .musicxml, .xml) generado por Audiveris."""
    prioridad = {".mxl": 0, ".musicxml": 1, ".xml": 2}
    encontrados = []
    for raiz, _, archivos in os.walk(carpeta_salida):
        for nombre in archivos:
            _, ext = os.path.splitext(nombre.lower())
            if ext in prioridad:
                ruta = os.path.join(raiz, nombre)
                encontrados.append((prioridad[ext], -os.path.getmtime(ruta), ruta))
    if not encontrados:
        return None
    encontrados.sort()
    return os.path.abspath(encontrados[0][2])


def convertir_a_musicxml(
    ruta_entrada: str,
    carpeta_salida: Optional[str] = None,
    ruta_audiveris: Optional[str] = None,
    timeout_s: int = 180,
) -> str:
    """Convierte un PDF o imagen musical a MusicXML usando Audiveris CLI en modo -batch.

    Devuelve la ruta al archivo `.mxl` / `.musicxml` / `.xml` generado.
    Lanza `ErrorOMR` si la plataforma es Android, falta el binario o falla la conversión.
    """
    if es_plataforma_android():
        raise ErrorOMR("La conversión de PDF e imágenes no está disponible en Android.")

    if not ruta_entrada or not os.path.isfile(ruta_entrada):
        raise ErrorOMR(f"No se encuentra el archivo de entrada: {ruta_entrada}")

    if not es_archivo_omr(ruta_entrada):
        raise ErrorOMR("Formato no compatible para OMR. Usa PDF o imagen (PNG, JPG, TIFF, BMP).")

    _, ext = os.path.splitext(ruta_entrada.lower())
    nombre_base = os.path.splitext(os.path.basename(ruta_entrada))[0] or "partitura"
    destino = carpeta_salida or ruta_cache(os.path.join("omr_salida", nombre_base))
    os.makedirs(destino, exist_ok=True)

    binario = buscar_binario_audiveris(ruta_audiveris)
    if not binario:
        if ext == ".pdf":
            from servicios.omr_vectorial import ErrorOMRVectorial, convertir_pdf_vectorial
            ruta_xml = os.path.join(destino, f"{nombre_base}.musicxml")
            try:
                return convertir_pdf_vectorial(ruta_entrada, ruta_xml)
            except ErrorOMRVectorial as error:
                raise ErrorOMR(str(error)) from error
        raise ErrorOMR(
            "No se encontró el binario de Audiveris para convertir imágenes. "
            "En iOS o sin Audiveris, usa un PDF digital o un archivo MusicXML."
        )

    comando = [
        binario,
        "-batch",
        "-transcribe",
        "-export",
        "-output",
        destino,
        "--",
        os.path.abspath(ruta_entrada),
    ]

    try:
        resultado = subprocess.run(
            comando,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ErrorOMR(
            f"La conversión con Audiveris superó el tiempo límite ({timeout_s} s)."
        ) from error
    except OSError as error:
        raise ErrorOMR(f"No se pudo ejecutar Audiveris: {error}") from error

    if resultado.returncode != 0:
        detalle = (resultado.stderr or resultado.stdout or "").strip().splitlines()
        resumen = detalle[-1] if detalle else f"código de salida {resultado.returncode}"
        raise ErrorOMR(f"Audiveris falló al procesar la partitura: {resumen}")

    archivo_generado = _buscar_musicxml_generado(destino)
    if not archivo_generado:
        raise ErrorOMR("Audiveris finalizó pero no generó ningún archivo MusicXML.")

    return archivo_generado
