"""Medición continua de una cuerda desde la captura de Ajustes."""

import logging
import math
import time
from collections import deque
from dataclasses import dataclass
from statistics import median
from threading import Event, Lock, Thread

import numpy as np

from audio.captura import BloqueAudio, CapturaBase
from audio.estimador_yin import EstimadorYin
from audio.senal import cents, nivel_dbfs
from nucleo.instrumentos import AFINACIONES_GUITARRA
from nucleo.musica import Altura, frecuencia_a_midi, midi_a_frecuencia, midi_mas_cercano

TOLERANCIA_CENTS = 3.0
INTERVALO_MEDICION_S = 0.04
FRECUENCIA_MINIMA_HZ = 50.0
FRECUENCIA_MAXIMA_HZ = 600.0
CONFIANZA_MINIMA = 0.90


@dataclass(frozen=True)
class ConfiguracionAfinador:
    afinacion: str = "estandar"
    la4: float = 440.0
    umbral_dbfs: float = -50.0
    cuerda_manual: int | None = None  # 1.ª a 6.ª
    pausa: bool = False

    @property
    def notas(self) -> tuple[Altura, ...]:
        return tuple(Altura.desde_midi(midi, preferir_bemoles=self.afinacion == "medio_tono_abajo")
                     for midi in AFINACIONES_GUITARRA[self.afinacion])

    @property
    def frecuencias(self) -> tuple[float, ...]:
        return tuple(midi_a_frecuencia(midi, self.la4)
                     for midi in AFINACIONES_GUITARRA[self.afinacion])


@dataclass(frozen=True)
class LecturaAfinador:
    estado: str = "esperando"
    nivel: float = -120.0
    cuerda: int | None = None
    frecuencia: float | None = None
    desviacion: float | None = None


class MedicionAfinador:
    """Ventana continua, selección de objetivo y estabilidad, sin dispositivos ni Kivy."""

    def __init__(self, frecuencia_muestreo: float, config: ConfiguracionAfinador):
        self.config = config
        self.objetivos = config.frecuencias
        self.maxima = min(FRECUENCIA_MAXIMA_HZ, frecuencia_muestreo * 0.45)
        # Integra varios periodos de las cuerdas graves. Un umbral YIN exigente evita
        # aceptar antes de tiempo el periodo de un armónico que domina la señal.
        # Busca también por encima del rango mostrado para rechazar un tono agudo
        # por su fundamental, antes de que aparezca un múltiplo de su periodo.
        max_busqueda = min(1600.0, frecuencia_muestreo * 0.45)
        self.yin = EstimadorYin(frecuencia_muestreo, FRECUENCIA_MINIMA_HZ, max_busqueda,
                               umbral=0.012, ventana_integracion=round(0.060 * frecuencia_muestreo))
        self.salto = max(1, round(INTERVALO_MEDICION_S * frecuencia_muestreo))
        self._frecuencias = deque(maxlen=3)
        self._reiniciar()

    def _limpiar_altura(self):
        self._cuerda = self.config.cuerda_manual
        self._candidata = None
        self._confirmaciones = 0
        self._frecuencias.clear()

    def _reiniciar(self):
        self._limpiar_altura()
        self._ventana = np.empty(0, dtype=np.float32)
        self._indice = None
        self._desde_medicion = 0

    def procesar(self, bloque: BloqueAudio) -> LecturaAfinador | None:
        muestras = bloque.muestras
        nivel = nivel_dbfs(muestras) if np.isfinite(muestras).all() else -120.0
        if self.config.pausa:
            return LecturaAfinador("referencia", nivel)
        if bloque.estado or (self._indice is not None and bloque.indice_inicial != self._indice):
            self._reiniciar()
            if bloque.estado:
                return LecturaAfinador("insuficiente", nivel)
            lectura = LecturaAfinador("escuchando", nivel)
        else:
            lectura = None
        self._indice = bloque.indice_inicial + len(muestras)
        if nivel < self.config.umbral_dbfs:
            self._reiniciar()
            estado = "esperando" if nivel < self.config.umbral_dbfs - 12 else "insuficiente"
            return LecturaAfinador(estado, nivel)

        longitud = self.yin.longitud_trama
        self._ventana = np.concatenate((self._ventana, muestras))[-longitud:]
        self._desde_medicion += len(muestras)
        if len(self._ventana) < longitud:
            return LecturaAfinador("escuchando", nivel)
        if self._desde_medicion < self.salto:
            return lectura
        self._desde_medicion = 0
        estimacion = self.yin.estimar(self._ventana)
        frecuencia = estimacion.frecuencia_hz
        if (estimacion.confianza < CONFIANZA_MINIMA
                or not FRECUENCIA_MINIMA_HZ <= frecuencia <= self.maxima):
            self._limpiar_altura()
            return LecturaAfinador("insuficiente", nivel)
        return self._medir_altura(frecuencia, nivel)

    def _medir_altura(self, frecuencia: float, nivel: float) -> LecturaAfinador:
        distancias = tuple(abs(cents(frecuencia, objetivo)) for objetivo in self.objetivos)
        if self.config.cuerda_manual is None:
            candidata = min(range(1, len(distancias) + 1), key=lambda cuerda: distancias[cuerda - 1])
            if self._cuerda is not None and distancias[self._cuerda - 1] <= distancias[candidata - 1] + 25:
                candidata = self._cuerda
            if candidata != self._cuerda:
                if candidata != self._candidata:
                    self._candidata, self._confirmaciones = candidata, 0
                self._confirmaciones += 1
                self._frecuencias.clear()
                if self._confirmaciones < 2:
                    return LecturaAfinador("escuchando", nivel)
                self._cuerda = candidata
            self._candidata, self._confirmaciones = None, 0

        objetivo = self.objetivos[self._cuerda - 1]
        # No mezclar dos notas distintas aunque el objetivo manual siga siendo el mismo.
        if self._frecuencias and abs(cents(frecuencia, self._frecuencias[-1])) > 50:
            self._frecuencias.clear()
        self._frecuencias.append(frecuencia)
        suavizada = median(self._frecuencias)
        desviacion = cents(suavizada, objetivo)
        if abs(desviacion) <= TOLERANCIA_CENTS:
            estable = (len(self._frecuencias) == self._frecuencias.maxlen
                       and all(abs(cents(f, objetivo)) <= TOLERANCIA_CENTS for f in self._frecuencias)
                       and cents(max(self._frecuencias), min(self._frecuencias)) <= TOLERANCIA_CENTS)
            estado = "afinada" if estable else "escuchando"
        else:
            estado = "grave" if desviacion < 0 else "aguda"
        return LecturaAfinador(estado, nivel, self._cuerda, suavizada, desviacion)


def nota_detectada(frecuencia: float, config: ConfiguracionAfinador) -> Altura:
    midi = midi_mas_cercano(frecuencia_a_midi(frecuencia, config.la4))
    return Altura.desde_midi(midi, preferir_bemoles=config.afinacion == "medio_tono_abajo")


class ControladorAfinador:
    """Consume en un hilo la cola prestada por Ajustes. El dueño conserva el flujo."""

    def __init__(self, captura: CapturaBase, config: ConfiguracionAfinador):
        self._captura = captura
        self._config = config
        self._lectura = LecturaAfinador()
        self._lock = Lock()
        self._fin = Event()
        captura.cola.vaciar()
        self._hilo = Thread(target=self._analizar, name="wynik-afinador", daemon=True)
        self._hilo.start()

    @property
    def lectura(self) -> LecturaAfinador:
        with self._lock:
            return self._lectura

    def configurar(self, config: ConfiguracionAfinador):
        with self._lock:
            if config != self._config:
                self._captura.cola.vaciar()
                self._config = config
                self._lectura = LecturaAfinador("referencia" if config.pausa else "esperando")

    def detener(self):
        self._fin.set()
        self._hilo.join()
        self._captura.cola.vaciar()

    def _analizar(self):
        medicion = None
        ultimo_bloque = time.monotonic()
        sr = self._captura.frecuencia_muestreo
        try:
            limite = max(1, math.ceil(0.16 * sr / self._captura.tam_bloque))
            while not self._fin.is_set():
                if not self._captura.activa:
                    break
                with self._lock:
                    config = self._config
                    bloques = self._captura.cola.sacar_todos()
                if medicion is None or medicion.config is not config:
                    medicion = MedicionAfinador(sr, config)
                if bloques:
                    ultimo_bloque = time.monotonic()
                lectura = None
                # Una ráfaga atrasada se corta por edad aproximada en muestras. El índice
                # del primer bloque conservado marca el hueco respecto de la ventana previa.
                for bloque in bloques[-limite:]:
                    if self._fin.is_set():
                        return
                    lectura = medicion.procesar(bloque) or lectura
                if time.monotonic() - ultimo_bloque > 0.5:
                    medicion = None
                    lectura = LecturaAfinador("no_disponible")
                if lectura is not None:
                    with self._lock:
                        if self._config is config:
                            self._lectura = lectura
                self._fin.wait(0.012)
        except Exception:
            logging.getLogger(__name__).exception("Se interrumpió el análisis del afinador")
        with self._lock:
            self._lectura = LecturaAfinador("no_disponible")
