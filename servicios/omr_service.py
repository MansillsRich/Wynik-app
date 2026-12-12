"""
Servicio OMR de escritorio con Audiveris y conversión vectorial de PDF.

Permite convertir partituras en PDF o imagen a MusicXML (.mxl / .xml) para que
puedan cargarse con `servicios.partitura_service`.

Multiplataforma:
- Escritorio (Linux, Windows, macOS): invoca el binario de Audiveris si está disponible, o usa el conversor vectorial para PDF digitales.
- Android: habilitado únicamente para PDF digitales mediante el conversor vectorial (Audiveris e imágenes siguen deshabilitados).
"""

import copy
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import Optional

from servicios.almacenamiento import DIRECTORIO_RAIZ, ruta_cache
from servicios.omr_vectorial import ErrorOMRVectorial, convertir_pdf_vectorial

EXTENSIONES_OMR = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
_SUFIJO_COMBINADO = ".completo.mxl"
_RE_DIGITOS = re.compile(r"(\d+)")


class ErrorOMR(Exception):
    """Error al convertir una partitura PDF o imagen a MusicXML."""


def es_plataforma_android() -> bool:
    """Detecta si el proceso se ejecuta en Android sin importar Kivy."""
    if sys.platform == "android" or hasattr(sys, "getandroidapilevel"):
        return True
    return any(var in os.environ for var in ("ANDROID_ARGUMENT", "ANDROID_PRIVATE", "ANDROID_BOOTLOGO"))


def omr_soportado_en_plataforma() -> bool:
    """Indica si la plataforma actual soporta conversión OMR local."""
    return not es_plataforma_android()


def buscar_binario_audiveris(ruta_explicita: Optional[str] = None) -> Optional[str]:
    """Localiza el ejecutable de Audiveris en escritorio, o devuelve None en Android/si no existe."""
    if es_plataforma_android():
        return None

    cache = os.path.join(DIRECTORIO_RAIZ, ".cache", "audiveris")
    candidatos = [
        ruta_explicita,
        os.environ.get("WYNIK_AUDIVERIS_BIN"),
    ]
    if os.name == "nt":
        directorio_app = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else DIRECTORIO_RAIZ
        candidatos.extend([
            os.path.join(directorio_app, "audiveris", "Audiveris.exe"),
            os.path.join(cache, "windows", "Audiveris.exe"),
            os.path.join(cache, "app-5.11.0", "bin", "Audiveris.bat"),
            shutil.which("Audiveris.exe"),
            shutil.which("Audiveris.bat"),
        ])
        for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            carpeta = os.environ.get(variable)
            if carpeta:
                candidatos.append(os.path.join(carpeta, "Audiveris", "Audiveris.exe"))
    else:
        candidatos.extend([
            os.path.join(cache, "app-5.11.0", "bin", "Audiveris"),
            shutil.which("Audiveris"),
            shutil.which("audiveris"),
        ])
    for ruta in candidatos:
        if ruta and os.path.isfile(ruta):
            return os.path.abspath(ruta)
    return None


def omr_disponible(ruta_explicita: Optional[str] = None) -> bool:
    """Devuelve True si la plataforma es compatible y el binario de Audiveris está disponible."""
    return omr_soportado_en_plataforma() and buscar_binario_audiveris(ruta_explicita) is not None


def es_archivo_omr(ruta_archivo: str) -> bool:
    """Verifica si la extensión del archivo corresponde a PDF o imagen soportada por OMR."""
    if not ruta_archivo:
        return False
    _, extension = os.path.splitext(ruta_archivo.lower())
    return extension in EXTENSIONES_OMR


def filtros_selector_partitura(permitir_omr: Optional[bool] = None) -> tuple[list[str], str]:
    """Devuelve (filtros, mensaje) para el selector de partituras según soporte OMR."""
    filtros = ["*.xml", "*.musicxml", "*.mxl"]
    habilitado = omr_disponible() if permitir_omr is None else bool(permitir_omr)
    if habilitado:
        filtros.extend(["*.pdf", "*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp"])
        return filtros, "Elige un archivo MusicXML (.musicxml, .xml, .mxl) o PDF/imagen."
    if permitir_omr is None:
        filtros.append("*.pdf")
        if es_plataforma_android():
            return filtros, "Elige un archivo MusicXML (.musicxml, .xml, .mxl) o un PDF digital."
        return filtros, "Elige un MusicXML o PDF digital. Los escaneos e imágenes necesitan Audiveris."
    return filtros, "Elige un archivo MusicXML (.musicxml, .xml o .mxl)."


def _clave_orden_natural(nombre: str) -> tuple:
    """Clave de ordenamiento natural para respetar secuencias como mvt1, mvt2, ..., mvt10."""
    partes = _RE_DIGITOS.split(nombre.lower())
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in partes if p)


def _buscar_musicxml_generados(carpeta_salida: str) -> list[str]:
    """Busca y ordena naturalmente los archivos MusicXML generados por Audiveris."""
    prioridad = {".mxl": 0, ".musicxml": 1, ".xml": 2}
    encontrados = []
    for raiz, _, archivos in os.walk(carpeta_salida):
        for nombre in archivos:
            nombre_lower = nombre.lower()
            if nombre_lower.endswith(_SUFIJO_COMBINADO):
                continue
            _, ext = os.path.splitext(nombre_lower)
            if ext in prioridad:
                ruta = os.path.abspath(os.path.join(raiz, nombre))
                encontrados.append((prioridad[ext], _clave_orden_natural(nombre), ruta))
    if not encontrados:
        return []
    encontrados.sort(key=lambda item: (item[0], item[1], item[2]))
    prioridad_principal = encontrados[0][0]
    return [ruta for prio, _, ruta in encontrados if prio == prioridad_principal]


def _leer_xml_musicxml(ruta: str) -> ET.Element:
    """Lee el árbol XML principal de un archivo `.mxl`, `.musicxml` o `.xml`."""
    if ruta.lower().endswith(".mxl"):
        with zipfile.ZipFile(ruta, "r") as archivo_zip:
            entrada_xml = None
            if "META-INF/container.xml" in archivo_zip.namelist():
                cont_root = ET.fromstring(archivo_zip.read("META-INF/container.xml"))
                rootfile = cont_root.find(".//{*}rootfile")
                if rootfile is not None:
                    entrada_xml = rootfile.attrib.get("full-path")
            if not entrada_xml or entrada_xml not in archivo_zip.namelist():
                candidatos = [
                    n for n in archivo_zip.namelist()
                    if n.lower().endswith(".xml") and not n.startswith("META-INF/")
                ]
                if not candidatos:
                    raise ErrorOMR(f"El archivo MXL no contiene XML musical: {ruta}")
                entrada_xml = candidatos[0]
            return ET.fromstring(archivo_zip.read(entrada_xml))
    return ET.parse(ruta).getroot()


def _escribir_mxl(raiz: ET.Element, ruta_salida: str) -> str:
    """Empaqueta un árbol MusicXML en un archivo `.mxl` válido."""
    nombre_xml = os.path.splitext(os.path.basename(ruta_salida))[0] + ".xml"
    xml_bytes = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<container>\n"
        "  <rootfiles>\n"
        f'    <rootfile full-path="{nombre_xml}"/>\n'
        "  </rootfiles>\n"
        "</container>\n"
    ).encode("utf-8")
    with zipfile.ZipFile(ruta_salida, "w", compression=zipfile.ZIP_DEFLATED) as archivo_zip:
        archivo_zip.writestr("META-INF/container.xml", container_xml)
        archivo_zip.writestr(nombre_xml, xml_bytes)
    return os.path.abspath(ruta_salida)


def _obtener_o_crear_parte(
    raiz_base: ET.Element,
    parte_id: str,
    score_parts_origen: dict[str, ET.Element],
) -> ET.Element:
    """Devuelve la etiqueta `<part>` correspondiente en `raiz_base`, o la crea si es nueva."""
    for parte in raiz_base.findall("./part"):
        if parte.attrib.get("id") == parte_id:
            return parte

    part_list = raiz_base.find("./part-list")
    if part_list is not None and parte_id in score_parts_origen:
        part_list.append(copy.deepcopy(score_parts_origen[parte_id]))

    nueva_parte = ET.Element("part", {"id": parte_id} if parte_id else {})
    raiz_base.append(nueva_parte)
    return nueva_parte


def _concatenar_musicxml(rutas: list[str], ruta_salida: str) -> str:
    """Concatena múltiples archivos MusicXML (`score-partwise`) en un único `.mxl`."""
    if not rutas:
        raise ErrorOMR("No hay archivos MusicXML para concatenar.")
    if len(rutas) == 1:
        return rutas[0]

    raices = [_leer_xml_musicxml(r) for r in rutas]
    for raiz, ruta in zip(raices, rutas):
        if not raiz.tag.endswith("score-partwise"):
            raise ErrorOMR(f"Formato MusicXML no soportado para concatenar: {ruta}")

    raiz_base = copy.deepcopy(raices[0])
    conteo_compases = {
        parte.attrib.get("id", ""): len(parte.findall("measure"))
        for parte in raiz_base.findall("./part")
    }

    for raiz_extra in raices[1:]:
        score_parts_origen = {
            sp.attrib["id"]: sp
            for sp in raiz_extra.findall("./part-list/score-part")
            if "id" in sp.attrib
        }
        for parte_extra in raiz_extra.findall("./part"):
            pid = parte_extra.attrib.get("id", "")
            parte_destino = _obtener_o_crear_parte(raiz_base, pid, score_parts_origen)
            offset = conteo_compases.get(pid, 0)
            medidas = parte_extra.findall("measure")
            for idx, medida in enumerate(medidas, start=1):
                medida_copia = copy.deepcopy(medida)
                medida_copia.set("number", str(offset + idx))
                parte_destino.append(medida_copia)
            conteo_compases[pid] = offset + len(medidas)

    return _escribir_mxl(raiz_base, ruta_salida)


def convertir_a_musicxml(
    ruta_entrada: str,
    carpeta_salida: Optional[str] = None,
    ruta_audiveris: Optional[str] = None,
    timeout_s: int = 180,
) -> str:
    """Convierte un PDF o imagen musical a MusicXML usando Audiveris CLI en modo -batch.

    Devuelve la ruta al MusicXML generado. Sin Audiveris, usa el conversor
    vectorial para PDF y devuelve un error para imágenes o PDF incompatibles.
    """
    if not ruta_entrada or not os.path.isfile(ruta_entrada):
        raise ErrorOMR(f"No se encuentra el archivo de entrada: {ruta_entrada}")

    if not es_archivo_omr(ruta_entrada):
        raise ErrorOMR("Formato no compatible para OMR. Usa PDF o imagen (PNG, JPG, TIFF, BMP).")

    es_pdf = ruta_entrada.lower().endswith(".pdf")
    if es_plataforma_android() and not es_pdf:
        raise ErrorOMR(
            "La conversión de imágenes no está disponible en Android. "
            "Solo se admiten archivos MusicXML o PDF digitales."
        )

    binario = buscar_binario_audiveris(ruta_audiveris)
    if not binario and not es_pdf:
        raise ErrorOMR(
            "No se encontró el binario de Audiveris. "
            "Instala Audiveris o define WYNIK_AUDIVERIS_BIN."
        )

    nombre_base = os.path.splitext(os.path.basename(ruta_entrada))[0] or "partitura"
    destino = carpeta_salida
    if destino is None:
        carpeta_cache = ruta_cache("omr_salida")
        os.makedirs(carpeta_cache, exist_ok=True)
        destino = tempfile.mkdtemp(dir=carpeta_cache)
    os.makedirs(destino, exist_ok=True)
    if not binario:
        ruta_xml = os.path.join(destino, f"{nombre_base}.musicxml")
        try:
            return convertir_pdf_vectorial(ruta_entrada, ruta_xml)
        except ErrorOMRVectorial as error:
            if es_plataforma_android():
                raise ErrorOMR(
                    f"{error} En Android solo se pueden convertir PDF digitales (no escaneados)."
                ) from error
            raise ErrorOMR(
                f"{error} Para convertir escaneos u otros PDF, instala Audiveris "
                "o define WYNIK_AUDIVERIS_BIN."
            ) from error
    ruta_combinada_previa = os.path.join(destino, f"{nombre_base}{_SUFIJO_COMBINADO}")
    if os.path.isfile(ruta_combinada_previa):
        os.remove(ruta_combinada_previa)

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

    archivos_generados = _buscar_musicxml_generados(destino)
    if not archivos_generados:
        raise ErrorOMR("Audiveris finalizó pero no generó ningún archivo MusicXML.")

    if len(archivos_generados) == 1:
        return archivos_generados[0]

    ruta_combinada = os.path.join(destino, f"{nombre_base}{_SUFIJO_COMBINADO}")
    return _concatenar_musicxml(archivos_generados, ruta_combinada)
