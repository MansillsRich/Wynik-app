import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from servicios.omr_service import (
    ErrorOMR,
    buscar_binario_audiveris,
    convertir_a_musicxml,
    es_archivo_omr,
    es_plataforma_android,
    filtros_selector_partitura,
    omr_disponible,
    omr_soportado_en_plataforma,
)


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


if __name__ == "__main__":
    unittest.main()
