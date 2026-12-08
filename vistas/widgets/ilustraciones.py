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


_TEXTURA_PORTADA = None


def _textura_portada():
    global _TEXTURA_PORTADA
    if _TEXTURA_PORTADA is not None:
        return _TEXTURA_PORTADA
    ruta = tema.ILUSTRACION_PORTADA_PATH
    if not ruta:
        return None
    try:
        from kivy.core.image import Image as CoreImage
        _TEXTURA_PORTADA = CoreImage(ruta, mipmap=True).texture
    except Exception:
        _TEXTURA_PORTADA = None
    return _TEXTURA_PORTADA


class IlustracionPortada(_Ilustracion):
    """Portada glossy Neo-Frutiger Aero para la tarjeta hero de Inicio:
    monta `vistas/assets/ilustracion_portada.png` con flotación continua (`±4 dp`, `in_out_sine`),
    pulso/brillo reactivo al tocar o pasar el cursor y 4 burbujas translúcidas flotando encima.
    Se detiene por completo cuando `animar=False` (`on_leave`)."""
    animar = BooleanProperty(False)
    fase = NumericProperty(0.0)
    reaccion = NumericProperty(0.0)

    def __init__(self, **kwargs):
        self._animacion = None
        self._anim_reaccion = None
        self._hover_enlazado = False
        self._sobre = False
        super().__init__(**kwargs)
        self.bind(fase=self._redibujar, reaccion=self._redibujar)

    def _enlazar_hover(self, activar: bool):
        try:
            from kivy.core.window import Window
        except Exception:
            return
        if activar and not self._hover_enlazado:
            Window.bind(mouse_pos=self._al_mover_cursor)
            self._hover_enlazado = True
        elif not activar and self._hover_enlazado:
            Window.unbind(mouse_pos=self._al_mover_cursor)
            self._hover_enlazado = False
            self._sobre = False

    def _al_mover_cursor(self, _window, pos):
        if not self.animar or self.parent is None:
            return
        dentro = self.collide_point(*self.to_widget(*pos))
        if dentro != self._sobre:
            self._sobre = dentro
            if self._anim_reaccion is not None:
                self._anim_reaccion.cancel(self)
            objetivo = 0.55 if dentro else 0.0
            self._anim_reaccion = Animation(reaccion=objetivo, d=0.22, t="out_cubic")
            self._anim_reaccion.start(self)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            if self._anim_reaccion is not None:
                self._anim_reaccion.cancel(self)
            self.reaccion = 1.0
            destino = 0.55 if self._sobre else 0.0
            self._anim_reaccion = Animation(reaccion=destino, d=0.45, t="out_cubic")
            self._anim_reaccion.start(self)
        return super().on_touch_down(touch)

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
            self._enlazar_hover(True)
        else:
            self._enlazar_hover(False)
            if self._anim_reaccion is not None:
                self._anim_reaccion.cancel(self)
                self._anim_reaccion = None
            self.reaccion = 0.0

    def redibujar(self, *args):
        self.canvas.clear()
        w, h = self.width, self.height
        if w < dp(60) or h < dp(50):
            return
        x0, y0 = self.x, self.y
        osc = (self.fase - 0.5) * 2.0   # -1.0 .. +1.0
        flotar_y = osc * dp(4.0)
        reac = max(0.0, min(1.0, float(self.reaccion)))
        tex = _textura_portada()

        with self.canvas:
            # Halo luminoso reactivo al tocar o pasar el cursor
            if reac > 0.01:
                radio_halo = min(w, h) * (0.42 + 0.10 * reac)
                Color(*tema.con_alfa(tema.PRIMARIO_TURQUESA, 0.22 * reac))
                Ellipse(
                    pos=(self.center_x - radio_halo, self.center_y - radio_halo * 0.72 + flotar_y * 0.5),
                    size=(radio_halo * 2.0, radio_halo * 1.44),
                )
                Color(1.0, 1.0, 1.0, 0.14 * reac)
                Ellipse(
                    pos=(self.center_x - radio_halo * 0.72, self.center_y - radio_halo * 0.50 + flotar_y * 0.5),
                    size=(radio_halo * 1.44, radio_halo * 1.0),
                )

            if tex is not None and tex.width > 0 and tex.height > 0:
                # Ajustar manteniendo proporción dentro del área con ligero zoom reactivo
                escala_base = min(w / float(tex.width), (h - dp(8)) / float(tex.height))
                escala = escala_base * (1.0 + 0.035 * reac)
                iw = tex.width * escala
                ih = tex.height * escala
                ix = self.center_x - iw / 2.0
                iy = self.center_y - ih / 2.0 + flotar_y
                brillo = 1.0 + 0.06 * reac
                Color(min(1.0, brillo), min(1.0, brillo), min(1.0, brillo), 0.98)
                Rectangle(pos=(ix, iy), size=(iw, ih), texture=tex)
            else:
                # Respaldo vectorial mínimo si faltase el PNG
                Color(*tema.con_alfa(tema.SOBRE_PRIMARIO, 0.30))
                sep = min(h * 0.09, dp(10))
                base = y0 + h * 0.35 + flotar_y * 0.5
                for k in range(5):
                    Line(points=[x0 + w * 0.05, base + k * sep, x0 + w * 0.95, base + k * sep], width=dp(1.0))

            # 7 burbujas cristalinas flotando/ascendiendo a distintas velocidades
            burbujas = (
                (0.08, 0.24, dp(8.0), 0.38, 0.0, 1.0),
                (0.22, 0.72, dp(6.0), 0.34, 0.31, 1.4),
                (0.38, 0.18, dp(5.0), 0.30, 0.62, 1.8),
                (0.52, 0.82, dp(7.5), 0.36, 0.18, 1.2),
                (0.70, 0.28, dp(6.5), 0.32, 0.77, 1.6),
                (0.84, 0.78, dp(9.0), 0.38, 0.44, 0.9),
                (0.93, 0.42, dp(5.0), 0.30, 0.89, 1.5),
            )
            for bx, by, br, b_alfa, desfase, vel in burbujas:
                ciclo = (self.fase * vel + desfase) % 1.0
                # Ascenso suave y envolvente con desvanecimiento en los extremos
                y_pos = y0 + h * ((by + ciclo * 0.36) % 0.96)
                dx = math.sin((osc * vel + desfase * 2.0) * math.pi) * dp(3.0)
                fade = math.sin(min(1.0, max(0.0, (y_pos - y0) / max(1.0, h))) * math.pi)
                _burbuja(
                    x0 + w * bx + dx,
                    y_pos,
                    br * (1.0 + 0.14 * reac),
                    min(0.72, (b_alfa + 0.18 * reac) * (0.45 + 0.55 * fade)),
                )

            # 4 notas musicales luminosas pequeñas ascendiendo suavemente
            notas_flot = (
                (0.14, 0.35, dp(3.6), True, 0.05, 0.95),
                (0.34, 0.58, dp(3.2), False, 0.38, 1.25),
                (0.66, 0.48, dp(3.8), True, 0.64, 1.10),
                (0.86, 0.28, dp(3.3), False, 0.82, 1.35),
            )
            for nx_f, ny_f, nr, con_corch, desfase, vel in notas_flot:
                ciclo = (self.fase * vel + desfase) % 1.0
                ny = y0 + h * ((ny_f + ciclo * 0.28) % 0.90 + 0.05)
                nx = x0 + w * nx_f + math.cos((osc * vel + desfase * 2.0) * math.pi) * dp(3.2)
                alfa_n = (0.62 + 0.28 * reac) * (0.55 + 0.45 * math.sin(ciclo * math.pi))
                Color(*tema.con_alfa(tema.PRIMARIO_TURQUESA, alfa_n * 0.38))
                Ellipse(pos=(nx - nr * 2.4, ny - nr * 2.4), size=(nr * 4.8, nr * 4.8))
                _nota(
                    nx,
                    ny,
                    nr,
                    (1.0, 1.0, 1.0, min(0.95, alfa_n)),
                    plica=True,
                    arriba=True,
                    grosor=dp(1.2),
                    corchete=con_corch,
                )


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

