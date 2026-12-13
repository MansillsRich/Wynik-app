"""Señales sintéticas y ciclo de vida del lector de audio del afinador."""

import threading
import time
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import numpy as np

from audio.afinador import ConfiguracionAfinador, ControladorAfinador, MedicionAfinador, nota_detectada
from audio.captura import BloqueAudio, CapturaManual, CapturaSounddevice, MicrofonoNoDisponibleError
from audio.salida import MezcladorSalida


class SenalDePrueba:
    def __init__(self, sr=48000, **opciones):
        self.config = ConfiguracionAfinador(**opciones)
        self.medicion = MedicionAfinador(sr, self.config)
        self.sr = sr
        self.indice = 0

    def tocar(self, frecuencia, duracion=0.4, armonicos=(0.3,)):
        lecturas = []
        for _ in range(round(duracion * self.sr / 1024)):
            t = (self.indice + np.arange(1024)) / self.sr
            muestras = sum(a * np.sin(2 * np.pi * n * frecuencia * t)
                           for n, a in enumerate(armonicos, 1))
            lectura = self.bloque(muestras)
            if lectura is not None:
                lecturas.append(lectura)
        return lecturas

    def bloque(self, muestras, estado=""):
        bloque = BloqueAudio(muestras, self.indice, self.indice / self.sr, estado)
        self.indice += len(muestras)
        return self.medicion.procesar(bloque)


class TestMedicionAfinador(unittest.TestCase):
    def comprobar_afinacion(self, afinacion, frecuencias, sr=48000):
        for cuerda, frecuencia in enumerate(frecuencias, 1):
            with self.subTest(cuerda=cuerda, frecuencia=frecuencia):
                senal = SenalDePrueba(sr=sr, afinacion=afinacion)
                self.assertAlmostEqual(senal.config.frecuencias[cuerda - 1], frecuencia, places=2)
                lecturas = senal.tocar(frecuencia)
                self.assertEqual(lecturas[0].estado, "escuchando")
                self.assertEqual(lecturas[-1].cuerda, cuerda)
                self.assertEqual(lecturas[-1].estado, "afinada")
                self.assertAlmostEqual(lecturas[-1].desviacion, 0, delta=0.3)

    def test_seis_cuerdas_estandar(self):
        self.comprobar_afinacion("estandar", (329.63, 246.94, 196, 146.83, 110, 82.41))

    def test_drop_d_a_44100(self):
        self.comprobar_afinacion("re_grave", (329.63, 246.94, 196, 146.83, 110, 73.42), sr=44100)

    def test_medio_tono_abajo(self):
        self.comprobar_afinacion("medio_tono_abajo", (311.13, 233.08, 185, 138.59, 103.83, 77.78))

    def test_re_abierta(self):
        self.comprobar_afinacion("re_abierta", (293.66, 220, 185, 146.83, 110, 73.42))

    def test_desviacion_en_ambas_direcciones_y_fuera_de_la_escala(self):
        for diferencia, estado in ((-65, "grave"), (21, "aguda"), (2.5, "afinada"),
                                   (7.5, "afinada"), (-8.5, "grave")):
            with self.subTest(diferencia=diferencia):
                senal = SenalDePrueba()
                lectura = senal.tocar(110 * 2 ** (diferencia / 1200))[-1]
                self.assertAlmostEqual(lectura.desviacion, diferencia, delta=0.3)
                self.assertEqual(lectura.estado, estado)

    def test_histeresis_mantiene_afinada_ante_pequena_variacion(self):
        sr = 48000
        # Transición continua de fase desde 0 cents hasta +9 cents (dentro de TOLERANCIA_MANTENER_CENTS=10).
        t1 = np.arange(int(0.5 * sr)) / sr
        f1 = np.full_like(t1, 110.0)
        t2 = np.arange(int(0.4 * sr)) / sr
        f2 = 110.0 * 2 ** (np.linspace(0.0, 9.0, len(t2)) / 1200.0)
        frec = np.concatenate((f1, f2))
        fase = 2 * np.pi * np.cumsum(frec) / sr
        muestras = (0.3 * np.sin(fase)).astype(np.float32)
        lecturas = self._procesar_senal(muestras, sr=sr, cuerda_manual=5)
        self.assertEqual(lecturas[-1].estado, "afinada")

    def test_confirma_varias_mediciones_antes_de_marcar_afinada(self):
        lecturas = SenalDePrueba(cuerda_manual=5).tocar(110)
        mediciones = [lectura for lectura in lecturas if lectura.desviacion is not None]
        self.assertEqual([x.estado for x in mediciones[:3]], ["escuchando", "escuchando", "afinada"])

    def test_silencio_senal_debil_ruido_y_muestras_invalidas(self):
        senal = SenalDePrueba(umbral_dbfs=-40)
        self.assertEqual(senal.tocar(110)[-1].estado, "afinada")
        silencio = senal.bloque(np.zeros(1024))
        self.assertEqual(silencio.estado, "esperando")
        self.assertIsNone(silencio.desviacion)
        self.assertEqual(senal.tocar(110, armonicos=(0.005,))[-1].estado, "insuficiente")
        rng = np.random.default_rng(21)
        lectura = None
        for _ in range(15):
            lectura = senal.bloque(rng.normal(0, 0.15, 1024)) or lectura
        self.assertEqual(lectura.estado, "insuficiente")
        self.assertIsNone(senal.bloque(np.full(1024, np.nan)).frecuencia)

    def test_fundamental_con_segundo_y_quinto_armonico_dominantes(self):
        for frecuencia, cuerda, armonicos in ((82.4069, 6, (0.04, 0.6, 0.11)),
                                              (246.9417, 2, (0.08, 0.0, 0.0, 0.0, 0.55))):
            with self.subTest(cuerda=cuerda):
                lectura = SenalDePrueba().tocar(frecuencia, armonicos=armonicos)[-1]
                self.assertEqual(lectura.cuerda, cuerda)
                self.assertAlmostEqual(lectura.frecuencia, frecuencia, delta=0.2)

    def test_la4_y_grafia_de_la_nota_detectada(self):
        senal = SenalDePrueba(la4=432, afinacion="medio_tono_abajo", sr=32000)
        frecuencia = 108 * 2 ** (-1 / 12)
        lectura = senal.tocar(frecuencia)[-1]
        self.assertEqual(lectura.estado, "afinada")
        self.assertEqual(nota_detectada(lectura.frecuencia, senal.config).nombre, "A♭2")
        self.assertEqual(senal.config.notas[4].nombre, "A♭2")

    def test_no_confunde_un_tono_agudo_fuera_de_rango_con_una_octava_inferior(self):
        lectura = SenalDePrueba().tocar(659.2551)[-1]
        self.assertEqual(lectura.estado, "insuficiente")
        self.assertIsNone(lectura.frecuencia)

    def test_automatico_con_histeresis_y_cambio_sostenido(self):
        senal = SenalDePrueba()
        self.assertEqual(senal.tocar(110)[-1].cuerda, 5)
        # A2 y D3 están separados 500 cents. Un pequeño cruce del punto medio
        # conserva la cuerda anterior hasta que la diferencia sea clara.
        self.assertEqual(senal.tocar(110 * 2 ** (256 / 1200))[-1].cuerda, 5)
        self.assertEqual(senal.tocar(146.8324)[-1].cuerda, 4)

    def test_manual_conserva_el_objetivo_aunque_suene_otra_cuerda(self):
        senal = SenalDePrueba(cuerda_manual=6)
        lectura = senal.tocar(329.6276)[-1]
        self.assertEqual(lectura.cuerda, 6)
        self.assertEqual(nota_detectada(lectura.frecuencia, senal.config).nombre, "E4")
        self.assertAlmostEqual(lectura.desviacion, 2400, delta=0.3)

    def test_salto_de_muestras_y_desborde_descartan_lectura_anterior(self):
        senal = SenalDePrueba()
        lectura = senal.tocar(110)[-1]
        self.assertEqual(lectura.estado, "afinada")
        senal.indice += 4000
        lectura = senal.bloque(np.ones(1024) * 0.1 + np.linspace(-0.1, 0.1, 1024))
        self.assertIsNone(lectura.desviacion)
        senal.tocar(110)
        lectura = senal.bloque(np.sin(np.arange(1024)), estado="input overflow")
        self.assertEqual(lectura.estado, "insuficiente")
        self.assertIsNone(lectura.desviacion)

    def _procesar_senal(self, muestras, sr=48000, **opciones):
        senal = SenalDePrueba(sr=sr, **opciones)
        lecturas = []
        for inicio in range(0, len(muestras) - 1024 + 1, 1024):
            lectura = senal.bloque(muestras[inicio:inicio + 1024])
            if lectura is not None:
                lecturas.append(lectura)
        return lecturas

    def test_graves_con_fundamental_atenuada_12db_no_saltan_a_armonicos(self):
        # Fundamental −12 dB (amplitud ≈ 0,25) frente al 2.º y 3.º armónico dominantes.
        armonicos = (10 ** (-12 / 20), 1.0, 0.9, 0.4, 0.2)
        for cuerda, frecuencia in ((6, 82.4069), (5, 110.0)):
            with self.subTest(cuerda=cuerda):
                lecturas = SenalDePrueba().tocar(frecuencia, duracion=0.8, armonicos=armonicos)
                con_cuerda = [l for l in lecturas if l.cuerda is not None]
                self.assertTrue(con_cuerda)
                self.assertTrue(all(l.cuerda == cuerda for l in con_cuerda))
                self.assertEqual(con_cuerda[-1].estado, "afinada")
                self.assertAlmostEqual(con_cuerda[-1].desviacion, 0.0, delta=1.5)

    def test_ruido_ambiente_moderado_snr_15_20_db_no_cae_a_insuficiente(self):
        sr = 48000
        rng = np.random.default_rng(42)
        t = np.arange(int(1.2 * sr)) / sr
        for cuerda, frecuencia in ((6, 82.4069), (3, 195.9977), (1, 329.6276)):
            with self.subTest(cuerda=cuerda):
                pura = (0.25 * np.sin(2 * np.pi * frecuencia * t)
                        + 0.18 * np.sin(2 * np.pi * 2 * frecuencia * t)
                        + 0.10 * np.sin(2 * np.pi * 3 * frecuencia * t))
                potencia = float(np.mean(pura ** 2))
                ruido = rng.normal(0.0, np.sqrt(potencia / 10 ** (16 / 10)), len(t))
                zumbido = 0.015 * np.sin(2 * np.pi * 50.0 * t)
                lecturas = self._procesar_senal((pura + ruido + zumbido).astype(np.float32), sr=sr)
                estables = lecturas[len(lecturas) // 4:]
                self.assertTrue(estables)
                self.assertFalse(any(l.estado == "insuficiente" for l in estables))
                self.assertTrue(all(l.cuerda == cuerda for l in estables))
                self.assertAlmostEqual(estables[-1].desviacion, 0.0, delta=3.0)

    def test_ataque_y_decaimiento_natural_adsr_estable_sin_parpadeo(self):
        sr = 48000
        rng = np.random.default_rng(13)
        t = np.arange(int(1.6 * sr)) / sr
        f0 = 195.9977  # 3.ª cuerda G3
        x = np.zeros_like(t)
        for n, amp in ((1, 0.4), (2, 1.0), (3, 0.7), (4, 0.35)):
            x += amp * np.exp(-t * (0.9 + 0.3 * n)) * np.sin(2 * np.pi * n * f0 * t)
        x *= np.minimum(1.0, t / 0.004)
        x += rng.normal(0.0, 1.0, len(t)) * np.exp(-t / 0.02) * 0.5  # transiente de púa
        x = (0.3 * x / np.max(np.abs(x))).astype(np.float32)

        lecturas = self._procesar_senal(x, sr=sr)
        inicio = next(i for i, l in enumerate(lecturas) if l.cuerda is not None)
        tras_enganche = lecturas[inicio:]
        self.assertTrue(all(l.cuerda == 3 for l in tras_enganche))
        self.assertFalse(any(l.estado == "insuficiente" for l in tras_enganche))
        self.assertTrue(any(l.estado == "afinada" for l in tras_enganche))

    def test_manual_bloqueado_desafinada_200_cents_sin_salto_de_octava(self):
        armonicos = (10 ** (-12 / 20), 1.0, 0.8, 0.3)
        for cuerda, f0 in ((6, 82.4069), (5, 110.0), (3, 195.9977)):
            for desvio, estado in ((-200.0, "grave"), (200.0, "aguda")):
                with self.subTest(cuerda=cuerda, desvio=desvio):
                    f = f0 * 2 ** (desvio / 1200)
                    lecturas = SenalDePrueba(cuerda_manual=cuerda).tocar(
                        f, duracion=0.6, armonicos=armonicos)
                    self.assertEqual(lecturas[-1].cuerda, cuerda)
                    self.assertEqual(lecturas[-1].estado, estado)
                    self.assertAlmostEqual(lecturas[-1].desviacion, desvio, delta=3.0)

    def test_hold_breve_resiste_microcaida_y_bloque_ruidoso(self):
        senal = SenalDePrueba()
        self.assertEqual(senal.tocar(110.0, duracion=0.5)[-1].estado, "afinada")
        rng = np.random.default_rng(99)
        # Un par de bloques ruidosos (< 300 ms) mantienen la última lectura válida.
        for _ in range(3):
            lectura = senal.bloque(rng.normal(0.0, 0.15, 1024))
        self.assertIsNotNone(lectura)
        self.assertEqual(lectura.cuerda, 5)
        self.assertEqual(lectura.estado, "afinada")


class TestControladorAfinador(unittest.TestCase):
    def setUp(self):
        self.captura = CapturaManual(48000)
        self.captura.abrir()
        self.addCleanup(self.captura.cerrar)
        self.config = ConfiguracionAfinador()

    def _esperar_estado(self, controlador, estado):
        limite = time.monotonic() + 2.0
        while controlador.lectura.estado != estado and time.monotonic() < limite:
            time.sleep(0.01)
        self.assertEqual(controlador.lectura.estado, estado)

    def _inyectar(self, frecuencia=110):
        for _ in range(20):
            t = (self.captura._indice + np.arange(1024)) / self.captura.frecuencia_muestreo
            self.captura._callback(0.3 * np.sin(2 * np.pi * frecuencia * t), 1024, None, None)
            time.sleep(1024 / self.captura.frecuencia_muestreo)

    def test_reabrir_libera_hilo_y_devuelve_la_cola_al_medidor(self):
        for _ in range(4):
            controlador = ControladorAfinador(self.captura, self.config)
            try:
                self._inyectar()
                self._esperar_estado(controlador, "afinada")
            finally:
                controlador.detener()
            self.assertTrue(self.captura.activa)
            self.assertFalse(any(h.name == "wynik-afinador" for h in threading.enumerate()))
            self.captura._callback(np.zeros(1024), 1024, None, None)
            self.assertEqual(len(self.captura.cola.sacar_todos()), 1)

    def test_pausa_por_referencia_descarta_su_audio_y_reanuda(self):
        controlador = ControladorAfinador(self.captura, self.config)
        self.addCleanup(controlador.detener)
        self._inyectar()
        self._esperar_estado(controlador, "afinada")
        controlador.configurar(replace(self.config, pausa=True))
        self._inyectar()
        self._esperar_estado(controlador, "referencia")
        self.assertIsNone(controlador.lectura.desviacion)
        controlador.configurar(self.config)
        self.assertIsNone(controlador.lectura.desviacion)
        self._inyectar()
        self._esperar_estado(controlador, "afinada")

    def test_desconexion_y_flujo_sin_bloques(self):
        controlador = ControladorAfinador(self.captura, self.config)
        self.addCleanup(controlador.detener)
        self._esperar_estado(controlador, "no_disponible")
        self._inyectar()
        self._esperar_estado(controlador, "afinada")
        self.captura.cerrar()
        self._esperar_estado(controlador, "no_disponible")
        self.assertIsNone(controlador.lectura.desviacion)


class TestRecursosDeAudioAfinador(unittest.TestCase):
    def test_error_al_arrancar_la_entrada_libera_el_flujo_creado(self):
        sd = Mock()
        sd.query_devices.return_value = {"default_samplerate": 48000}
        flujo = sd.InputStream.return_value
        flujo.start.side_effect = RuntimeError("Entrada desconectada")
        captura = CapturaSounddevice(modulo_sounddevice=sd)
        with self.assertRaises(MicrofonoNoDisponibleError):
            captura.abrir()
        flujo.close.assert_called_once()
        self.assertFalse(captura.activa)

    def test_error_al_arrancar_o_detener_la_salida_libera_el_flujo_creado(self):
        for metodo in ("start", "stop"):
            with self.subTest(metodo=metodo):
                sd = Mock()
                flujo = sd.OutputStream.return_value
                getattr(flujo, metodo).side_effect = RuntimeError("Salida desconectada")
                with patch.dict("sys.modules", sounddevice=sd):
                    mezclador = MezcladorSalida()
                    mezclador.cargar_pista(np.ones(1024))
                    self.assertEqual(mezclador.reproducir_pista(), metodo != "start")
                    mezclador.detener_pista()
                flujo.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
