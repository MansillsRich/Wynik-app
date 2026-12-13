"""Medición continua de una cuerda desde la captura de Ajustes.

Cadena de una medición (cada 40 ms):
  1. Filtro pasa-banda de guitarra (~60–1300 Hz) aplicado en flujo continuo: elimina zumbido
     subsónico, golpes graves y ruido agudo antes de YIN.
  2. YIN con umbral estándar (0,15). Un umbral demasiado exigente obligaba a YIN a tomar el
     mínimo global de d'(τ), que en una cuerda real suele caer en 2τ, 3τ o 4τ (errores de
     una o dos octavas hacia abajo, p. ej. Mi4 leído como La2 o Mi2).
  3. Verificación de subarmónicos cuando la frecuencia coincide con un múltiplo de una cuerda
     más grave (fundamental atenuada por el micrófono): se exige evidencia en d'(kτ) y en el
     espectro. En modo manual se prioriza el rango de ±700 cents de la cuerda fijada.
  4. Refinamiento espectral de la fundamental sobre una ventana larga (más exacto que YIN
     cuando la inarmonicidad o una cuerda que vibra por simpatía lo desplazan).
  5. Estabilidad: confianza con histéresis, confirmación de cuerda en modo automático,
     mediana + EMA de la frecuencia y *hold* breve de la última lectura válida.
"""

import logging
import math
import time
from collections import deque
from dataclasses import dataclass, replace
from functools import lru_cache
from statistics import median
from threading import Event, Lock, Thread

import numpy as np

from audio.captura import BloqueAudio, CapturaBase
from audio.estimador_yin import EstimadorYin, refinar_fundamental
from audio.senal import cents, nivel_dbfs
from nucleo.instrumentos import AFINACIONES_GUITARRA
from nucleo.musica import Altura, frecuencia_a_midi, midi_a_frecuencia, midi_mas_cercano

TOLERANCIA_CENTS = 8.0
TOLERANCIA_MANTENER_CENTS = 10.0
DISPERSION_AFINADA_CENTS = 6.0
INTERVALO_MEDICION_S = 0.04
FRECUENCIA_MINIMA_HZ = 58.0
FRECUENCIA_MAXIMA_HZ = 600.0

# YIN y confianza (confianza = 1 − d'(τ)). Con histéresis: para enganchar una nota se exige
# más que para mantenerla mientras decae.
UMBRAL_YIN = 0.15
CONFIANZA_ENTRADA = 0.85
CONFIANZA_MANTENER = 0.78
CONFIANZA_MINIMA = CONFIANZA_ENTRADA  # compatibilidad

# Filtro pasa-banda (pasa-altos Butterworth 4.º orden + pasa-bajos 2.º orden).
FILTRO_PASO_ALTO_HZ = 62.0
FILTRO_PASO_BAJO_HZ = 1300.0

# Subarmónicos: d'(kτ) debe bajar a esta fracción de d'(τ) y la fundamental candidata debe
# tener un pico espectral que no esté más de 30 dB por debajo del mayor.
FACTOR_SUBARMONICO = 0.6
APERIODICIDAD_MINIMA_SUBARMONICO = 0.01
EVIDENCIA_ESPECTRAL_DB = -30.0
COINCIDENCIA_ARMONICO_CENTS = 60.0
RANGO_MANUAL_CENTS = 700.0

# Estabilidad temporal.
HOLD_S = 0.45
CONFIRMACIONES_CUERDA = 3
HISTERESIS_CENTS = 25.0
SALTO_NOTA_CENTS = 50.0
MUESTRAS_MEDIANA = 5
MUESTRAS_AFINADA = 3
ALFA_EMA = 0.30
VENTANA_REFINAMIENTO_S = 0.25


def _biquad(b, a, x):
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, xi in enumerate(x):
        yi = b[0] * xi + b[1] * x1 + b[2] * x2 - a[1] * y1 - a[2] * y2
        x2, x1, y2, y1 = x1, xi, y1, yi
        y[i] = yi
    return y


@lru_cache(maxsize=8)
def _respuesta_impulso_banda(frecuencia_muestreo: float) -> np.ndarray:
    """Respuesta al impulso (truncada a ~50 ms, < −100 dB) del pasa-altos + pasa-bajos.

    Se aplica por convolución con la cola del bloque anterior: equivale al filtro IIR pero
    vectorizado con NumPy, sin bucles por muestra en tiempo real."""
    impulso = np.zeros(max(64, round(0.06 * frecuencia_muestreo)))
    impulso[0] = 1.0
    y = impulso
    etapas = (
        ("alto", FILTRO_PASO_ALTO_HZ, 0.54119610),
        ("alto", FILTRO_PASO_ALTO_HZ, 1.30656296),
        ("bajo", FILTRO_PASO_BAJO_HZ, 1 / math.sqrt(2)),
    )
    for tipo, fc, q in etapas:
        fc = min(fc, 0.45 * frecuencia_muestreo)
        w0 = 2 * math.pi * fc / frecuencia_muestreo
        alfa, c = math.sin(w0) / (2 * q), math.cos(w0)
        if tipo == "alto":
            b = ((1 + c) / 2, -(1 + c), (1 + c) / 2)
        else:
            b = ((1 - c) / 2, 1 - c, (1 - c) / 2)
        a0 = 1 + alfa
        y = _biquad(tuple(v / a0 for v in b), (1.0, -2 * c / a0, (1 - alfa) / a0), y)
    return y.astype(np.float64)


class FiltroBanda:
    """Pasa-banda de guitarra en flujo continuo (conserva la cola entre bloques)."""

    def __init__(self, frecuencia_muestreo: float):
        self.h = _respuesta_impulso_banda(float(frecuencia_muestreo))
        self.reiniciar()

    def reiniciar(self):
        self._cola = np.zeros(len(self.h) - 1)

    def procesar(self, muestras: np.ndarray) -> np.ndarray:
        x = np.concatenate((self._cola, np.asarray(muestras, dtype=np.float64)))
        self._cola = x[-(len(self.h) - 1):]
        return np.convolve(x, self.h, mode="valid")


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


@dataclass(frozen=True)
class DiagnosticoMedicion:
    """Datos internos de la última medición, para `scripts/diagnostico_afinador.py`."""

    yin_hz: float
    aperiodicidad: float
    frecuencia_hz: float          # tras verificar subarmónicos y refinar
    subarmonicos: tuple = ()      # ((k, f/k, d'(kτ), dB espectral), ...)
    aceptada: bool = False


class MedicionAfinador:
    """Ventana continua, selección de objetivo y estabilidad, sin dispositivos ni Kivy."""

    def __init__(self, frecuencia_muestreo: float, config: ConfiguracionAfinador):
        self.config = config
        self.sr = float(frecuencia_muestreo)
        self.objetivos = config.frecuencias
        self.maxima = min(FRECUENCIA_MAXIMA_HZ, frecuencia_muestreo * 0.45)
        # Integra varios periodos de las cuerdas graves y busca también por encima del rango
        # mostrado, para rechazar un tono agudo por su fundamental antes de que aparezca un
        # múltiplo de su periodo.
        max_busqueda = min(1600.0, frecuencia_muestreo * 0.45)
        self.yin = EstimadorYin(frecuencia_muestreo, FRECUENCIA_MINIMA_HZ, max_busqueda,
                                umbral=UMBRAL_YIN, ventana_integracion=round(0.060 * frecuencia_muestreo))
        self.filtro = FiltroBanda(frecuencia_muestreo)
        self.salto = max(1, round(INTERVALO_MEDICION_S * frecuencia_muestreo))
        self._longitud_historial = max(self.yin.longitud_trama,
                                       round(VENTANA_REFINAMIENTO_S * frecuencia_muestreo))
        self._hold = round(HOLD_S * frecuencia_muestreo)
        self._frecuencias = deque(maxlen=MUESTRAS_MEDIANA)
        self.diagnostico: DiagnosticoMedicion | None = None
        self._reiniciar()

    # --- estado -----------------------------------------------------------------------
    def _limpiar_altura(self):
        self._cuerda = self.config.cuerda_manual
        self._candidata = None
        self._frecuencias_candidata: list[float] = []
        self._frecuencias.clear()
        self._ema = None
        self._ultima: LecturaAfinador | None = None
        self._desde_valida = 0

    def _reiniciar(self):
        self._limpiar_altura()
        self.filtro.reiniciar()
        self._historial = np.empty(0, dtype=np.float64)
        self._indice = None
        self._desde_medicion = 0

    def _sostener(self, nivel: float, estado: str, limpiar: bool = True) -> LecturaAfinador:
        """Mantiene la última lectura válida durante el *hold*; después la descarta."""
        if self._ultima is not None and self._desde_valida <= self._hold:
            return replace(self._ultima, nivel=nivel)
        if limpiar:
            self._limpiar_altura()
        return LecturaAfinador(estado, nivel)

    # --- flujo ------------------------------------------------------------------------
    def procesar(self, bloque: BloqueAudio) -> LecturaAfinador | None:
        muestras = bloque.muestras
        valido = bool(np.isfinite(muestras).all())
        nivel = nivel_dbfs(muestras) if valido else -120.0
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
        if not valido or nivel < self.config.umbral_dbfs - 12:
            # Silencio claro (cuerda apagada): no hay nada que sostener.
            self._reiniciar()
            return LecturaAfinador("esperando", nivel)

        self._historial = np.concatenate(
            (self._historial, self.filtro.procesar(muestras)))[-self._longitud_historial:]
        self._desde_medicion += len(muestras)
        self._desde_valida += len(muestras)
        if nivel < self.config.umbral_dbfs:
            # Micro-caída bajo el umbral: se sostiene la lectura un instante sin borrar la ventana.
            return self._sostener(nivel, "insuficiente")
        if len(self._historial) < self.yin.longitud_trama:
            return LecturaAfinador("escuchando", nivel)
        if self._desde_medicion < self.salto:
            return lectura
        self._desde_medicion = 0
        frecuencia, confianza = self._estimar()
        enganchada = self._ultima is not None or bool(self._frecuencias_candidata)
        minima = CONFIANZA_MANTENER if enganchada else CONFIANZA_ENTRADA
        if (confianza < minima or not math.isfinite(frecuencia)
                or not FRECUENCIA_MINIMA_HZ <= frecuencia <= self.maxima):
            return self._sostener(nivel, "insuficiente")
        if self.diagnostico is not None:
            self.diagnostico = replace(self.diagnostico, aceptada=True)
        return self._medir_altura(frecuencia, nivel, confianza)

    # --- estimación -------------------------------------------------------------------
    def _estimar(self) -> tuple[float, float]:
        trama = self._historial[-self.yin.longitud_trama:]
        estimacion, d = self.yin.estimar_con_diferencia(trama, comprobar_subarmonicos=False)
        self.diagnostico = DiagnosticoMedicion(estimacion.frecuencia_hz, estimacion.aperiodicidad,
                                               estimacion.frecuencia_hz)
        if not estimacion.tiene_altura:
            return math.nan, 0.0
        tau, aperiodicidad = self.sr / estimacion.frecuencia_hz, estimacion.aperiodicidad
        espectro = _Espectro(trama, self.sr)
        tau, aperiodicidad, evidencias = self._verificar_subarmonicos(d, tau, aperiodicidad, espectro)
        if self.config.cuerda_manual is not None:
            tau, aperiodicidad = self._priorizar_manual(d, tau, aperiodicidad, espectro)
        frecuencia = self.sr / tau
        if frecuencia >= FRECUENCIA_MINIMA_HZ:
            frecuencia = float(refinar_fundamental(self._historial[None, :], np.array([frecuencia]),
                                                   self.sr)[0])
        self.diagnostico = replace(self.diagnostico, frecuencia_hz=frecuencia, subarmonicos=evidencias)
        return frecuencia, 1.0 - aperiodicidad

    def _tiene_evidencia_subarmonico(self, espectro, f_sub: float, k: int) -> tuple[bool, float]:
        es_pico, db = espectro.pico_relativo(f_sub)
        if es_pico and db >= EVIDENCIA_ESPECTRAL_DB:
            return True, db
        # En cuerdas graves (6.ª E2) la fundamental puede caer bajo −30 dB al final del
        # decaimiento mientras el 3.º armónico (impar, ausente si la nota real fuera 2·f_sub)
        # sigue presente y demuestra que la fundamental es f_sub.
        if k == 2:
            es_pico3, db3 = espectro.pico_relativo(3.0 * f_sub)
            if es_pico3 and db3 >= -24.0:
                return True, db
        return False, db

    def _verificar_subarmonicos(self, d, tau, valor, espectro):
        """Si f coincide con el 2.º–5.º armónico de una cuerda más grave, prefiere f/k cuando
        d'(kτ) es claramente menor que d'(τ) y el espectro muestra evidencia real de f/k."""
        f = self.sr / tau
        evidencias = []
        if valor <= APERIODICIDAD_MINIMA_SUBARMONICO:
            return tau, valor, ()
        mejor = (tau, valor)
        for k in (2, 3, 4, 5):
            if k * tau + 3 >= self.yin.tau_max:
                break
            if not any(abs(cents(f, k * objetivo)) <= COINCIDENCIA_ARMONICO_CENTS
                       for objetivo in self.objetivos):
                continue
            tau_k, valor_k = self.yin.minimo_cercano(d, k * tau)
            f_sub = self.sr / tau_k
            valido, db = self._tiene_evidencia_subarmonico(espectro, f_sub, k)
            evidencias.append((k, f_sub, valor_k, db))
            if valor_k < FACTOR_SUBARMONICO * valor and valor_k < mejor[1] and valido:
                mejor = (tau_k, valor_k)
        return mejor[0], mejor[1], tuple(evidencias)

    def _priorizar_manual(self, d, tau, valor, espectro):
        """En modo manual, si la estimación cae fuera de ±700 cents de la cuerda fijada y un
        múltiplo o divisor entero sí cae dentro con evidencia suficiente, usa ese periodo."""
        objetivo = self.objetivos[self.config.cuerda_manual - 1]
        f = self.sr / tau
        if abs(cents(f, objetivo)) <= RANGO_MANUAL_CENTS:
            return tau, valor
        candidatos = []
        for k in (2, 3, 4, 5):
            # Fundamental débil: f era un armónico de la nota real (periodo k veces mayor).
            if k * tau + 3 < self.yin.tau_max and abs(cents(f / k, objetivo)) <= RANGO_MANUAL_CENTS:
                tau_k, valor_k = self.yin.minimo_cercano(d, k * tau)
                valido, _ = self._tiene_evidencia_subarmonico(espectro, self.sr / tau_k, k)
                if valor_k <= valor + 0.05 and valido:
                    candidatos.append((tau_k, valor_k))
            # YIN tomó un periodo k veces demasiado largo.
            if tau / k > self.yin.tau_min + 1 and abs(cents(f * k, objetivo)) <= RANGO_MANUAL_CENTS:
                tau_k, valor_k = self.yin.minimo_cercano(d, tau / k)
                if valor_k <= max(UMBRAL_YIN, valor + 0.05):
                    candidatos.append((tau_k, valor_k))
        if not candidatos:
            return tau, valor
        return min(candidatos, key=lambda c: abs(cents(self.sr / c[0], objetivo)))

    # --- cuerda y estabilidad ---------------------------------------------------------
    def _medir_altura(self, frecuencia: float, nivel: float, confianza: float) -> LecturaAfinador:
        if self.config.cuerda_manual is None:
            distancias = tuple(abs(cents(frecuencia, objetivo)) for objetivo in self.objetivos)
            candidata = min(range(1, len(distancias) + 1), key=lambda cuerda: distancias[cuerda - 1])
            if (self._cuerda is not None
                    and distancias[self._cuerda - 1] <= distancias[candidata - 1] + HISTERESIS_CENTS):
                candidata = self._cuerda
            if candidata != self._cuerda:
                # Cambiar de cuerda exige confianza de entrada; la histéresis de confianza solo
                # sostiene la cuerda actual mientras decae.
                if confianza < CONFIANZA_ENTRADA:
                    return self._sostener(nivel, "insuficiente")
                # Una cuerda nueva (o el ataque de una púa) debe repetirse en varias mediciones
                # coherentes antes de cambiar el objetivo.
                previa = self._frecuencias_candidata
                if (candidata != self._candidata
                        or (previa and abs(cents(frecuencia, previa[-1])) > SALTO_NOTA_CENTS)):
                    self._candidata, self._frecuencias_candidata = candidata, []
                self._frecuencias_candidata.append(frecuencia)
                if len(self._frecuencias_candidata) < CONFIRMACIONES_CUERDA:
                    return self._sostener(nivel, "escuchando", limpiar=False)
                self._cuerda = candidata
                self._frecuencias.clear()
                self._frecuencias.extend(self._frecuencias_candidata[:-1])
                self._ema = None
            self._candidata, self._frecuencias_candidata = None, []

        objetivo = self.objetivos[self._cuerda - 1]
        # No mezclar dos notas distintas aunque el objetivo siga siendo el mismo.
        if self._frecuencias and abs(cents(frecuencia, self._frecuencias[-1])) > SALTO_NOTA_CENTS:
            self._frecuencias.clear()
            self._ema = None
        self._frecuencias.append(frecuencia)
        mediana = median(self._frecuencias)
        self._ema = mediana if self._ema is None else self._ema * 2 ** (
            ALFA_EMA * math.log2(mediana / self._ema))
        suavizada = self._ema
        desviacion = cents(suavizada, objetivo)
        recientes = list(self._frecuencias)[-MUESTRAS_AFINADA:]
        ya_afinada = (self._ultima is not None
                      and self._ultima.estado == "afinada"
                      and self._ultima.cuerda == self._cuerda)
        if ya_afinada and abs(desviacion) <= TOLERANCIA_MANTENER_CENTS:
            estado = "afinada"
        elif abs(desviacion) <= TOLERANCIA_CENTS:
            estable = (len(recientes) == MUESTRAS_AFINADA
                       and all(abs(cents(f, objetivo)) <= TOLERANCIA_CENTS for f in recientes)
                       and cents(max(recientes), min(recientes)) <= DISPERSION_AFINADA_CENTS)
            estado = "afinada" if estable else "escuchando"
        else:
            estado = "grave" if desviacion < 0 else "aguda"
        lectura = LecturaAfinador(estado, nivel, self._cuerda, suavizada, desviacion)
        self._ultima, self._desde_valida = lectura, 0
        return lectura


class _Espectro:
    """Magnitud espectral (Hann) de la ventana larga, calculada solo si se consulta."""

    NFFT = 32768

    def __init__(self, senal: np.ndarray, frecuencia_muestreo: float):
        self._senal = senal
        self._sr = frecuencia_muestreo
        self._magnitud = None

    def pico_relativo(self, frecuencia: float) -> tuple[bool, float]:
        """Devuelve (es_pico_local, dB) en ±3 % de `frecuencia`, relativo al mayor pico de 0,8·f a 8·f."""
        if self._magnitud is None:
            x = self._senal - self._senal.mean()
            nfft = max(self.NFFT, len(x))
            self._magnitud = np.abs(np.fft.rfft(x * np.hanning(len(x)), n=nfft))
            self._ancho = self._sr / nfft
        m, ancho = self._magnitud, self._ancho
        desde = max(1, int(frecuencia * 0.97 / ancho))
        hasta = int(math.ceil(frecuencia * 1.03 / ancho)) + 1
        banda = m[int(0.8 * frecuencia / ancho): int(8 * frecuencia / ancho) + 1]
        if hasta + 1 >= len(m) or hasta <= desde or not banda.size or banda.max() <= 0:
            return False, -120.0
        k = desde + int(np.argmax(m[desde:hasta]))
        es_pico = bool(m[k] > m[k - 1] and m[k] >= m[k + 1])
        db = float(20 * np.log10(max(m[k], 1e-300) / banda.max()))
        return es_pico, db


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
