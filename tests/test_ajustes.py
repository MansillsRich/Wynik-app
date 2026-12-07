import sys
import unittest
from pathlib import Path

# Permitir ejecución directa del archivo de test
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audio.captura import CapturaManual
from servicios.ajustes_service import AjustesPractica, perfil_ruido_manual
from servicios.practica_service import CALIBRANDO, CUENTA, ControladorPractica, OpcionesPractica


class TestAjustes(unittest.TestCase):
    def test_valores_por_defecto(self):
        ajustes = AjustesPractica()
        self.assertEqual(ajustes.instrumento, "piano")
        self.assertEqual(ajustes.la4, 440.0)
        self.assertEqual(ajustes.modo, "seguir_tempo")
        self.assertFalse(ajustes.vista_simple)
        self.assertFalse(ajustes.sensibilidad_manual)
        self.assertEqual(ajustes.sensibilidad_microfono, 50)
        self.assertTrue(ajustes.mostrar_bienvenida)
        self.assertTrue(ajustes.mostrar_ayuda_importacion)

    def test_sensibilidad_rango_y_perfil_manual(self):
        bajo = AjustesPractica(sensibilidad_manual=True, sensibilidad_microfono=-15).corregidos()
        alto = AjustesPractica(sensibilidad_manual=True, sensibilidad_microfono=200).corregidos()
        self.assertTrue(bajo.sensibilidad_manual)
        self.assertEqual(bajo.sensibilidad_microfono, 0)
        self.assertEqual(alto.sensibilidad_microfono, 100)

        p0 = perfil_ruido_manual(0)
        p50 = perfil_ruido_manual(50)
        p100 = perfil_ruido_manual(100)
        self.assertEqual(p0.umbral_minimo_dbfs, -25.0)
        self.assertEqual(p50.umbral_minimo_dbfs, -50.0)
        self.assertEqual(p100.umbral_minimo_dbfs, -75.0)
        self.assertLess(p100.umbral_silencio_dbfs, p100.umbral_minimo_dbfs)

    def test_practica_con_sensibilidad_manual_omite_calibracion(self):
        notas = [{"indice": 0, "inicio_s": 0.0, "duracion_s": 0.5, "midi": 64.0, "nombre": "E4"}]
        ctrl = ControladorPractica(
            notas,
            OpcionesPractica(calibrar=True, pulsos_cuenta=2, sensibilidad_manual=True, sensibilidad_microfono=70),
            fabrica_captura=lambda: CapturaManual(44100.0),
            usar_hilo=False,
        )
        try:
            ctrl.iniciar()
            self.assertNotEqual(ctrl.estado, CALIBRANDO)
            self.assertEqual(ctrl.estado, CUENTA)
            self.assertEqual(ctrl.motor.ruido.umbral_minimo_dbfs, -60.0)
        finally:
            ctrl.detener()

    def test_correccion_valores_fuera_de_rango(self):
        ajustes = AjustesPractica(
            instrumento="trompeta_inexistente",
            la4=600.0,
            factor_tempo=3.5,
            tolerancia_ms=999,
        )
        corregidos = ajustes.corregidos()
        self.assertEqual(corregidos.instrumento, "piano")
        self.assertEqual(corregidos.la4, 450.0)  # maximo 450
        self.assertEqual(corregidos.factor_tempo, 1.5)  # maximo 1.5
        self.assertEqual(corregidos.tolerancia_ms, 150)  # valor por defecto si invalido

    def test_persistencia_mostrar_bienvenida_y_mensaje(self):
        import tempfile
        from unittest import mock
        from servicios.ajustes_service import cargar_ajustes, guardar_ajustes

        dialogs_src = (Path(__file__).resolve().parent.parent / "vistas" / "dialogs.py").read_text(encoding="utf-8")
        self.assertIn("wynikapp@gmail.com", dialogs_src)
        self.assertIn("https://github.com/MansillsRich/Wynik-app", dialogs_src)
        self.assertIn("MENSAJE_AYUDA_IMPORTACION", dialogs_src)
        self.assertIn("No volver a mostrar", dialogs_src)
        self.assertIn("Entiendo", dialogs_src)

        with tempfile.TemporaryDirectory() as tmp:
            ruta_ajustes = str(Path(tmp) / "ajustes_wynik.json")
            with mock.patch("servicios.ajustes_service.ARCHIVO_AJUSTES", ruta_ajustes):
                guardar_ajustes(AjustesPractica(mostrar_bienvenida=False, mostrar_ayuda_importacion=False))
                leidos = cargar_ajustes()
                self.assertFalse(leidos.mostrar_bienvenida)
                self.assertFalse(leidos.mostrar_ayuda_importacion)


if __name__ == "__main__":
    unittest.main()
