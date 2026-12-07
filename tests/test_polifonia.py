"""Pruebas para el estimador espectral polifónico en NumPy puro."""

import time
import unittest

import numpy as np

from audio.analizador import Analizador
from audio.estimador_polifonico import EstimadorPolifonico
from audio.estimador_yin import EstimadorYin
from nucleo.eventos import TipoEvento
from nucleo.instrumentos import PIANO
from nucleo.musica import frecuencia_a_midi, midi_a_frecuencia


def _sintetizar_nota(midi: int, fs: float, duracion_s: float, armonicos: int = 5) -> np.ndarray:
    t = np.arange(int(round(fs * duracion_s)), dtype=np.float64) / fs
    f0 = midi_a_frecuencia(midi)
    senal = np.zeros_like(t)
    for h in range(1, armonicos + 1):
        if f0 * h < fs * 0.45:
            senal += (1.0 / h) * np.sin(2.0 * np.pi * (f0 * h) * t)
    return senal


def _sintetizar_acorde(midis, fs: float = 44100.0, duracion_s: float = 0.12) -> np.ndarray:
    total = np.zeros(int(round(fs * duracion_s)), dtype=np.float64)
    for m in midis:
        total += _sintetizar_nota(m, fs, duracion_s)
    pico = float(np.max(np.abs(total)))
    return total / pico if pico > 0 else total


class TestEstimadorPolifonico(unittest.TestCase):
    def setUp(self):
        self.fs = 44100.0
        self.trama_n = 4096
        self.estimador = EstimadorPolifonico(
            self.fs, midi_min=36, midi_max=96, longitud_ventana=self.trama_n
        )

    def test_nota_unica_con_armonicos_no_duplica_octavas(self):
        audio = _sintetizar_acorde([64], self.fs, 0.12)[: self.trama_n]
        res = self.estimador.estimar(audio)
        self.assertEqual(res.midis, (64,))

    def test_nota_con_fundamental_atenuada_y_armonicos_altos_fuertes(self):
        est_piano = EstimadorPolifonico(
            self.fs, midi_min=21, midi_max=108, longitud_ventana=self.trama_n
        )
        t = np.arange(self.trama_n, dtype=np.float64) / self.fs
        pesos = {1: 0.06, 2: 0.25, 3: 1.0, 4: 0.80, 5: 0.50, 6: 0.20, 7: 0.45, 11: 0.35}
        for midi in (52, 64):  # Mi3 y Mi4
            f0 = midi_a_frecuencia(midi)
            audio = sum(w * np.sin(2.0 * np.pi * (f0 * h) * t) for h, w in pesos.items())
            res = est_piano.estimar(audio)
            self.assertEqual(res.midis, (midi,))

    def test_acorde_dance_of_the_sugar_plum_fairy(self):
        # G3 (55), B3 (59), E4 (64)
        audio = _sintetizar_acorde([55, 59, 64], self.fs, 0.12)[: self.trama_n]
        res = self.estimador.estimar(audio)
        self.assertEqual(res.midis, (55, 59, 64))

        # A3 (57), C4 (60), F#4 (66)
        audio2 = _sintetizar_acorde([57, 60, 66], self.fs, 0.12)[: self.trama_n]
        res2 = self.estimador.estimar(audio2)
        self.assertEqual(res2.midis, (57, 60, 66))

    def test_acorde_cuatriada_septima_mayor(self):
        # C4 (60), E4 (64), G4 (67), B4 (71)
        audio = _sintetizar_acorde([60, 64, 67, 71], self.fs, 0.12)[: self.trama_n]
        res = self.estimador.estimar(audio)
        self.assertEqual(res.midis, (60, 64, 67, 71))

    def test_silencio_devuelve_vacio(self):
        silencio = np.zeros(self.trama_n, dtype=np.float64)
        res = self.estimador.estimar(silencio)
        self.assertEqual(res.midis, ())

    def test_velocidad_estimacion(self):
        audio = _sintetizar_acorde([55, 59, 64], self.fs, 0.12)[: self.trama_n]
        inicio = time.perf_counter()
        for _ in range(20):
            self.estimador.estimar(audio)
        promedio_ms = ((time.perf_counter() - inicio) / 20.0) * 1000.0
        self.assertLess(promedio_ms, 15.0, f"Demasiado lento: {promedio_ms:.2f} ms")

    def test_analizador_adjunta_alturas_polifonicas_en_ataque(self):
        silencio = np.zeros(int(self.fs * 0.10), dtype=np.float64)
        acorde = _sintetizar_acorde([55, 59, 64], self.fs, 0.30) * 0.4
        senal = np.concatenate([silencio, acorde])
        analizador = Analizador(self.fs, PIANO)
        eventos = analizador.analizar_senal(senal)
        ataques = [
            e for e in eventos
            if e.tipo in (TipoEvento.NOTA, TipoEvento.BAJA_CONFIANZA, TipoEvento.INESTABLE)
        ]
        self.assertTrue(ataques, "Debe emitir al menos un evento de ataque")
        self.assertIn((55, 59, 64), [e.alturas_detectadas for e in ataques])

    def test_yin_recupera_si3_con_quinto_armonico_fuerte_sin_afectar_agudas(self):
        yin = EstimadorYin(self.fs, 70.0, 2000.0, umbral=0.30)
        t = np.arange(yin.longitud_trama, dtype=np.float64) / self.fs
        f_b3 = midi_a_frecuencia(59)
        sig_b3 = (
            0.25 * np.sin(2.0 * np.pi * f_b3 * t)
            + 0.20 * np.sin(2.0 * np.pi * 2.0 * f_b3 * t)
            + 0.15 * np.sin(2.0 * np.pi * 3.0 * f_b3 * t)
            + 1.00 * np.sin(2.0 * np.pi * 5.0 * f_b3 * t)
        )
        res_b3 = yin.estimar(sig_b3)
        self.assertEqual(round(frecuencia_a_midi(res_b3.frecuencia_hz)), 59)

        # Un Re#6 (87) real no debe bajar a un subarmónico
        f_ds6 = midi_a_frecuencia(87)
        sig_ds6 = np.sin(2.0 * np.pi * f_ds6 * t) + 0.4 * np.sin(2.0 * np.pi * 2.0 * f_ds6 * t)
        res_ds6 = yin.estimar(sig_ds6)
        self.assertEqual(round(frecuencia_a_midi(res_ds6.frecuencia_hz)), 87)


if __name__ == "__main__":
    unittest.main()
