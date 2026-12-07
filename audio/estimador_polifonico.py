"""
Estimador polifónico de alturas basado en saliencia y sustracción armónica (estilo Klapuri)
implementado en NumPy puro.

Complementa a YIN (`audio.estimador_yin`) cuando la partitura o el análisis requieren
identificar varias notas simultáneas (acordes) manteniendo compatibilidad multiplataforma
y baja latencia.

Solo usa numpy y el núcleo musical.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

import numpy as np

from nucleo.musica import LA4_HZ, midi_a_frecuencia

from .estimador_yin import _potencia_de_2

NUM_ARMONICOS = 6
NUM_ARMONICOS_SUSTRACCION = 12
PESOS_ARMONICOS = np.array([1.0, 0.75, 0.55, 0.40, 0.30, 0.22], dtype=np.float64)
TOLERANCIA_CENTS_BIN = 38.0
FACTOR_SUSTRACCION = 1.0
UMBRAL_RELATIVO_SALIENCIA = 0.28
UMBRAL_FUNDAMENTAL_REL = 0.05
UMBRAL_IMPARES_REL = 0.25


@dataclass(frozen=True)
class EstimacionPolifonica:
    """Conjunto de notas MIDI detectadas en una ventana de audio."""

    midis: Tuple[int, ...]
    saliencias: Tuple[float, ...]
    confianza: float


class EstimadorPolifonico:
    """Detector multipitch espectral en NumPy puro para un rango MIDI fijo."""

    def __init__(
        self,
        frecuencia_muestreo: float,
        midi_min: int = 21,
        midi_max: int = 108,
        la4: float = LA4_HZ,
        longitud_ventana: int = 4096,
        max_notas: int = 6,
    ):
        self.frecuencia_muestreo = float(frecuencia_muestreo)
        self.midi_min = int(midi_min)
        self.midi_max = int(midi_max)
        self.la4 = float(la4)
        self.longitud_ventana = int(longitud_ventana)
        self.max_notas = int(max_notas)

        # Mínimo 8192 puntos FFT para tener buena resolución en graves (~5-6 Hz/bin).
        self.nfft = max(8192, _potencia_de_2(self.longitud_ventana * 2))
        self.df = self.frecuencia_muestreo / self.nfft
        self.nyquist = self.frecuencia_muestreo * 0.5
        self._hann_cache: dict[int, np.ndarray] = {}

        self._midis = np.arange(self.midi_min, self.midi_max + 1, dtype=np.int32)
        self._rangos = self._construir_rangos_armonicos(NUM_ARMONICOS)
        self._rangos_sustraccion = self._construir_rangos_armonicos(NUM_ARMONICOS_SUSTRACCION)

    def _ventana_hann(self, n: int) -> np.ndarray:
        win = self._hann_cache.get(n)
        if win is None:
            win = np.hanning(n)
            self._hann_cache[n] = win
        return win

    def _construir_rangos_armonicos(self, num_armonicos: int) -> list[list[tuple[int, int]]]:
        """Precalcula los rangos de bins [b_ini, b_fin] para cada nota MIDI y armónico."""
        factor_bajo = 2.0 ** (-TOLERANCIA_CENTS_BIN / 1200.0)
        factor_alto = 2.0 ** (TOLERANCIA_CENTS_BIN / 1200.0)
        max_bin = self.nfft // 2

        rangos_por_nota: list[list[tuple[int, int]]] = []
        for midi in self._midis:
            f0 = midi_a_frecuencia(int(midi), self.la4)
            armonicos: list[tuple[int, int]] = []
            for h in range(1, num_armonicos + 1):
                fh = f0 * h
                if fh >= self.nyquist * 0.95:
                    armonicos.append((0, 0))
                    continue
                b_centro = int(round(fh / self.df))
                b_ini = max(1, min(b_centro - 1, int(np.floor(fh * factor_bajo / self.df))))
                b_fin = min(max_bin, max(b_centro + 1, int(np.ceil(fh * factor_alto / self.df))))
                armonicos.append((b_ini, b_fin + 1))
            rangos_por_nota.append(armonicos)
        return rangos_por_nota

    def _saliencia_notas(
        self, residual: np.ndarray, espectro_orig: np.ndarray, max_espectro: float
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Calcula la saliencia armónica de cada nota MIDI candidata sobre el espectro residual."""
        num_notas = len(self._midis)
        saliencias = np.zeros(num_notas, dtype=np.float64)
        e_fund = np.zeros(num_notas, dtype=np.float64)
        max_bin = len(espectro_orig) - 1

        for idx, armonicos in enumerate(self._rangos):
            b0_ini, b0_fin = armonicos[0]
            if b0_fin <= b0_ini:
                continue
            segmento = residual[b0_ini:b0_fin]
            rel_pico = int(np.argmax(segmento))
            pico_f0 = float(segmento[rel_pico])
            e_fund[idx] = pico_f0
            if pico_f0 < UMBRAL_FUNDAMENTAL_REL * max_espectro:
                continue

            # Verificar que la fundamental corresponda a un pico local del espectro original
            # y no al faldón (leakage) de una nota vecina más fuerte.
            b_pico = b0_ini + rel_pico
            if b_pico > 0 and b_pico < max_bin:
                val_orig = float(espectro_orig[b_pico])
                if val_orig < float(espectro_orig[b_pico - 1]) or val_orig < float(espectro_orig[b_pico + 1]):
                    continue

            total = 0.0
            impares = 0.0
            activos = 0
            umbral_armonico = UMBRAL_FUNDAMENTAL_REL * max_espectro
            for h_idx, (b_ini, b_fin) in enumerate(armonicos):
                if b_fin <= b_ini:
                    continue
                pico = float(residual[b_ini:b_fin].max())
                contrib = PESOS_ARMONICOS[h_idx] * pico
                total += contrib
                if pico >= umbral_armonico:
                    activos += 1
                if h_idx % 2 == 0:  # h = 1, 3, 5 (índices 0, 2, 4)
                    impares += contrib

            if total > 0.0 and (impares / total) >= UMBRAL_IMPARES_REL:
                # Dar prioridad a fundamentales con serie armónica más completa frente a sobretonos aislados.
                saliencias[idx] = total * (1.0 + 0.12 * max(0, activos - 1))

        return saliencias, e_fund

    def estimar(self, trama: np.ndarray) -> EstimacionPolifonica:
        """Extrae hasta `max_notas` alturas MIDI activas en `trama`."""
        x = np.asarray(trama, dtype=np.float64).reshape(-1)
        if len(x) == 0:
            return EstimacionPolifonica((), (), 0.0)

        x = x - float(np.mean(x))
        win = self._ventana_hann(len(x))
        espectro = np.abs(np.fft.rfft(x * win, n=self.nfft))
        max_espectro = float(espectro.max())
        if max_espectro <= 1e-9:
            return EstimacionPolifonica((), (), 0.0)

        residual = espectro.copy()
        seleccionadas: list[int] = []
        saliencias_sel: list[float] = []
        usadas: set[int] = set()
        saliencia_inicial = 0.0

        for paso in range(self.max_notas):
            saliencias, _ = self._saliencia_notas(residual, espectro, max_espectro)
            if usadas:
                for u in usadas:
                    saliencias[u] = 0.0

            mejor_idx = int(np.argmax(saliencias))
            mejor_sal = float(saliencias[mejor_idx])
            if mejor_sal <= 0.0:
                break

            if paso == 0:
                saliencia_inicial = mejor_sal
            elif mejor_sal < UMBRAL_RELATIVO_SALIENCIA * saliencia_inicial:
                break

            usadas.add(mejor_idx)
            # Evitar duplicar por semitono adyacente (ancho de lóbulo de Hann)
            if mejor_idx > 0:
                usadas.add(mejor_idx - 1)
            if mejor_idx + 1 < len(self._midis):
                usadas.add(mejor_idx + 1)

            seleccionadas.append(int(self._midis[mejor_idx]))
            saliencias_sel.append(mejor_sal)

            # Sustracción espectral de los armónicos (1..12) de la nota seleccionada
            for b_ini, b_fin in self._rangos_sustraccion[mejor_idx]:
                if b_fin <= b_ini:
                    continue
                pico_local = float(residual[b_ini:b_fin].max())
                if pico_local > 0.0:
                    residual[b_ini:b_fin] = np.maximum(
                        0.0, residual[b_ini:b_fin] - FACTOR_SUSTRACCION * pico_local
                    )

        if not seleccionadas:
            return EstimacionPolifonica((), (), 0.0)

        orden = np.argsort(seleccionadas)
        midis_ord = tuple(seleccionadas[i] for i in orden)
        sal_ord = tuple(saliencias_sel[i] for i in orden)
        energia_total = float(np.sum(espectro))
        confianza = min(1.0, sum(sal_ord) / (energia_total * 0.25 + 1e-9))
        return EstimacionPolifonica(midis_ord, sal_ord, float(confianza))
