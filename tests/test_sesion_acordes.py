"""Pruebas de evaluación de acordes polifónicos y octavas simultáneas en SesionDePractica."""

import unittest

from nucleo.eventos import EventoInterpretacion, TipoEvento
from nucleo.musica import midi_a_frecuencia
from nucleo.sesion import (
    ConfiguracionSesion,
    EstadoNota,
    ModoPractica,
    NotaEsperada,
    SesionDePractica,
)


class TestSesionAcordes(unittest.TestCase):
    def test_octava_simultanea_evalua_nota_mas_alta(self):
        # E2 (40) + E3 (52) -> principal es E3 (52)
        nota_octava = NotaEsperada(
            indice=0, inicio_s=0.0, duracion_s=0.5, midi=52.0,
            alturas_midi=(40.0, 52.0), nombre="E3"
        )
        self.assertTrue(nota_octava.es_octava_simultanea)
        self.assertFalse(nota_octava.es_acorde_polifonico)

        sesion = SesionDePractica(
            [nota_octava], ConfiguracionSesion(modo=ModoPractica.ESPERAR_NOTA)
        )
        sesion.iniciar(0.0)

        # Tocar la nota incorrecta (F3) debe dar error
        ev_mal = EventoInterpretacion(
            tipo=TipoEvento.NOTA, t=0.1, frecuencia_hz=midi_a_frecuencia(53), confianza=0.98
        )
        cambios = sesion.procesar(ev_mal)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.NOTA_INCORRECTA)
        self.assertEqual(sesion.indice_actual, 0)

        # Tocar E3 (la más alta de la octava) debe marcarla como correcta
        ev_bien = EventoInterpretacion(
            tipo=TipoEvento.NOTA, t=0.3, frecuencia_hz=midi_a_frecuencia(52), confianza=0.98
        )
        cambios = sesion.procesar(ev_bien)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.CORRECTA)
        self.assertEqual(sesion.indice_actual, 1)

    def test_acorde_polifonico_esperar_nota(self):
        # G3 (55) + B3 (59) + E4 (64)
        acorde = NotaEsperada(
            indice=0, inicio_s=0.0, duracion_s=0.5, midi=64.0,
            alturas_midi=(55.0, 59.0, 64.0), nombre="E4"
        )
        self.assertFalse(acorde.es_octava_simultanea)
        self.assertTrue(acorde.es_acorde_polifonico)

        sesion = SesionDePractica(
            [acorde], ConfiguracionSesion(modo=ModoPractica.ESPERAR_NOTA, evaluar_acordes=True)
        )
        sesion.iniciar(0.0)

        # Acorde equivocado (Gm en vez de Em: Bb3=58 en vez de B3=59)
        ev_mal = EventoInterpretacion(
            tipo=TipoEvento.BAJA_CONFIANZA, t=0.1, confianza=0.4,
            alturas_detectadas=(55, 58, 64),
        )
        cambios = sesion.procesar(ev_mal)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.NOTA_INCORRECTA)
        self.assertEqual(sesion.indice_actual, 0)

        # Acorde correcto (incluso si YIN reportó BAJA_CONFIANZA, NumPy detectó las 3 notas)
        ev_bien = EventoInterpretacion(
            tipo=TipoEvento.BAJA_CONFIANZA, t=0.4, confianza=0.4,
            alturas_detectadas=(55, 59, 64),
        )
        cambios = sesion.procesar(ev_bien)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.CORRECTA)
        self.assertEqual(sesion.indice_actual, 1)

    def test_acorde_polifonico_seguir_tempo(self):
        acorde = NotaEsperada(
            indice=0, inicio_s=0.5, duracion_s=0.5, midi=64.0,
            alturas_midi=(55.0, 59.0, 64.0), nombre="E4"
        )
        sesion = SesionDePractica(
            [acorde], ConfiguracionSesion(modo=ModoPractica.SEGUIR_TEMPO, evaluar_acordes=True)
        )
        sesion.iniciar(0.0)

        ev_bien = EventoInterpretacion(
            tipo=TipoEvento.INESTABLE, t=0.52, confianza=0.5,
            alturas_detectadas=(55, 59, 64),
        )
        cambios = sesion.procesar(ev_bien)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.CORRECTA)
        self.assertEqual(sesion.resumen()["evaluables"], 1)
        self.assertEqual(sesion.resumen()["aciertos"], 1)

    def test_acorde_polifonico_combina_yin_y_alturas_detectadas(self):
        acorde = NotaEsperada(
            indice=0, inicio_s=0.0, duracion_s=0.5, midi=64.0,
            alturas_midi=(55.0, 64.0), nombre="E4"
        )
        sesion = SesionDePractica(
            [acorde], ConfiguracionSesion(modo=ModoPractica.ESPERAR_NOTA, evaluar_acordes=True)
        )
        sesion.iniciar(0.0)
        # YIN detecta E4 (64) con confianza y el detector polifónico aporta G3 (55)
        ev = EventoInterpretacion(
            tipo=TipoEvento.NOTA, t=0.1, frecuencia_hz=midi_a_frecuencia(64),
            confianza=0.98, alturas_detectadas=(55,)
        )
        cambios = sesion.procesar(ev)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.CORRECTA)

    def test_acorde_evalua_solo_melodia_por_defecto(self):
        # Por defecto (evaluar_acordes=False) solo se exige la nota principal (E4=64)
        acorde = NotaEsperada(
            indice=0, inicio_s=0.0, duracion_s=0.5, midi=64.0,
            alturas_midi=(55.0, 59.0, 64.0), nombre="E4"
        )
        sesion = SesionDePractica(
            [acorde], ConfiguracionSesion(modo=ModoPractica.ESPERAR_NOTA)
        )
        sesion.iniciar(0.0)
        ev = EventoInterpretacion(
            tipo=TipoEvento.NOTA, t=0.1, frecuencia_hz=midi_a_frecuencia(64), confianza=0.98
        )
        cambios = sesion.procesar(ev)
        self.assertEqual(len(cambios), 1)
        self.assertEqual(cambios[0].resultado.estado, EstadoNota.CORRECTA)
        self.assertEqual(sesion.indice_actual, 1)


if __name__ == "__main__":
    unittest.main()
