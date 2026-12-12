import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from unittest.mock import patch

from servicios.omr_service import (
    ErrorOMR,
    _buscar_musicxml_generados,
    buscar_binario_audiveris,
    convertir_a_musicxml,
    es_archivo_omr,
    es_plataforma_android,
    filtros_selector_partitura,
    omr_disponible,
    omr_soportado_en_plataforma,
)
from servicios.partitura_service import cargar_partitura


def _crear_mxl_minimo(ruta_mxl: str, compases: list[tuple[str, str]]) -> None:
    """Crea un archivo `.mxl` válido con compases `(numero, paso_nota)` en 4/4."""
    medidas_xml = []
    for idx, (num, paso) in enumerate(compases):
        atributos = (
            "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
            "<clef><sign>G</sign><line>2</line></clef></attributes>"
            if idx == 0
            else ""
        )
        medidas_xml.append(
            f'<measure number="{num}">{atributos}'
            f"<note><pitch><step>{paso}</step><octave>4</octave></pitch>"
            f"<duration>4</duration><type>whole</type></note></measure>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<score-partwise version=\"3.1\">"
        '<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>'
        f'<part id="P1">{"".join(medidas_xml)}</part>'
        "</score-partwise>"
    ).encode("utf-8")
    container = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>'
    ).encode("utf-8")
    with zipfile.ZipFile(ruta_mxl, "w") as zf:
        zf.writestr("META-INF/container.xml", container)
        zf.writestr("score.xml", xml)


class TestOmrService(unittest.TestCase):
    def test_deshabilitado_por_completo_en_android_por_env(self):
        with patch.dict(os.environ, {"ANDROID_ARGUMENT": "1"}, clear=False):
            self.assertTrue(es_plataforma_android())
            self.assertFalse(omr_soportado_en_plataforma())
            self.assertIsNone(buscar_binario_audiveris("/ruta/falsa/Audiveris"))
            self.assertFalse(omr_disponible("/ruta/falsa/Audiveris"))
            with self.assertRaises(ErrorOMR):
                convertir_a_musicxml("partitura.pdf")

    def test_deshabilitado_en_android_por_sys_platform(self):
        with patch.object(sys, "platform", "android"):
            self.assertTrue(es_plataforma_android())
            self.assertFalse(omr_soportado_en_plataforma())

    def test_es_archivo_omr(self):
        self.assertTrue(es_archivo_omr("obra.pdf"))
        self.assertTrue(es_archivo_omr("SCAN.PNG"))
        self.assertTrue(es_archivo_omr("foto.jpeg"))
        self.assertFalse(es_archivo_omr("partitura.mxl"))
        self.assertFalse(es_archivo_omr("partitura.xml"))
        self.assertFalse(es_archivo_omr(""))

    def test_buscar_binario_por_variable_entorno(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bin_falso = os.path.join(tmpdir, "Audiveris")
            with open(bin_falso, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\n")
            with patch("servicios.omr_service.es_plataforma_android", return_value=False):
                with patch.dict(os.environ, {"WYNIK_AUDIVERIS_BIN": bin_falso}, clear=False):
                    encontrado = buscar_binario_audiveris()
                    self.assertEqual(encontrado, os.path.abspath(bin_falso))
                    self.assertTrue(omr_disponible())

    def test_convertir_a_musicxml_exitoso_con_mock(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_falso = os.path.join(tmpdir, "mi_obra.pdf")
            bin_falso = os.path.join(tmpdir, "Audiveris")
            salida_dir = os.path.join(tmpdir, "salida")
            with open(pdf_falso, "wb") as f:
                f.write(b"%PDF-1.4")
            with open(bin_falso, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\n")

            def fake_run(comando, **_kwargs):
                os.makedirs(salida_dir, exist_ok=True)
                with open(os.path.join(salida_dir, "mi_obra.mxl"), "wb") as mxl:
                    mxl.write(b"PK\x03\x04")
                return subprocess.CompletedProcess(comando, 0, stdout="OK", stderr="")

            with patch("servicios.omr_service.es_plataforma_android", return_value=False):
                with patch("servicios.omr_service.subprocess.run", side_effect=fake_run) as mock_run:
                    ruta_mxl = convertir_a_musicxml(
                        pdf_falso,
                        carpeta_salida=salida_dir,
                        ruta_audiveris=bin_falso,
                    )

            self.assertTrue(ruta_mxl.endswith("mi_obra.mxl"))
            cmd_llamado = mock_run.call_args[0][0]
            self.assertIn("-batch", cmd_llamado)
            self.assertIn("-transcribe", cmd_llamado)
            self.assertIn("-export", cmd_llamado)
            self.assertIn("-output", cmd_llamado)

    def test_convertir_falla_si_audiveris_retorna_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_falso = os.path.join(tmpdir, "mi_obra.pdf")
            bin_falso = os.path.join(tmpdir, "Audiveris")
            with open(pdf_falso, "wb") as f:
                f.write(b"%PDF-1.4")
            with open(bin_falso, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\n")

            fake_res = subprocess.CompletedProcess(["Audiveris"], 1, stdout="", stderr="Error fatal")
            with patch("servicios.omr_service.es_plataforma_android", return_value=False):
                with patch("servicios.omr_service.subprocess.run", return_value=fake_res):
                    with self.assertRaises(ErrorOMR) as ctx:
                        convertir_a_musicxml(pdf_falso, carpeta_salida=tmpdir, ruta_audiveris=bin_falso)
            self.assertIn("Error fatal", str(ctx.exception))

    def test_convertir_falla_si_no_genera_musicxml(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_falso = os.path.join(tmpdir, "mi_obra.pdf")
            bin_falso = os.path.join(tmpdir, "Audiveris")
            salida_dir = os.path.join(tmpdir, "vacia")
            with open(pdf_falso, "wb") as f:
                f.write(b"%PDF-1.4")
            with open(bin_falso, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\n")

            fake_res = subprocess.CompletedProcess(["Audiveris"], 0, stdout="Done", stderr="")
            with patch("servicios.omr_service.es_plataforma_android", return_value=False):
                with patch("servicios.omr_service.subprocess.run", return_value=fake_res):
                    with self.assertRaises(ErrorOMR):
                        convertir_a_musicxml(pdf_falso, carpeta_salida=salida_dir, ruta_audiveris=bin_falso)

    def test_filtros_selector_oculta_pdf_si_omr_no_disponible(self):
        filtros_sin_omr, msg_sin = filtros_selector_partitura(permitir_omr=False)
        self.assertEqual(filtros_sin_omr, ["*.xml", "*.musicxml", "*.mxl"])
        self.assertNotIn("PDF", msg_sin)

        filtros_con_omr, msg_con = filtros_selector_partitura(permitir_omr=True)
        self.assertIn("*.pdf", filtros_con_omr)
        self.assertIn("*.png", filtros_con_omr)
        self.assertIn("PDF", msg_con)

    def test_filtros_sin_audiveris_admiten_pdf_digital(self):
        with patch("servicios.omr_service.es_plataforma_android", return_value=False):
            with patch("servicios.omr_service.buscar_binario_audiveris", return_value=None):
                filtros, mensaje = filtros_selector_partitura()
        self.assertIn("*.pdf", filtros)
        self.assertNotIn("*.png", filtros)
        self.assertIn("PDF digital", mensaje)

    def test_pdf_digital_sin_audiveris_usa_el_conversor_vectorial(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf = os.path.join(tmpdir, "obra.pdf")
            salida = os.path.join(tmpdir, "obra.musicxml")
            with open(pdf, "wb") as archivo:
                archivo.write(b"%PDF-1.4")
            with patch("servicios.omr_service.es_plataforma_android", return_value=False):
                with patch("servicios.omr_service.buscar_binario_audiveris", return_value=None):
                    with patch("servicios.omr_service.convertir_pdf_vectorial", return_value=salida) as vectorial:
                        self.assertEqual(convertir_a_musicxml(pdf, carpeta_salida=tmpdir), salida)
            vectorial.assert_called_once_with(pdf, salida)

    def test_android_rechaza_imagenes_y_permite_pdf_digital(self):
        from servicios.omr_vectorial import ErrorOMRVectorial

        with tempfile.TemporaryDirectory() as tmpdir:
            imagen = os.path.join(tmpdir, "escaneo.png")
            pdf = os.path.join(tmpdir, "digital.pdf")
            salida = os.path.join(tmpdir, "digital.musicxml")
            with open(imagen, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n")
            with open(pdf, "wb") as f:
                f.write(b"%PDF-1.4")

            with patch.dict(os.environ, {"ANDROID_ARGUMENT": "1"}, clear=False):
                with self.assertRaises(ErrorOMR) as ctx_img:
                    convertir_a_musicxml(imagen, carpeta_salida=tmpdir)
                self.assertIn("imágenes", str(ctx_img.exception).lower())

                with patch("servicios.omr_service.convertir_pdf_vectorial", return_value=salida) as vectorial:
                    self.assertEqual(convertir_a_musicxml(pdf, carpeta_salida=tmpdir), salida)
                vectorial.assert_called_once_with(pdf, salida)

                with patch(
                    "servicios.omr_service.convertir_pdf_vectorial",
                    side_effect=ErrorOMRVectorial("PDF escaneado."),
                ):
                    with self.assertRaises(ErrorOMR) as ctx_scan:
                        convertir_a_musicxml(pdf, carpeta_salida=tmpdir)
                self.assertIn("PDF digitales", str(ctx_scan.exception))

    def test_filtros_en_android_admiten_pdf_digital(self):
        with patch.dict(os.environ, {"ANDROID_ARGUMENT": "1"}, clear=False):
            filtros, mensaje = filtros_selector_partitura()
        self.assertIn("*.pdf", filtros)
        self.assertNotIn("*.png", filtros)
        self.assertIn("PDF digital", mensaje)

    def test_buscar_musicxml_generados_orden_natural_y_excluye_combinado(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for nombre in ("obra.mvt10.mxl", "obra.mvt2.mxl", "obra.mvt1.mxl", "obra.completo.mxl"):
                with open(os.path.join(tmpdir, nombre), "wb") as f:
                    f.write(b"PK\x03\x04")
            encontrados = [os.path.basename(r) for r in _buscar_musicxml_generados(tmpdir)]
            self.assertEqual(encontrados, ["obra.mvt1.mxl", "obra.mvt2.mxl", "obra.mvt10.mxl"])

    def test_convertir_concatena_multiples_movimientos_y_renumera_compases(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_falso = os.path.join(tmpdir, "mi_obra.pdf")
            bin_falso = os.path.join(tmpdir, "Audiveris")
            salida_dir = os.path.join(tmpdir, "salida")
            with open(pdf_falso, "wb") as f:
                f.write(b"%PDF-1.4")
            with open(bin_falso, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\n")

            def fake_run(comando, **_kwargs):
                os.makedirs(salida_dir, exist_ok=True)
                _crear_mxl_minimo(os.path.join(salida_dir, "mi_obra.mvt1.mxl"), [("1", "C"), ("2", "D")])
                _crear_mxl_minimo(os.path.join(salida_dir, "mi_obra.mvt2.mxl"), [("1", "E")])
                _crear_mxl_minimo(os.path.join(salida_dir, "mi_obra.mvt10.mxl"), [("1", "F")])
                return subprocess.CompletedProcess(comando, 0, stdout="OK", stderr="")

            with patch("servicios.omr_service.es_plataforma_android", return_value=False):
                with patch("servicios.omr_service.subprocess.run", side_effect=fake_run):
                    ruta_combinada = convertir_a_musicxml(
                        pdf_falso,
                        carpeta_salida=salida_dir,
                        ruta_audiveris=bin_falso,
                    )
                    # Re-ejecutar no debe duplicar sobre el .completo.mxl previo
                    ruta_combinada = convertir_a_musicxml(
                        pdf_falso,
                        carpeta_salida=salida_dir,
                        ruta_audiveris=bin_falso,
                    )

            self.assertTrue(ruta_combinada.endswith("mi_obra.completo.mxl"))
            with zipfile.ZipFile(ruta_combinada, "r") as zf:
                raiz = ET.fromstring(zf.read("mi_obra.completo.xml"))
            numeros = [m.attrib["number"] for m in raiz.findall("./part[@id='P1']/measure")]
            self.assertEqual(numeros, ["1", "2", "3", "4"])

            notas = cargar_partitura(ruta_combinada)
            self.assertEqual([n["nombre"] for n in notas], ["C4", "D4", "E4", "F4"])


if __name__ == "__main__":
    unittest.main()
