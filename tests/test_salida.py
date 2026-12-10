import threading
import unittest

import numpy as np

from audio.salida import MezcladorSalida


class _AudioTrackFalso:
    MODE_STREAM = 1
    STATE_INITIALIZED = 1
    STATE_UNINITIALIZED = 0
    min_buf_override = 2048
    init_state_override = 1

    def __init__(self, stream_type, sample_rate, channel_config, audio_format, buf_size, mode):
        self.args = (stream_type, sample_rate, channel_config, audio_format, buf_size, mode)
        self.estado = type(self).init_state_override
        self.reproduciendo = False
        self.detenido = False
        self.liberado = False
        self.escrituras = []
        self.evento_escritura = threading.Event()

    @classmethod
    def getMinBufferSize(cls, sample_rate, channel_config, audio_format):
        return cls.min_buf_override

    def getState(self):
        return self.estado

    def play(self):
        self.reproduciendo = True

    def write(self, data, offset, size):
        self.escrituras.append(bytes(data[offset:offset + size]))
        self.evento_escritura.set()
        if not self.reproduciendo or self.detenido:
            return 0
        # Simular pequeña espera de hardware para no saturar en el test
        threading.Event().wait(0.005)
        return size

    def stop(self):
        self.detenido = True
        self.reproduciendo = False

    def release(self):
        self.liberado = True


class _AudioFormatFalso:
    CHANNEL_OUT_MONO = 4
    ENCODING_PCM_16BIT = 2


class _AudioManagerFalso:
    STREAM_MUSIC = 3


def _autoclass_falso(nombre: str):
    mapa = {
        "android.media.AudioTrack": _AudioTrackFalso,
        "android.media.AudioFormat": _AudioFormatFalso,
        "android.media.AudioManager": _AudioManagerFalso,
    }
    return mapa[nombre]


class TestMezcladorSalida(unittest.TestCase):
    def setUp(self):
        _AudioTrackFalso.min_buf_override = 2048
        _AudioTrackFalso.init_state_override = _AudioTrackFalso.STATE_INITIALIZED

    def test_metronomo_genera_pulso_fuerte_y_suave(self):
        m = MezcladorSalida(sample_rate=44100, usar_android=False)
        # No abrimos stream real de sounddevice en tests; probamos el mezclador directamente
        with m._lock:
            m._metro_intervalo_muestras = 1000
            m._metro_pulsos_compas = 2
            m._metro_indice_pulso = 0
            m._metro_contador_muestras = 0
            m._metro_activo = True

        bloque1 = m._generar_bloque(512)
        self.assertEqual(bloque1.shape, (512,))
        self.assertGreater(float(np.max(np.abs(bloque1))), 0.05)
        seq1, fuerte1 = m.consumir_pulso_visual(0)
        self.assertEqual(seq1, 1)
        self.assertTrue(fuerte1)

        # Avanzar más allá de 1000 muestras para disparar el segundo pulso (suave)
        _ = m._generar_bloque(512)
        bloque3 = m._generar_bloque(512)
        self.assertGreater(float(np.max(np.abs(bloque3))), 0.01)
        seq2, fuerte2 = m.consumir_pulso_visual(seq1)
        self.assertEqual(seq2, 2)
        self.assertFalse(fuerte2)

    def test_pista_y_metronomo_se_mezclan_con_clipping_seguro(self):
        m = MezcladorSalida(sample_rate=44100, usar_android=False)
        muestras = np.ones(2048, dtype=np.float32) * 0.9
        dur = m.cargar_pista(muestras, sample_rate=44100)
        self.assertAlmostEqual(dur, 2048 / 44100.0, places=5)

        with m._lock:
            m._pista_sonando = True
            m._pista_volumen = 1.0
            m._metro_activo = True
            m._metro_volumen = 1.0
            m._metro_contador_muestras = 0

        bloque = m._generar_bloque(512)
        self.assertLessEqual(float(np.max(bloque)), 0.9801)
        self.assertGreaterEqual(float(np.min(bloque)), -0.9801)

    def test_backend_android_inicia_escribe_pcm_y_cierra(self):
        m = MezcladorSalida(sample_rate=44100, usar_android=True, autoclass_fn=_autoclass_falso)
        ok = m.iniciar_metronomo(bpm=120.0, pulsos_compas=4, volumen=0.85)
        self.assertTrue(ok)
        track = m._android_track
        self.assertIsNotNone(track)
        self.assertTrue(track.reproduciendo)
        self.assertEqual(track.args[1], 44100)
        self.assertEqual(track.args[5], _AudioTrackFalso.MODE_STREAM)

        # Esperar al menos una escritura del hilo escritor
        self.assertTrue(track.evento_escritura.wait(timeout=1.0))
        self.assertGreater(len(track.escrituras), 0)
        primer_bloque = np.frombuffer(track.escrituras[0], dtype="<i2")
        self.assertEqual(len(primer_bloque), 512)
        # El primer bloque contiene el clic inicial del metrónomo (no todo ceros)
        self.assertGreater(int(np.max(np.abs(primer_bloque))), 100)

        m.detener_metronomo()
        self.assertTrue(track.detenido)
        self.assertTrue(track.liberado)
        self.assertIsNone(m._android_track)

    def test_backend_android_falla_limpio_si_no_inicializa(self):
        _AudioTrackFalso.init_state_override = _AudioTrackFalso.STATE_UNINITIALIZED
        m = MezcladorSalida(sample_rate=44100, usar_android=True, autoclass_fn=_autoclass_falso)
        ok = m.iniciar_metronomo(bpm=100.0)
        self.assertFalse(ok)
        self.assertIsNone(m._android_track)

    def test_backend_android_falla_limpio_si_min_buffer_invalido(self):
        _AudioTrackFalso.min_buf_override = -2
        m = MezcladorSalida(sample_rate=44100, usar_android=True, autoclass_fn=_autoclass_falso)
        ok = m.iniciar_metronomo(bpm=100.0)
        self.assertFalse(ok)
        self.assertIsNone(m._android_track)


if __name__ == "__main__":
    unittest.main()
