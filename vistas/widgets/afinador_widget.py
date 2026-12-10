"""Panel de afinación y medidor para la tarjeta de guitarra de Ajustes."""

import math
import time

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, ObjectProperty, StringProperty

from audio.afinador import (
    INTERVALO_MEDICION_S,
    TOLERANCIA_CENTS,
    ConfiguracionAfinador,
    ControladorAfinador,
    LecturaAfinador,
    nota_detectada,
)
from audio.guia import SonidoGuia, sintetizar
from audio.salida import MezcladorSalida

from .. import tema
from ..componentes import MedidorCents, Opcion, Superficie
from . import dibujo

_ESTADOS = {
    "esperando": ("○  Esperando sonido", tema.TINTA_SUAVE),
    "escuchando": ("◉  Escuchando", tema.PRIMARIO),
    "insuficiente": ("?  Señal insuficiente", tema.TINTA_SUAVE),
    "grave": ("↑  Demasiado grave · sube la afinación", tema.DESAFINADO),
    "aguda": ("↓  Demasiado aguda · baja la afinación", tema.DESAFINADO),
    "afinada": ("✓  Cuerda afinada", tema.CORRECTO),
    "no_disponible": ("!  Micrófono no disponible", tema.ERROR),
    "ocupado": ("○  Medición en pausa · micrófono en uso", tema.TINTA_SUAVE),
    "referencia": ("♫  Referencia · medición en pausa", tema.PRIMARIO),
}
_COLA_REFERENCIA_S = 0.35


class MedidorAfinador(MedidorCents):
    """Conserva la interpolación de MedidorCents y dibuja una escala semicircular."""

    color_aguja = ListProperty(list(tema.PRIMARIO))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(color_aguja=self._redibujar)

    def redibujar(self, *args):
        self.canvas.clear()
        x, y = self.center_x, self.y + dp(24)
        radio = min(self.width / 2 - dp(37), self.height - dp(15) - dp(24))
        if radio < dp(30):
            return

        def punto(desviacion, distancia):
            angulo = math.radians(90 - desviacion * 1.8)
            return x + distancia * math.cos(angulo), y + distancia * math.sin(angulo)

        def arco(desde, hasta):
            return [coord for i in range(33)
                    for coord in punto(desde + (hasta - desde) * i / 32, radio)]

        with self.canvas:
            Color(*tema.BORDE)
            Line(points=arco(-50, 50), width=dp(2.5))
            Color(*tema.ESMERALDA)
            Line(points=arco(-self.tolerancia, self.tolerancia), width=dp(3))
            Color(*tema.TINTA_SUAVE)
            for diferencia in (-50, -25, 0, 25, 50):
                Line(points=(*punto(diferencia, radio - dp(8)), *punto(diferencia, radio - dp(3))),
                     width=dp(1))
            for diferencia, texto in ((-50, "Grave −50"), (0, "0"), (50, "+50 Aguda")):
                lx, ly = punto(diferencia, radio)
                dibujo.texto(texto, lx, ly + (dp(9) if diferencia == 0 else -dp(14)),
                             sp(11), tema.TINTA_SUAVE)
            if self.cents_mostrados is not None:
                Color(*self.color_aguja)
                extremo = punto(max(-50, min(50, self.cents_mostrados)), radio - dp(12))
                Line(points=(x, y, *extremo), width=dp(1.6), cap="round")
            Color(*tema.PRIMARIO)
            Ellipse(pos=(x - dp(4), y - dp(4)), size=(dp(8), dp(8)))


class OpcionCuerdaAfinador(Opcion):
    numero = NumericProperty(1)
    panel = ObjectProperty(None, allownone=True, rebind=True)


class AfinadorWidget(Superficie):
    abierto = BooleanProperty(False)
    afinacion = StringProperty("estandar")
    la4 = NumericProperty(440.0)
    umbral_dbfs = NumericProperty(-50.0)
    guia_sonando = BooleanProperty(False)
    microfono_ocupado = BooleanProperty(False)
    referencia_activa = BooleanProperty(False)
    manual = ObjectProperty(None, allownone=True)
    cuerda = ObjectProperty(None, allownone=True)
    notas_cuerdas = ListProperty([nota.nombre for nota in ConfiguracionAfinador().notas])
    desviacion = ObjectProperty(None, allownone=True)
    nota = StringProperty("—")
    frecuencia = StringProperty("—")
    objetivo = StringProperty("—")
    estado = StringProperty(_ESTADOS["esperando"][0])
    color_estado = ListProperty(list(tema.TINTA_SUAVE))
    error_salida = StringProperty("")
    tolerancia = TOLERANCIA_CENTS

    def __init__(self, **kwargs):
        self._evento = None
        self._controlador = None
        self._mezclador = None
        self._fin_referencia = 0.0
        self._estado_sin_captura = "no_disponible"
        super().__init__(**kwargs)
        self.bind(afinacion=self._cambiar_config, la4=self._cambiar_config,
                  umbral_dbfs=self._cambiar_config, manual=self._cambiar_config,
                  referencia_activa=self._cambiar_config, guia_sonando=self._cambiar_config)

    def abrir(self):
        self.abierto = True
        self.referencia_activa = time.monotonic() < self._fin_referencia
        self._cambiar_config()
        self._evento = Clock.schedule_interval(self._actualizar, INTERVALO_MEDICION_S)

    def cerrar(self):
        self.abierto = False
        if self._evento is not None:
            self._evento.cancel()
            self._evento = None
        self.soltar_captura()
        if self._mezclador is not None:
            self._detener_referencia(time.monotonic())
        self.referencia_activa = False
        self.manual = self.cuerda = None
        self.error_salida = ""

    def tomar_captura(self, captura):
        self.soltar_captura()
        self._controlador = ControladorAfinador(captura, self._config())
        self._mostrar(LecturaAfinador(), self._config())

    def soltar_captura(self, estado="no_disponible"):
        if self._controlador is not None:
            self._controlador.detener()
            self._controlador = None
        self._estado_sin_captura = estado
        self.microfono_ocupado = estado == "ocupado"
        self._mostrar(LecturaAfinador(estado), self._config())

    @property
    def nivel_dbfs(self):
        return self._controlador.lectura.nivel if self._controlador is not None else -120.0

    def _config(self):
        return ConfiguracionAfinador(self.afinacion, self.la4, self.umbral_dbfs, self.manual,
                                     self.referencia_activa or self.guia_sonando)

    def _cambiar_config(self, *_args):
        config = self._config()
        self.notas_cuerdas = [nota.nombre for nota in config.notas]
        if self._controlador is not None:
            self._controlador.configurar(config)
        self._mostrar(LecturaAfinador(), config)

    def seleccionar(self, cuerda):
        self.manual = cuerda
        self.cuerda = cuerda
        self._mostrar(LecturaAfinador(), self._config())

    def reproducir(self, volumen):
        if (not self.abierto or self.cuerda is None or self.referencia_activa
                or self.guia_sonando or self.microfono_ocupado):
            return
        frecuencia = self._config().frecuencias[self.cuerda - 1]
        audio = sintetizar([SonidoGuia(0.0, 0.75, (frecuencia,))], duracion_total_s=0.95)
        self.error_salida = ""
        self.referencia_activa = True
        self._mezclador = MezcladorSalida()
        self._mezclador.cargar_pista(audio.muestras, audio.frecuencia_muestreo)
        ahora = time.monotonic()
        self._fin_referencia = ahora + audio.duracion_s + 1.0
        if not self._mezclador.reproducir_pista(volumen=volumen):
            self.error_salida = "!  Salida de audio no disponible"
            self._detener_referencia(ahora)

    def _detener_referencia(self, ahora):
        self._mezclador.detener_pista()
        self._mezclador = None
        self._fin_referencia = ahora + _COLA_REFERENCIA_S

    def _actualizar(self, _dt):
        ahora = time.monotonic()
        if self._mezclador is not None:
            if not self._mezclador.pista_sonando or ahora >= self._fin_referencia:
                self._detener_referencia(ahora)
        elif self.referencia_activa and ahora >= self._fin_referencia:
            self.referencia_activa = False
        lectura = (self._controlador.lectura if self._controlador is not None
                   else LecturaAfinador(self._estado_sin_captura))
        self._mostrar(lectura, self._config())

    def _mostrar(self, lectura, config):
        estado = "referencia" if self.referencia_activa else lectura.estado
        if self.guia_sonando and not self.referencia_activa:
            estado = "ocupado"
        self.estado, color = _ESTADOS[estado]
        self.color_estado = color
        self.cuerda = self.manual or lectura.cuerda or (self.cuerda if self.abierto else None)
        objetivo = config.frecuencias[self.cuerda - 1] if self.cuerda is not None else None
        self.objetivo = self._hz(objetivo)
        frecuencia = None if config.pausa else lectura.frecuencia
        self.nota = nota_detectada(frecuencia, config).nombre if frecuencia is not None else "—"
        self.frecuencia = self._hz(frecuencia)
        self.desviacion = lectura.desviacion if frecuencia is not None else None

    @staticmethod
    def _hz(valor):
        return "—" if valor is None else f"{valor:.2f}".replace(".", ",") + " Hz"
