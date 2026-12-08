"""
Mezclador de salida en tiempo real basado en `sounddevice.OutputStream`.

Permite reproducir con baja latencia por el parlante principal del sistema sin depender de
`ffpyplayer` ni `SoundLoader`:
- Metrónomo sintetizado (clic agudo ~1200 Hz en pulso 1, medio ~850 Hz en los demás pulsos)
  sincronizado al BPM efectivo.
- Pista de referencia (`numpy` float32 de `audio.guia`) con control de volumen en vivo
  (`0.0 .. 1.0`), pausa, búsqueda y reproducción simultánea durante la práctica.

Si no hay dispositivo de salida disponible (entornos headless o pruebas), degrada en silencio
sin lanzar excepciones.
"""

from __future__ import annotations

import threading
from typing import Optional

import numpy as np

FRECUENCIA_SALIDA = 44100


def _clic_metronomo(fuerte: bool, sample_rate: int = FRECUENCIA_SALIDA) -> np.ndarray:
    """Clic corto y nítido tipo woodblock (~1200 Hz fuerte, ~850 Hz suave)."""
    duracion_s = 0.038
    n = max(1, int(round(duracion_s * sample_rate)))
    t = np.arange(n, dtype=np.float64) / float(sample_rate)
    f0 = 1220.0 if fuerte else 850.0
    amp = 0.78 if fuerte else 0.52
    ataque = np.minimum(1.0, t / 0.0012)
    env = ataque * np.exp(-t * (92.0 if fuerte else 108.0))
    onda = (0.74 * np.sin(2.0 * np.pi * f0 * t) + 0.26 * np.sin(2.0 * np.pi * (f0 * 2.0) * t)) * env * amp
    return onda.astype(np.float32)


def _remuestrear(muestras: np.ndarray, origen_sr: int, destino_sr: int) -> np.ndarray:
    arr = np.asarray(muestras, dtype=np.float32).reshape(-1)
    if origen_sr == destino_sr or len(arr) == 0:
        return arr
    n_dest = max(1, int(round(len(arr) * (float(destino_sr) / float(origen_sr)))))
    x_orig = np.linspace(0.0, 1.0, len(arr), endpoint=False)
    x_dest = np.linspace(0.0, 1.0, n_dest, endpoint=False)
    return np.interp(x_dest, x_orig, arr).astype(np.float32)


class MezcladorSalida:
    """Mezclador ligero de metrónomo + pista de referencia sobre `sounddevice.OutputStream`."""

    def __init__(self, sample_rate: int = FRECUENCIA_SALIDA):
        self.sample_rate = int(sample_rate)
        self._lock = threading.Lock()
        self._stream = None

        # Metrónomo
        self._clic_fuerte = _clic_metronomo(True, self.sample_rate)
        self._clic_suave = _clic_metronomo(False, self.sample_rate)
        self._metro_activo = False
        self._metro_intervalo_muestras = int(self.sample_rate * 0.6)
        self._metro_pulsos_compas = 4
        self._metro_contador_muestras = 0
        self._metro_indice_pulso = 0
        self._metro_cola_clic: Optional[np.ndarray] = None
        self._metro_pos_clic = 0
        self._metro_volumen = 0.85
        self._ultimo_pulso_seq = 0
        self._ultimo_pulso_fuerte = False

        # Pista de referencia
        self._pista_muestras: Optional[np.ndarray] = None
        self._pista_pos = 0
        self._pista_sonando = False
        self._pista_volumen = 0.65

    # ------------------------------------------------------------------ ciclo de vida del stream
    @staticmethod
    def _es_ios() -> bool:
        try:
            from kivy.utils import platform
            return platform == "ios"
        except Exception:  # noqa: BLE001
            return False

    def _asegurar_stream(self) -> bool:
        if self._stream is not None:
            return True
        if self._es_ios():
            try:
                from audio.ios_audio import SalidaAudioIOS
                salida = SalidaAudioIOS(self.sample_rate, self._generar_bloque, blocksize=1024)
                if salida.start():
                    self._stream = salida
                    return True
            except Exception:  # noqa: BLE001
                self._stream = None
            return False
        try:
            import sounddevice as sd
            stream = sd.OutputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                blocksize=512,
                callback=self._callback,
            )
            stream.start()
            self._stream = stream
            return True
        except Exception:
            self._stream = None
            return False

    def _cerrar_si_inactivo(self) -> None:
        if not self._metro_activo and not self._pista_sonando:
            self.cerrar()

    def cerrar(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ metrónomo
    def iniciar_metronomo(self, bpm: float, pulsos_compas: int = 4, volumen: float = 0.85) -> bool:
        bpm_clamped = max(30.0, min(240.0, float(bpm or 100.0)))
        intervalo = max(1, int(round((60.0 / bpm_clamped) * self.sample_rate)))
        with self._lock:
            self._metro_intervalo_muestras = intervalo
            self._metro_pulsos_compas = max(1, min(12, int(pulsos_compas or 4)))
            self._metro_volumen = max(0.0, min(1.0, float(volumen)))
            self._metro_indice_pulso = 0
            # Disparar el primer pulso inmediatamente al arrancar
            self._metro_contador_muestras = 0
            self._metro_cola_clic = None
            self._metro_pos_clic = 0
            self._metro_activo = True
        return self._asegurar_stream()

    def actualizar_bpm(self, bpm: float, pulsos_compas: Optional[int] = None) -> None:
        bpm_clamped = max(30.0, min(240.0, float(bpm or 100.0)))
        intervalo = max(1, int(round((60.0 / bpm_clamped) * self.sample_rate)))
        with self._lock:
            self._metro_intervalo_muestras = intervalo
            if pulsos_compas is not None:
                self._metro_pulsos_compas = max(1, min(12, int(pulsos_compas)))

    def detener_metronomo(self) -> None:
        with self._lock:
            self._metro_activo = False
            self._metro_cola_clic = None
            self._metro_pos_clic = 0
        self._cerrar_si_inactivo()

    def consumir_pulso_visual(self, ultimo_seq: int) -> tuple[int, bool]:
        """Devuelve `(seq_actual, es_fuerte)` para animar el indicador visual en la UI."""
        with self._lock:
            return self._ultimo_pulso_seq, self._ultimo_pulso_fuerte

    # ------------------------------------------------------------------ pista de referencia
    def cargar_pista(self, muestras: np.ndarray, sample_rate: int = FRECUENCIA_SALIDA) -> float:
        datos = _remuestrear(muestras, int(sample_rate), self.sample_rate)
        with self._lock:
            self._pista_muestras = datos
            self._pista_pos = 0
            self._pista_sonando = False
        return len(datos) / float(self.sample_rate) if len(datos) else 0.0

    @property
    def duracion_pista_s(self) -> float:
        with self._lock:
            if self._pista_muestras is None:
                return 0.0
            return len(self._pista_muestras) / float(self.sample_rate)

    @property
    def pista_sonando(self) -> bool:
        with self._lock:
            return self._pista_sonando

    def posicion_pista_s(self) -> float:
        with self._lock:
            return self._pista_pos / float(self.sample_rate)

    def establecer_volumen_pista(self, volumen: float) -> None:
        with self._lock:
            self._pista_volumen = max(0.0, min(1.0, float(volumen)))

    def reproducir_pista(self, desde_s: Optional[float] = None, volumen: Optional[float] = None) -> bool:
        with self._lock:
            if self._pista_muestras is None or len(self._pista_muestras) == 0:
                return False
            if volumen is not None:
                self._pista_volumen = max(0.0, min(1.0, float(volumen)))
            if desde_s is not None:
                pos = int(round(max(0.0, float(desde_s)) * self.sample_rate))
                self._pista_pos = min(pos, len(self._pista_muestras))
            elif self._pista_pos >= len(self._pista_muestras):
                self._pista_pos = 0
            self._pista_sonando = True
        return self._asegurar_stream()

    def pausar_pista(self) -> None:
        with self._lock:
            self._pista_sonando = False
        self._cerrar_si_inactivo()

    def detener_pista(self) -> None:
        with self._lock:
            self._pista_sonando = False
            self._pista_pos = 0
        self._cerrar_si_inactivo()

    def buscar_pista(self, segundos: float) -> None:
        with self._lock:
            if self._pista_muestras is None:
                return
            pos = int(round(max(0.0, float(segundos)) * self.sample_rate))
            self._pista_pos = min(pos, len(self._pista_muestras))

    # ------------------------------------------------------------------ callback de audio
    def _generar_bloque(self, frames: int) -> np.ndarray:
        """Mezcla `frames` muestras mono `float32` de pista + metrónomo."""
        buf = np.zeros(frames, dtype=np.float32)
        with self._lock:
            # 1. Mezclar pista de referencia
            if self._pista_sonando and self._pista_muestras is not None:
                total = len(self._pista_muestras)
                rest = total - self._pista_pos
                if rest <= 0:
                    self._pista_sonando = False
                    self._pista_pos = 0
                else:
                    n = min(frames, rest)
                    if self._pista_volumen > 0.001:
                        buf[:n] += self._pista_muestras[self._pista_pos:self._pista_pos + n] * self._pista_volumen
                    self._pista_pos += n
                    if self._pista_pos >= total:
                        self._pista_sonando = False
                        self._pista_pos = 0

            # 2. Mezclar metrónomo (preciso al sample)
            if self._metro_activo:
                idx = 0
                while idx < frames:
                    if self._metro_contador_muestras <= 0:
                        es_fuerte = (self._metro_indice_pulso % self._metro_pulsos_compas) == 0
                        self._metro_indice_pulso = (self._metro_indice_pulso + 1) % self._metro_pulsos_compas
                        self._metro_cola_clic = self._clic_fuerte if es_fuerte else self._clic_suave
                        self._metro_pos_clic = 0
                        self._metro_contador_muestras = self._metro_intervalo_muestras
                        self._ultimo_pulso_seq += 1
                        self._ultimo_pulso_fuerte = es_fuerte
                    paso = min(frames - idx, self._metro_contador_muestras)
                    if self._metro_cola_clic is not None:
                        clic_rest = len(self._metro_cola_clic) - self._metro_pos_clic
                        if clic_rest > 0:
                            n_c = min(paso, clic_rest)
                            buf[idx:idx + n_c] += (
                                self._metro_cola_clic[self._metro_pos_clic:self._metro_pos_clic + n_c]
                                * self._metro_volumen
                            )
                            self._metro_pos_clic += n_c
                        else:
                            self._metro_cola_clic = None
                    self._metro_contador_muestras -= paso
                    idx += paso

        np.clip(buf, -0.98, 0.98, out=buf)
        return buf

    def _callback(self, outdata, frames, _time_info, _status):
        outdata[:, 0] = self._generar_bloque(frames)
