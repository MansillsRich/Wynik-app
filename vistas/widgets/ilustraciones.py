"""
Ilustraciones y medidores visuales Neo-Frutiger Aero de Wynik dibujados con el canvas de Kivy.

- `DibujoInstrumento`: guitarra, piano, flauta o partitura en pequeño.
- `OrbeInstrumento`: esfera cristalina con reflejo especular e icono de instrumento (biblioteca).
- `IlustracionPortada`: pentagrama fluido con notas, burbujas translúcidas, guitarra y teclado
  para la tarjeta hero de Inicio. Flota suavemente (`±3 dp`, `3.4 s`, `in_out_sine`) solo mientras
  `animar` es True (`on_leave` la detiene por completo).
- `MedidorNivelMicrofono`: medidor `dBFS` en vivo (`-60` a `0 dBFS`) para Ajustes.
"""

import math

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import (
    Color,
    Ellipse,
    Line,
    PopMatrix,
    PushMatrix,
    Rectangle,
    Rotate,
    RoundedRectangle,
)
from kivy.metrics import dp, sp
from kivy.properties import (
    BooleanProperty,
    ListProperty,
    NumericProperty,
    ObjectProperty,
    StringProperty,
)
from kivy.uix.widget import Widget

from .. import tema
from ..componentes import TarjetaPulsable, textura_degradado
from . import dibujo


class TarjetaPartituraAero(TarjetaPulsable):
    """Tarjeta vítrea de partitura para *Mis partituras* (`ElegirPartituraScreen`)."""
    titulo = StringProperty("")
    detalle = StringProperty("")
    existe = BooleanProperty(True)
    instrumento = StringProperty("partitura")
    tiene_progreso = BooleanProperty(False)
    precision = NumericProperty(0.0)
    texto_ultima_practica = StringProperty("Sin practicar")
    al_borrar = ObjectProperty(None, allownone=True)


def _nota(cx, cy, r, color, plica=True, arriba=True, grosor=None, corchete=False):
    """Cabeza de nota inclinada con plica opcional y corchete simple."""
    Color(*color)
    PushMatrix()
    Rotate(angle=-20, origin=(cx, cy))
    Ellipse(pos=(cx - r * 1.25, cy - r * 0.9), size=(r * 2.5, r * 1.8))
    PopMatrix()
    if plica:
        w = grosor or max(1.0, r * 0.22)
        x = cx + r * 1.12 if arriba else cx - r * 1.12
        y_fin = cy + (r * 5.8 if arriba else -r * 5.8)
        Line(points=[x, cy, x, y_fin], width=w)
        if corchete and arriba:
            Line(
                points=[
                    x,
                    y_fin,
                    x + r * 1.6,
                    y_fin - r * 1.3,
                    x + r * 1.3,
                    y_fin - r * 2.7,
                ],
                width=w,
            )


def _burbuja(cx, cy, r, alfa_base=0.26):
    """Burbuja translúcida Frutiger Aero con aro exterior y brillo especular."""
    if r < dp(2):
        return
    Color(1.0, 1.0, 1.0, alfa_base * 0.35)
    Ellipse(pos=(cx - r, cy - r), size=(r * 2, r * 2))
    Color(1.0, 1.0, 1.0, alfa_base)
    Line(circle=(cx, cy, r), width=max(0.8, dp(0.9)))
    # Reflejo superior izquierdo
    r_brillo = max(dp(1.2), r * 0.26)
    Color(1.0, 1.0, 1.0, min(0.85, alfa_base * 2.2))
    Ellipse(
        pos=(cx - r * 0.52 - r_brillo / 2, cy + r * 0.38 - r_brillo / 2),
        size=(r_brillo * 1.3, r_brillo * 0.9),
    )


class _Ilustracion(Widget):
    color = ListProperty(list(tema.PRIMARIO))

    def __init__(self, **kwargs):
        self._redibujar = Clock.create_trigger(self.redibujar, -1)
        super().__init__(**kwargs)
        self.bind(pos=self._redibujar, size=self._redibujar, color=self._redibujar)

    def redibujar(self, *args):
        pass


class DibujoInstrumento(_Ilustracion):
    instrumento = StringProperty("partitura")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(instrumento=self._redibujar)

    def redibujar(self, *args):
        self.canvas.clear()
        lado = min(self.width, self.height)
        if lado < dp(14):
            return
        x0, y0 = self.center_x - lado / 2, self.center_y - lado / 2
        with self.canvas:
            self.dibujar_en(x0, y0, lado, self.color)

    def dibujar_en(self, x0, y0, lado, color):
        metodo = getattr(self, f"_{self.instrumento}", self._partitura)
        metodo(x0, y0, lado, color)

    @staticmethod
    def _guitarra(x0, y0, s, c):
        blanco_cristal = (0.96, 0.99, 1.0, 0.92)
        PushMatrix()
        Rotate(angle=-35, origin=(x0 + s / 2, y0 + s / 2))
        Color(*c)
        Ellipse(pos=(x0 + s * 0.22, y0 + s * 0.04), size=(s * 0.46, s * 0.40))
        Ellipse(pos=(x0 + s * 0.27, y0 + s * 0.33), size=(s * 0.36, s * 0.31))
        RoundedRectangle(
            pos=(x0 + s * 0.465, y0 + s * 0.55),
            size=(s * 0.07, s * 0.36),
            radius=[s * 0.02],
        )
        RoundedRectangle(
            pos=(x0 + s * 0.44, y0 + s * 0.86),
            size=(s * 0.12, s * 0.12),
            radius=[s * 0.03],
        )
        Color(*blanco_cristal)
        Ellipse(pos=(x0 + s * 0.43, y0 + s * 0.36), size=(s * 0.14, s * 0.14))
        Rectangle(pos=(x0 + s * 0.40, y0 + s * 0.15), size=(s * 0.20, s * 0.035))
        Color(0.96, 0.99, 1.0, 0.72)
        for k in (-1, 0, 1):
            Line(
                points=[
                    x0 + s * (0.5 + 0.018 * k),
                    y0 + s * 0.17,
                    x0 + s * (0.5 + 0.018 * k),
                    y0 + s * 0.95,
                ],
                width=max(0.6, s * 0.006),
            )
        PopMatrix()

    @staticmethod
    def _piano(x0, y0, s, c):
        blanco_cristal = (0.97, 0.995, 1.0, 0.95)
        ancho, alto = s * 0.88, s * 0.60
        x, y = x0 + (s - ancho) / 2, y0 + (s - alto) / 2
        Color(*c)
        RoundedRectangle(
            pos=(x - s * 0.03, y - s * 0.03),
            size=(ancho + s * 0.06, alto + s * 0.06),
            radius=[s * 0.07],
        )
        Color(*blanco_cristal)
        n = 7
        w = ancho / n
        for i in range(n):
            RoundedRectangle(
                pos=(x + i * w + s * 0.008, y),
                size=(w - s * 0.016, alto),
                radius=[0, 0, s * 0.02, s * 0.02],
            )
        Color(*c)
        for i in (1, 2, 4, 5, 6):
            Rectangle(pos=(x + i * w - w * 0.3, y + alto * 0.4), size=(w * 0.6, alto * 0.6))

    @staticmethod
    def _flauta(x0, y0, s, c):
        PushMatrix()
        Rotate(angle=35, origin=(x0 + s / 2, y0 + s / 2))
        Color(*c)
        RoundedRectangle(
            pos=(x0 + s * 0.05, y0 + s * 0.45),
            size=(s * 0.9, s * 0.1),
            radius=[s * 0.05],
        )
        Color(0.97, 0.995, 1.0, 0.92)
        for i in range(5):
            Ellipse(
                pos=(x0 + s * (0.32 + i * 0.11), y0 + s * 0.475),
                size=(s * 0.05, s * 0.05),
            )
        PopMatrix()

    @staticmethod
    def _partitura(x0, y0, s, c):
        Color(*tema.con_alfa(c, 0.55))
        for k in range(5):
            y = y0 + s * (0.3 + 0.1 * k)
            Line(points=[x0 + s * 0.05, y, x0 + s * 0.95, y], width=max(0.8, s * 0.012))
        _nota(x0 + s * 0.32, y0 + s * 0.35, s * 0.065, c)
        _nota(x0 + s * 0.62, y0 + s * 0.50, s * 0.065, c)


class OrbeInstrumento(_Ilustracion):
    """Orbe cristalino Frutiger Aero con icono de instrumento para tarjetas de biblioteca."""
    instrumento = StringProperty("partitura")
    existe = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(instrumento=self._redibujar, existe=self._redibujar)

    def redibujar(self, *args):
        self.canvas.clear()
        d = min(self.width, self.height)
        if d < dp(20):
            return
        x0, y0 = self.center_x - d / 2, self.center_y - d / 2
        es_guitarra = self.instrumento == "guitarra"
        c_arriba = (
            (0.83, 0.97, 0.92, 0.95)
            if (self.existe and es_guitarra)
            else (0.83, 0.95, 0.98, 0.95)
            if self.existe
            else tema.NEUTRO_SUAVE
        )
        c_abajo = (
            (0.66, 0.91, 0.83, 0.95)
            if (self.existe and es_guitarra)
            else (0.67, 0.88, 0.94, 0.95)
            if self.existe
            else tema.NEUTRO_SUAVE
        )
        borde_orbe = (
            tema.con_alfa(tema.ESMERALDA if es_guitarra else tema.PRIMARIO_AQUA, 0.50)
            if self.existe
            else tema.BORDE_CONTROL
        )
        tinta_icono = tema.PRIMARIO if self.existe else tema.NEUTRO
        tex = textura_degradado(c_arriba, c_abajo, "vertical")

        with self.canvas:
            # Sombra fría suave bajo el orbe
            Color(*tema.SOMBRA)
            Ellipse(pos=(x0, y0 - dp(1.5)), size=(d, d))
            # Esfera degradada
            if tex is not None:
                Color(1.0, 1.0, 1.0, 1.0)
                Ellipse(pos=(x0, y0), size=(d, d), texture=tex)
            else:
                Color(*c_arriba)
                Ellipse(pos=(x0, y0), size=(d, d))
            # Reflejo especular curvo superior
            Color(1.0, 1.0, 1.0, 0.62)
            Ellipse(
                pos=(x0 + d * 0.16, y0 + d * 0.54),
                size=(d * 0.68, d * 0.36),
            )
            # Dibujo del instrumento centrado
            tam_icono = d * 0.60
            ix = self.center_x - tam_icono / 2
            iy = self.center_y - tam_icono / 2
            metodo = getattr(DibujoInstrumento, f"_{self.instrumento}", DibujoInstrumento._partitura)
            metodo(ix, iy, tam_icono, tinta_icono)
            # Aro exterior cristalino + destello puntual
            Color(*borde_orbe)
            Line(circle=(self.center_x, self.center_y, d / 2 - dp(0.6)), width=dp(1))
            Color(1.0, 1.0, 1.0, 0.82)
            Ellipse(
                pos=(x0 + d * 0.22, y0 + d * 0.72),
                size=(d * 0.12, d * 0.08),
            )


class IlustracionPortada(_Ilustracion):
    """Composición Neo-Frutiger Aero para la tarjeta hero de Inicio:
    pentagrama curvo, notas musicales flotantes, burbujas translúcidas, guitarra y teclado."""
    animar = BooleanProperty(False)
    fase = NumericProperty(0.0)

    def __init__(self, **kwargs):
        self._animacion = None
        super().__init__(**kwargs)
        self.bind(fase=self._redibujar)

    def on_animar(self, *args):
        if self._animacion is not None:
            self._animacion.cancel(self)
            self._animacion = None
        if self.animar:
            mitad = tema.DURACION_FLOTACION / 2.0
            self._animacion = (
                Animation(fase=1.0, d=mitad, t="in_out_sine")
                + Animation(fase=0.0, d=mitad, t="in_out_sine")
            )
            self._animacion.repeat = True
            self._animacion.start(self)

    def redibujar(self, *args):
        self.canvas.clear()
        w, h = self.width, self.height
        if w < dp(80) or h < dp(60):
            return
        x0, y0 = self.x, self.y
        claro = tema.con_alfa(tema.SOBRE_PRIMARIO, 0.22)
        medio = tema.con_alfa(tema.SOBRE_PRIMARIO, 0.56)
        fuerte = tema.con_alfa(tema.SOBRE_PRIMARIO, 0.92)
        aqua_halo = tema.con_alfa(tema.SOBRE_PRIMARIO, 0.12)
        osc = (self.fase - 0.5) * 2.0  # -1.0 .. +1.0 (flotación ±3 dp)

        with self.canvas:
            # Onda especular curva suave en el fondo del hero
            Color(1.0, 1.0, 1.0, 0.07)
            Ellipse(
                pos=(x0 - w * 0.15, y0 + h * 0.48),
                size=(w * 1.25, h * 0.95),
            )
            # Pentagrama ondulado suave
            sep = min(h * 0.072, dp(9.5))
            base = y0 + h * 0.46
            tramos = 16
            Color(*claro)
            for k in range(5):
                pts = []
                yk = base + k * sep
                for t_idx in range(tramos + 1):
                    u = t_idx / tramos
                    px = x0 + w * u
                    py = yk + math.sin(u * math.pi * 1.6 - 0.4) * sep * 0.65
                    pts.extend((px, py))
                Line(points=pts, width=dp(0.95))

            # Burbujas translúcidas Frutiger Aero con flotación suave
            burbujas = (
                (0.08, 0.80, dp(7), 0.30, 0.0),
                (0.35, 0.86, dp(5.5), 0.26, 0.4),
                (0.49, 0.24, dp(6.5), 0.28, 0.8),
                (0.88, 0.84, dp(8.5), 0.30, 0.2),
                (0.94, 0.46, dp(4.5), 0.24, 0.6),
            )
            for bx, by, br, b_alfa, desfase in burbujas:
                dy = math.sin((osc * 0.5 + desfase) * math.pi) * dp(2.4)
                _burbuja(x0 + w * bx, y0 + h * by + dy, br, b_alfa)

            # Notas flotantes (±3 dp)
            r = max(dp(3.8), sep * 0.58)
            notas_cfg = (
                (0.11, 0.5, True, False),
                (0.24, 2.5, True, True),
                (0.39, 4.2, False, True),
                (0.76, 3.8, True, True),
                (0.90, 2.2, False, False),
            )
            for i, (fx, paso, es_fuerte, con_corchete) in enumerate(notas_cfg):
                ang = (osc * 0.5 + i * 0.23) * math.pi
                desplaz = math.sin(ang) * dp(3.0)
                nx = x0 + w * fx
                ny = base + paso * sep * 0.55 + desplaz
                Color(*aqua_halo)
                Ellipse(pos=(nx - r * 2.1, ny - r * 2.1), size=(r * 4.2, r * 4.2))
                _nota(
                    nx,
                    ny,
                    r,
                    fuerte if es_fuerte else medio,
                    grosor=dp(1.3),
                    corchete=con_corchete,
                )

            # Teclado cristalino abajo a la derecha
            kx, ky = x0 + w * 0.58, y0 + h * 0.07
            kw, kh = w * 0.39, h * 0.29
            n = 9
            tw = kw / n
            Color(1.0, 1.0, 1.0, 0.22)
            RoundedRectangle(
                pos=(kx - dp(3), ky - dp(3)),
                size=(kw + dp(6), kh + dp(6)),
                radius=[dp(7)],
            )
            Color(*fuerte)
            for i in range(n):
                RoundedRectangle(
                    pos=(kx + i * tw + dp(0.7), ky),
                    size=(tw - dp(1.4), kh),
                    radius=[0, 0, dp(3), dp(3)],
                )
            Color(*tema.PRIMARIO_OSCURO)
            for i in (1, 2, 4, 5, 6, 8):
                Rectangle(
                    pos=(kx + i * tw - tw * 0.28, ky + kh * 0.42),
                    size=(tw * 0.56, kh * 0.58),
                )

            # Guitarra cristalina inclinada en el centro-derecha
            s = min(w * 0.44, h * 0.96)
            gx, gy = x0 + w * 0.26, y0 - s * 0.04 + osc * dp(1.5)
            PushMatrix()
            Rotate(angle=-32, origin=(gx + s / 2, gy + s / 2))
            Color(1.0, 1.0, 1.0, 0.20)
            Ellipse(pos=(gx + s * 0.23, gy + s * 0.03), size=(s * 0.46, s * 0.40))
            Color(*fuerte)
            Ellipse(pos=(gx + s * 0.25, gy + s * 0.05), size=(s * 0.42, s * 0.36))
            Ellipse(pos=(gx + s * 0.29, gy + s * 0.31), size=(s * 0.34, s * 0.29))
            RoundedRectangle(
                pos=(gx + s * 0.44, gy + s * 0.55),
                size=(s * 0.08, s * 0.40),
                radius=[s * 0.02],
            )
            RoundedRectangle(
                pos=(gx + s * 0.42, gy + s * 0.89),
                size=(s * 0.12, s * 0.11),
                radius=[s * 0.03],
            )
            Color(*tema.PRIMARIO)
            Ellipse(pos=(gx + s * 0.405, gy + s * 0.32), size=(s * 0.11, s * 0.11))
            Rectangle(pos=(gx + s * 0.39, gy + s * 0.14), size=(s * 0.14, s * 0.03))
            Color(*tema.con_alfa(tema.PRIMARIO, 0.65))
            for k in (-1, 0, 1):
                Line(
                    points=[
                        gx + s * (0.48 + 0.016 * k),
                        gy + s * 0.15,
                        gx + s * (0.48 + 0.016 * k),
                        gy + s * 0.95,
                    ],
                    width=dp(0.6),
                )
            PopMatrix()

            # Gota ámbar característica del isotipo sobre las notas
            gy_gota = base + 5.2 * sep + osc * dp(2.2)
            Color(*tema.con_alfa(tema.ACENTO, 0.32))
            Ellipse(pos=(x0 + w * 0.40 - dp(7), gy_gota - dp(7)), size=(dp(14), dp(14)))
            Color(*tema.ACENTO)
            Ellipse(pos=(x0 + w * 0.40 - dp(4), gy_gota - dp(4)), size=(dp(8), dp(8)))
            Color(1.0, 1.0, 1.0, 0.75)
            Ellipse(pos=(x0 + w * 0.40 - dp(2.2), gy_gota + dp(0.5)), size=(dp(2.5), dp(2.0)))


class MedidorNivelMicrofono(Widget):
    """Medidor visual `dBFS` en vivo (`-60` a `0 dBFS`) para la tarjeta *Micrófono* de Ajustes.
    Muestra barra líquida continua hasta `-25 dBFS`, segmentos luminosos en `-25..0 dBFS`,
    marca del umbral activo y escala inferior (`-60`, `-40`, `-20`, `-10`, `0 dBFS`)."""
    nivel_dbfs = NumericProperty(-60.0)
    umbral_dbfs = NumericProperty(-50.0)

    MIN_DB = -60.0
    MAX_DB = 0.0

    def __init__(self, **kwargs):
        self._redibujar = Clock.create_trigger(self.redibujar, -1)
        super().__init__(**kwargs)
        self.bind(
            pos=self._redibujar,
            size=self._redibujar,
            nivel_dbfs=self._redibujar,
            umbral_dbfs=self._redibujar,
        )

    def _fraccion(self, db: float) -> float:
        clamped = max(self.MIN_DB, min(self.MAX_DB, float(db)))
        return (clamped - self.MIN_DB) / (self.MAX_DB - self.MIN_DB)

    def redibujar(self, *args):
        self.canvas.clear()
        if self.width < dp(80) or self.height < dp(24):
            return
        margen_x = dp(4)
        x0 = self.x + margen_x
        ancho = self.width - 2 * margen_x
        alto_pista = dp(11)
        y_pista = self.top - alto_pista - dp(3)

        frac_nivel = self._fraccion(self.nivel_dbfs)
        frac_corte_seg = self._fraccion(-25.0)  # desde -25 dBFS empieza el tramo segmentado
        tex_liquido = textura_degradado(tema.PRIMARIO_AQUA, tema.ESMERALDA, "horizontal")

        with self.canvas:
            # Pista base translúcida
            Color(*tema.SUPERFICIE_2)
            RoundedRectangle(
                pos=(x0, y_pista),
                size=(ancho, alto_pista),
                radius=[alto_pista / 2],
            )
            Color(*tema.BORDE)
            Line(
                rounded_rectangle=(x0, y_pista, ancho, alto_pista, alto_pista / 2),
                width=dp(0.9),
            )

            # Tramo continuo líquido (-60 .. min(nivel, -25 dBFS))
            frac_continuo = min(frac_nivel, frac_corte_seg)
            ancho_continuo = ancho * frac_continuo
            if ancho_continuo > dp(2):
                w_barra = max(alto_pista, ancho_continuo)
                if tex_liquido is not None:
                    Color(1.0, 1.0, 1.0, 1.0)
                    RoundedRectangle(
                        pos=(x0, y_pista),
                        size=(w_barra, alto_pista),
                        radius=[alto_pista / 2],
                        texture=tex_liquido,
                    )
                else:
                    Color(*tema.ESMERALDA)
                    RoundedRectangle(
                        pos=(x0, y_pista),
                        size=(w_barra, alto_pista),
                        radius=[alto_pista / 2],
                    )
                Color(1.0, 1.0, 1.0, 0.30)
                RoundedRectangle(
                    pos=(x0 + dp(3), y_pista + alto_pista * 0.56),
                    size=(max(dp(2), w_barra - dp(6)), alto_pista * 0.28),
                    radius=[alto_pista * 0.14],
                )

            # Cápsulas segmentadas en la mitad derecha (-25 .. 0 dBFS)
            n_seg = 12
            x_seg_ini = x0 + ancho * frac_corte_seg + dp(3)
            ancho_seg_total = max(0.0, (x0 + ancho - dp(4)) - x_seg_ini)
            if ancho_seg_total > dp(24):
                paso = ancho_seg_total / n_seg
                w_capsula = max(dp(2.5), paso * 0.62)
                h_capsula = alto_pista - dp(3)
                y_capsula = y_pista + dp(1.5)
                for idx in range(n_seg):
                    db_seg = -25.0 + (idx + 0.5) * (25.0 / n_seg)
                    encendido = self.nivel_dbfs >= db_seg
                    if not encendido:
                        Color(*tema.con_alfa(tema.BORDE_CONTROL, 0.45))
                    elif db_seg >= -3.5:
                        Color(*tema.ERROR)
                    elif db_seg >= -10.0:
                        Color(*tema.ACENTO)
                    else:
                        Color(*tema.ESMERALDA)
                    sx = x_seg_ini + idx * paso
                    RoundedRectangle(
                        pos=(sx, y_capsula),
                        size=(w_capsula, h_capsula),
                        radius=[min(dp(2), w_capsula / 2)],
                    )

            # Marca vertical discreta del umbral activo
            x_umbral = x0 + ancho * self._fraccion(self.umbral_dbfs)
            Color(*tema.con_alfa(tema.PRIMARIO_OSCURO, 0.45))
            Line(
                points=[x_umbral, y_pista - dp(2), x_umbral, y_pista + alto_pista + dp(2)],
                width=dp(1),
            )

            # Escala inferior (-60, -40, -20, -10, 0 dBFS)
            y_txt = self.y + dp(6)
            tam_txt = sp(10.5)
            marcas = (
                (-60.0, "-60", "izquierda"),
                (-40.0, "-40", "centro"),
                (-20.0, "-20", "centro"),
                (-10.0, "-10", "centro"),
                (0.0, "0 dBFS", "derecha"),
            )
            for db_val, etiqueta, ancla in marcas:
                mx = x0 + ancho * self._fraccion(db_val)
                dibujo.texto(etiqueta, mx, y_txt, tam_txt, tema.TINTA_TENUE, ancla=ancla)

