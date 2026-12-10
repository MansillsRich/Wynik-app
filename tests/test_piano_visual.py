"""Geometría del piano y sincronización con el reloj real del controlador."""

import sys
import unittest
from importlib import import_module
from unittest.mock import patch

from audio.captura import CapturaManual
from nucleo.instrumentos import PIANO
from nucleo.sesion import ModoPractica, NotaEsperada
from servicios.practica_service import ControladorPractica, OpcionesPractica
from tests.test_seleccion_parte import _cargar_wynik_app_headless


class TestPianoVisual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.App, stubs = _cargar_wynik_app_headless()
        with patch.dict(sys.modules, stubs):
            cls.piano = import_module("vistas.piano")

    def test_aprovecha_el_ancho_y_respeta_los_bordes_de_rango(self):
        for ancho in (120, 320, 520, 920, 1480):
            for rango in ((48, 71), (21, 108), (61, 70), (61, 61)):
                with self.subTest(ancho=ancho, rango=rango):
                    g = self.piano.GeometriaPiano(ancho, 200, rango)
                    self.assertEqual(set(g.teclas), set(range(rango[0], rango[1] + 1)))
                    self.assertAlmostEqual(min(t.x for t in g.teclas.values()), g.x)
                    self.assertAlmostEqual(max(t.x + t.ancho for t in g.teclas.values()), ancho - g.x)
                    self.assertGreater(g.alto_cascada, g.alto_tecla)

    def test_la_geometria_es_compartida_por_blancas_negras_y_octavas(self):
        for ancho in (320, 1040):
            g = self.piano.GeometriaPiano(ancho, 215, (48, 83))
            blanca, negra = g.teclas[60], g.teclas[61]
            self.assertAlmostEqual(negra.ancho / blanca.ancho, 0.62)
            self.assertAlmostEqual(g.caja_tecla(negra)[3] / g.caja_tecla(blanca)[3], 0.60)
            self.assertAlmostEqual(negra.centro, blanca.x + blanca.ancho)
            self.assertAlmostEqual(g.teclas[72].centro - blanca.centro, 7 * blanca.ancho)
            acorde = self.piano.NotaCascada(0, 1.6, 0.075, (60, 61, 72))
            for midi in acorde.midis:
                tecla = g.teclas[midi]
                x, y, w, h = g.caja_nota(tecla, acorde, 1.6)
                self.assertAlmostEqual(x + w / 2, tecla.centro)
                self.assertAlmostEqual(y, g.base)
                self.assertAlmostEqual(h, 0.075 * g.velocidad)
                self.assertLess(w, tecla.ancho)

    def test_el_panel_minimo_conserva_la_cascada_sin_salir_del_contenedor(self):
        g = self.piano.GeometriaPiano(130, 75, (48, 83))
        self.assertGreater(g.alto_cascada, g.alto_tecla)
        self.assertAlmostEqual(g.base + g.alto_cascada, 75 - g.y)
        self.assertLess(g.teclas[61].ancho, g.teclas[60].ancho)

    def test_sostenida_cruza_la_linea_hasta_que_se_cumple_su_duracion(self):
        g = self.piano.GeometriaPiano(520, 270, (60, 71))
        nota = self.piano.NotaCascada(0, 1, 2.5, (61,))
        tecla = g.teclas[61]
        _, antes, _, h = g.caja_nota(tecla, nota, 0.5)
        _, despues, _, _ = g.caja_nota(tecla, nota, 1.07)
        _, final, _, _ = g.caja_nota(tecla, nota, 3.5)
        self.assertAlmostEqual(antes - despues, 0.57 * g.velocidad)
        self.assertAlmostEqual(final + h, g.base)
        self.assertGreater(despues + h, g.base)

    def test_horizonte_conserva_sostenidas_entre_miles_de_ataques(self):
        notas = [NotaEsperada(0, 0.0, 8.5, 60)]
        notas.extend(NotaEsperada(i, i / 20, 0.04, 61, (61, 65, 72)) for i in range(1, 4000))
        pista = self.piano.PistaPiano(notas)
        visibles = list(pista.en_ventana(8, 8.11))
        self.assertEqual([n.indice for n in visibles], [0, 160, 161, 162])
        self.assertEqual(visibles[-1].midis, (61, 65, 72))
        self.assertNotIn(0, [n.indice for n in pista.en_ventana(8.5, 8.6)])

    def test_reloj_cuenta_pausa_reanudacion_tempo_y_alineacion(self):
        ahora = [20.0]
        reloj = lambda: ahora[0]
        notas = [{"inicio_s": 1.0, "duracion_s": 0.35, "midi": 60, "nombre": "C4"},
                 {"inicio_s": 2.0, "duracion_s": 0.06, "midi": 61, "nombre": "C#4"}]
        opciones = OpcionesPractica(perfil=PIANO, modo=ModoPractica.SEGUIR_TEMPO, factor_tempo=2,
                                   pulsos_cuenta=1, segundos_por_pulso=0.5, calibrar=False)
        captura = CapturaManual(48000, reloj=reloj)
        ctrl = ControladorPractica(notas, opciones, fabrica_captura=lambda: captura,
                                   reloj=reloj, usar_hilo=False)
        self.addCleanup(ctrl.detener)
        app = self.App()
        app.controlador = ctrl
        ctrl.iniciar()
        self.assertIsNone(app._reloj_visual_piano())
        ahora[0] = 20.5
        ctrl.actualizar()
        self.assertAlmostEqual(app._reloj_visual_piano(), 0)
        ctrl.sesion.desfase_s = 0.125
        ahora[0] = ctrl.sesion.inicio_esperado(0)
        self.assertAlmostEqual(app._reloj_visual_piano(), 0.5)
        ctrl.pausar()
        ahora[0] += 3
        self.assertAlmostEqual(app._reloj_visual_piano(), 0.5)
        ctrl.reanudar()
        self.assertIsNone(app._reloj_visual_piano())
        ahora[0] += 0.5
        ctrl.actualizar()
        self.assertAlmostEqual(app._reloj_visual_piano(), 0.5)
        ahora[0] = ctrl.sesion.inicio_esperado(1)
        ctrl.actualizar()
        self.assertEqual(ctrl.indice_actual, 1)
        self.assertAlmostEqual(app._reloj_visual_piano(), 1)
        ctrl.detener()
        self.assertIsNone(app._reloj_visual_piano())
