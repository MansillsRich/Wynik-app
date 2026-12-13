"""Vista y widgets vectoriales Neo-Frutiger Aero del afinador de guitarra de 6 cuerdas.

- `MedidorAfinador`: dial semicircular de vidrio (-20..+20 cents) con sector dinámico, aguja
  con halo, cápsula vítrea de desviación y check esmeralda glossy al afinar.
- `ClavijeroGuitarraWidget`: clavijero 3+3 de madera cálida con clavijas perladas, cuerdas
  metálicas y orbes glossy por cuerda (inactivo / activo aqua / afinada esmeralda).
- `SwitchAutoAfinador`: interruptor gel aqua → esmeralda para AUTO ON / OFF.
- `AfinadorWidget`: solo consume `LecturaAfinador` (sin DSP en la vista).
"""

import math
import time

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, Mesh, RoundedRectangle, Triangle
from kivy.metrics import dp, sp
from kivy.properties import (
    BooleanProperty,
    ListProperty,
    NumericProperty,
    ObjectProperty,
    StringProperty,
)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.widget import Widget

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

try:  # degradados cacheados (sin ventana OpenGL devuelve None y se usa color plano)
    from ..componentes import textura_degradado
except ImportError:  # pragma: no cover - entornos de prueba sin componentes completos
    def textura_degradado(*_args, **_kwargs):
        return None

# Acentos del afinador sobre vidrio claro (alto contraste, siempre acompañados de símbolo/texto).
_AMBAR = (0.957, 0.537, 0.090, 1.0)          # sector y cápsula al afinar
_AMBAR_TEXTO = (0.780, 0.400, 0.020, 1.0)    # texto ámbar legible sobre blanco
_ESMERALDA_VIVO = (0.063, 0.788, 0.482, 1.0)
_ESMERALDA_TEXTO = (0.035, 0.560, 0.330, 1.0)

_ESTADOS = {
    "esperando": ("Toca una cuerda", tema.TINTA_SUAVE),
    "escuchando": ("Escuchando…", tema.PRIMARIO),
    "insuficiente": ("Señal débil · toca más fuerte", tema.TINTA_SUAVE),
    "grave": ("Subir tensión", _AMBAR_TEXTO),
    "aguda": ("Bajar tensión", _AMBAR_TEXTO),
    "afinada": ("✓  Cuerda afinada", _ESMERALDA_TEXTO),
    "no_disponible": ("Micrófono no disponible", tema.ERROR),
    "ocupado": ("Micrófono en uso", tema.TINTA_SUAVE),
    "referencia": ("♫  Tono de referencia", tema.PRIMARIO),
}

_COLA_REFERENCIA_S = 0.35
_COLA_CONFIRMACION_S = 0.35
_REARME_SILENCIO_S = 1.4

# Rango visual del arco semicircular del dial (en cents).
_RANGO_ARCO_CENTS = 20.0
_ANGULO_MEDIO_GRADOS = 56.0
_MARCAS_ARCO = (-20, -16, -12, -7, -3, 0, 3, 7, 12, 16, 20)
_ZONA_CENTRAL_CENTS = 3.0


def _etiqueta_nota(nombre: str) -> str:
    """Devuelve el nombre de la nota sin dígito de octava (ej. 'E2' -> 'E', 'E♭2' -> 'E♭')."""
    if not nombre or nombre == "—":
        return "—"
    limpio = nombre.rstrip("0123456789-")
    return limpio or nombre


def _elipse_degradada(x, y, w, h, arriba, abajo):
    """Elipse con degradado vertical cacheado (o color plano sin ventana)."""
    tex = textura_degradado(arriba, abajo, "vertical")
    if tex is not None:
        Color(1.0, 1.0, 1.0, 1.0)
        Ellipse(pos=(x, y), size=(w, h), texture=tex)
    else:
        Color(*[(a + b) / 2.0 for a, b in zip(arriba, abajo)])
        Ellipse(pos=(x, y), size=(w, h))


class SwitchAutoAfinador(ButtonBehavior, Widget):
    """Interruptor gel Neo-Frutiger Aero para alternar AUTO ON / OFF."""

    activo = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._redibujar, size=self._redibujar, activo=self._redibujar)
        Clock.schedule_once(self._redibujar, 0)

    def _redibujar(self, *_args):
        self.canvas.clear()
        if self.width < dp(20) or self.height < dp(14):
            return
        w, h = self.width, self.height
        x, y = self.x, self.y
        r = h / 2.0
        margen = dp(3)
        diam = max(dp(10), h - 2 * margen)
        kx = (x + w - margen - diam) if self.activo else (x + margen)
        ky = y + margen

        with self.canvas:
            # Sombra fría bajo la píldora
            Color(*tema.SOMBRA)
            RoundedRectangle(pos=(x, y - dp(1.5)), size=(w, h), radius=[r])
            # Pista: gel aqua → esmeralda (ON) o vidrio celeste (OFF)
            tex = textura_degradado(tema.PRIMARIO_AQUA, tema.ESMERALDA, "horizontal") if self.activo else None
            if tex is not None:
                Color(1.0, 1.0, 1.0, 1.0)
                RoundedRectangle(pos=(x, y), size=(w, h), radius=[r], texture=tex)
            else:
                Color(*(tema.ESMERALDA if self.activo else (0.80, 0.90, 0.93, 0.92)))
                RoundedRectangle(pos=(x, y), size=(w, h), radius=[r])
            # Banda especular superior
            Color(1.0, 1.0, 1.0, 0.38 if self.activo else 0.55)
            RoundedRectangle(pos=(x + dp(3), y + h * 0.52), size=(max(dp(4), w - dp(6)), h * 0.38),
                             radius=[r * 0.55])
            # Borde cristalino
            Color(*(tema.con_alfa(tema.SOBRE_PRIMARIO, 0.70) if self.activo else tema.BORDE_CONTROL))
            Line(rounded_rectangle=(x, y, w, h, r), width=dp(1.1))
            # Perilla perlada
            Color(0.02, 0.20, 0.25, 0.22)
            Ellipse(pos=(kx, ky - dp(1.2)), size=(diam, diam))
            _elipse_degradada(kx, ky, diam, diam, (1.0, 1.0, 1.0, 1.0), (0.88, 0.95, 0.97, 1.0))
            Color(1.0, 1.0, 1.0, 0.9)
            Ellipse(pos=(kx + diam * 0.22, ky + diam * 0.56), size=(diam * 0.56, diam * 0.28))


class MedidorAfinador(MedidorCents):
    """Dial semicircular de vidrio (-20..+20 cents) con sector dinámico, aguja con halo y check."""

    color_aguja = ListProperty(list(_AMBAR))
    afinada = BooleanProperty(False)
    estado_clave = StringProperty("esperando")
    texto_guia = StringProperty("Toca una cuerda")
    nota_texto = StringProperty("—")
    frecuencia_texto = StringProperty("—")
    cents_reales = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(
            color_aguja=self._redibujar,
            afinada=self._redibujar,
            estado_clave=self._redibujar,
            texto_guia=self._redibujar,
            nota_texto=self._redibujar,
            frecuencia_texto=self._redibujar,
            cents_reales=self._redibujar,
        )

    def _angulo_rad(self, valor_cents: float) -> float:
        limitado = max(-_RANGO_ARCO_CENTS, min(_RANGO_ARCO_CENTS, float(valor_cents)))
        grados = 90.0 - (limitado / _RANGO_ARCO_CENTS) * _ANGULO_MEDIO_GRADOS
        return math.radians(grados)

    def geometria(self):
        """(cx, cy, radio) del dial: ocupa todo el espacio disponible y queda centrado."""
        seno_borde = math.sin(math.radians(_ANGULO_MEDIO_GRADOS))
        cabecera = dp(62)   # check / texto guía + triángulo + etiquetas sobre el arco
        pie = dp(12)
        radio_w = (self.width - dp(20)) / (2.0 * seno_borde) - dp(30)
        radio_h = self.height - cabecera - pie
        radio = max(dp(56), min(radio_w, radio_h, dp(300)))
        usado = cabecera + radio + pie
        cy = self.top - max(0.0, (self.height - usado) / 2.0) - cabecera - radio
        return self.center_x, cy, radio

    def redibujar(self, *_args):
        self.canvas.clear()
        if self.width < dp(140) or self.height < dp(120):
            return

        cx, cy, radio = self.geometria()
        r_interno = radio * 0.44

        def punto(valor_cents, distancia):
            ang = self._angulo_rad(valor_cents)
            return cx + distancia * math.cos(ang), cy + distancia * math.sin(ang)

        def arco(desde, hasta, distancia, pasos=48):
            pts = []
            for i in range(pasos + 1):
                pts.extend(punto(desde + (hasta - desde) * i / pasos, distancia))
            return pts

        def sector(desde, hasta, r0, r1, color, alfa):
            pasos = max(6, int(abs(hasta - desde) * 1.6))
            verts, indices = [], []
            for i in range(pasos + 1):
                v = desde + (hasta - desde) * i / pasos
                x0, y0 = punto(v, r0)
                x1, y1 = punto(v, r1)
                verts.extend((x0, y0, 0.0, 0.0, x1, y1, 0.0, 0.0))
                indices.extend((2 * i, 2 * i + 1))
            Color(color[0], color[1], color[2], alfa)
            Mesh(vertices=verts, indices=indices, mode="triangle_strip")

        estado = self.estado_clave
        en_afinado = self.afinada or estado == "afinada"
        desafinada = estado in ("grave", "aguda")
        tiene_aguja = self.cents_mostrados is not None
        ancho_banda = max(dp(8), radio * 0.055)

        with self.canvas:
            # 1. Cuenco vítreo translúcido bajo el arco (da cuerpo al dial sobre el vidrio)
            sector(-_RANGO_ARCO_CENTS, _RANGO_ARCO_CENTS, r_interno, radio + ancho_banda / 2,
                   (1.0, 1.0, 1.0), 0.22)

            # 2. Sector dinámico: ámbar desde 0 hacia la aguja / esmeralda al clavar en 0
            if tiene_aguja and not en_afinado:
                v_aguja = max(-_RANGO_ARCO_CENTS, min(_RANGO_ARCO_CENTS, float(self.cents_mostrados)))
                if abs(v_aguja) >= 0.4:
                    tramo = radio - r_interno
                    for f0, f1, alfa in ((0.0, 0.45, 0.10), (0.45, 0.80, 0.20), (0.80, 1.0, 0.34)):
                        sector(0.0, v_aguja, r_interno + tramo * f0, r_interno + tramo * f1, _AMBAR, alfa)
            elif en_afinado:
                sector(-_ZONA_CENTRAL_CENTS, _ZONA_CENTRAL_CENTS, r_interno, radio, _ESMERALDA_VIVO, 0.22)

            # 3. Arco de vidrio: banda blanca translúcida + filetes petróleo + reflejo superior
            Color(*tema.SOMBRA)
            Line(points=arco(-_RANGO_ARCO_CENTS, _RANGO_ARCO_CENTS, radio - dp(1.5)),
                 width=ancho_banda / 2 + dp(1.5), cap="round")
            Color(1.0, 1.0, 1.0, 0.86)
            Line(points=arco(-_RANGO_ARCO_CENTS, _RANGO_ARCO_CENTS, radio),
                 width=ancho_banda / 2, cap="round")
            Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.30))
            Line(points=arco(-_RANGO_ARCO_CENTS, _RANGO_ARCO_CENTS, radio + ancho_banda / 2),
                 width=dp(1.0))
            Line(points=arco(-_RANGO_ARCO_CENTS, _RANGO_ARCO_CENTS, radio - ancho_banda / 2),
                 width=dp(1.0))
            Color(1.0, 1.0, 1.0, 0.95)
            Line(points=arco(-_RANGO_ARCO_CENTS * 0.92, _RANGO_ARCO_CENTS * 0.92,
                             radio + ancho_banda * 0.22), width=dp(1.0))

            # 4. Zona central esmeralda brillante (±3 cents)
            Color(*tema.con_alfa(_ESMERALDA_VIVO, 0.95 if en_afinado else 0.62))
            Line(points=arco(-_ZONA_CENTRAL_CENTS, _ZONA_CENTRAL_CENTS, radio, pasos=10),
                 width=ancho_banda / 2, cap="none")

            # 5. Marcas nítidas en tinta petróleo + etiquetas
            for marca in _MARCAS_ARCO:
                largo = ancho_banda * (0.95 if marca == 0 else 0.7)
                p_in = punto(marca, radio - largo)
                p_out = punto(marca, radio + largo)
                Color(*tema.con_alfa(tema.PRIMARIO_OSCURO, 0.85 if marca == 0 else 0.62))
                Line(points=(*p_in, *p_out), width=dp(1.6 if marca == 0 else 1.2))
                if marca != 0:
                    lx, ly = punto(marca, radio + ancho_banda / 2 + dp(14))
                    dibujo.texto(f"+{marca}" if marca > 0 else str(marca), lx, ly, sp(11),
                                 tema.TINTA_SUAVE)

            # 6. Línea de referencia central (0)
            Color(*tema.con_alfa(_ESMERALDA_VIVO, 0.85 if en_afinado else 0.45))
            Line(points=(*punto(0, r_interno + dp(4)), *punto(0, radio - ancho_banda / 2)),
                 width=dp(1.4))

            # 7. Triángulo indicador sobre el 0
            tx, ty = cx, cy + radio + ancho_banda / 2 + dp(10)
            color_tri = _ESMERALDA_VIVO if en_afinado else (_AMBAR if desafinada else tema.TINTA_TENUE)
            Color(*color_tri)
            Triangle(points=(tx - dp(6), ty + dp(7), tx + dp(6), ty + dp(7), tx, ty - dp(2)))

            # 8. Check esmeralda glossy (afinada) o texto guía
            if en_afinado:
                chk_r = dp(14)
                chk_y = ty + dp(26)
                Color(*tema.con_alfa(_ESMERALDA_VIVO, 0.22))
                Ellipse(pos=(cx - chk_r - dp(5), chk_y - chk_r - dp(5)),
                        size=((chk_r + dp(5)) * 2, (chk_r + dp(5)) * 2))
                _elipse_degradada(cx - chk_r, chk_y - chk_r, chk_r * 2, chk_r * 2,
                                  (0.42, 0.93, 0.68, 1.0), (0.03, 0.62, 0.36, 1.0))
                Color(1.0, 1.0, 1.0, 0.50)
                Ellipse(pos=(cx - chk_r * 0.62, chk_y + chk_r * 0.08), size=(chk_r * 1.24, chk_r * 0.70))
                Color(1.0, 1.0, 1.0, 0.95)
                Line(circle=(cx, chk_y, chk_r), width=dp(1.3))
                dibujo.texto("✓", cx, chk_y - dp(0.5), sp(15), (1.0, 1.0, 1.0, 1.0), negrita=True)
            else:
                color_guia = (
                    _AMBAR_TEXTO if desafinada
                    else (tema.ERROR if estado == "no_disponible"
                          else (tema.PRIMARIO if estado == "referencia" else tema.TINTA_SUAVE))
                )
                dibujo.texto(self.texto_guia, cx, ty + dp(24), sp(14.5), color_guia, negrita=True)

            # 9. Arco interno vítreo sobre la nota
            Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.35))
            Line(points=arco(-_RANGO_ARCO_CENTS, _RANGO_ARCO_CENTS, r_interno, pasos=32), width=dp(1.4))

            # 10. Aguja definida con halo suave + cápsula vítrea con la desviación
            if tiene_aguja:
                v_aguja = 0.0 if en_afinado else max(-_RANGO_ARCO_CENTS,
                                                     min(_RANGO_ARCO_CENTS, float(self.cents_mostrados)))
                p0 = punto(v_aguja, r_interno + dp(2))
                p1 = punto(v_aguja, radio + ancho_banda / 2 + dp(3))
                if en_afinado:
                    for ancho_g, alfa_g in ((dp(16), 0.10), (dp(10), 0.20), (dp(6), 0.42)):
                        Color(_ESMERALDA_VIVO[0], _ESMERALDA_VIVO[1], _ESMERALDA_VIVO[2], alfa_g)
                        Line(points=(*p0, *p1), width=ancho_g, cap="round")
                    Color(*_ESMERALDA_TEXTO)
                    Line(points=(*p0, *p1), width=dp(2.4), cap="round")
                    Color(1.0, 1.0, 1.0, 0.85)
                    Line(points=(*p0, *p1), width=dp(0.9), cap="round")
                else:
                    Color(1.0, 1.0, 1.0, 0.85)
                    Line(points=(*p0, *p1), width=dp(5.0), cap="round")
                    Color(*tema.con_alfa(tema.PRIMARIO_TURQUESA, 0.28))
                    Line(points=(*p0, *p1), width=dp(3.6), cap="round")
                    Color(*tema.PRIMARIO_OSCURO)
                    Line(points=(*p0, *p1), width=dp(1.9), cap="round")

                    valor_badge = self.cents_reales if self.cents_reales is not None else self.cents_mostrados
                    if valor_badge is not None:
                        entero = int(round(float(valor_badge)))
                        texto_badge = f"{entero:+d}" if entero != 0 else "0"
                        bx, by = punto(v_aguja, r_interno + (radio - r_interno) * 0.58)
                        bw, bh = dp(46), dp(26)
                        color_borde = _AMBAR if desafinada else tema.PRIMARIO_AQUA
                        Color(*tema.SOMBRA)
                        RoundedRectangle(pos=(bx - bw / 2, by - bh / 2 - dp(2)), size=(bw, bh), radius=[bh / 2])
                        Color(1.0, 1.0, 1.0, 0.94)
                        RoundedRectangle(pos=(bx - bw / 2, by - bh / 2), size=(bw, bh), radius=[bh / 2])
                        Color(*tema.con_alfa(color_borde, 0.16))
                        RoundedRectangle(pos=(bx - bw / 2, by - bh / 2), size=(bw, bh * 0.5), radius=[bh / 2, bh / 2, bh / 2, bh / 2])
                        Color(*color_borde)
                        Line(rounded_rectangle=(bx - bw / 2, by - bh / 2, bw, bh, bh / 2), width=dp(1.4))
                        dibujo.texto(texto_badge, bx, by, sp(12.5),
                                     _AMBAR_TEXTO if desafinada else tema.PRIMARIO_OSCURO, negrita=True)

            # 11. Nota grande y frecuencia en Hz dentro del arco interno
            color_nota = (
                _ESMERALDA_TEXTO if en_afinado
                else (_AMBAR_TEXTO if desafinada else tema.PRIMARIO_OSCURO)
            )
            tam_nota = max(sp(26), min(sp(52), radio * 0.19))
            dibujo.texto(self.nota_texto, cx, cy + r_interno * 0.58, tam_nota, color_nota, negrita=True)
            dibujo.texto(self.frecuencia_texto, cx, cy + r_interno * 0.14, sp(13.5), tema.TINTA_SUAVE)


class ClavijeroGuitarraWidget(Widget):
    """Clavijero vectorial interactivo 3+3 en Canvas de Kivy.

    Izquierda (arriba -> abajo): 4.ª (D), 5.ª (A), 6.ª (E).
    Derecha   (arriba -> abajo): 3.ª (G), 2.ª (B), 1.ª (E).
    Las zonas de toque se recalculan en cada redibujado (cambio de tamaño incluido); la última
    zona registrada para cada cuerda es siempre su orbe.
    """

    notas_cuerdas = ListProperty([nota.nombre for nota in ConfiguracionAfinador().notas])
    cuerda_activa = ObjectProperty(None, allownone=True)
    cuerdas_afinadas = ListProperty([])
    afinada_actual = BooleanProperty(False)
    referencia_activa = BooleanProperty(False)
    modo_auto = BooleanProperty(True)
    al_pulsar_cuerda = ObjectProperty(None, allownone=True)

    # (lado, fila de arriba a abajo, número de cuerda)
    _DISTRIBUCION = (
        ("izq", 0, 4),
        ("izq", 1, 5),
        ("izq", 2, 6),
        ("der", 0, 3),
        ("der", 1, 2),
        ("der", 2, 1),
    )

    def __init__(self, **kwargs):
        self._zonas_toque = {}
        super().__init__(**kwargs)
        self.bind(
            pos=self._redibujar,
            size=self._redibujar,
            notas_cuerdas=self._redibujar,
            cuerda_activa=self._redibujar,
            cuerdas_afinadas=self._redibujar,
            afinada_actual=self._redibujar,
            referencia_activa=self._redibujar,
            modo_auto=self._redibujar,
        )
        Clock.schedule_once(self._redibujar, 0)

    def _etiqueta_para_cuerda(self, numero: int) -> str:
        idx = numero - 1
        if 0 <= idx < len(self.notas_cuerdas):
            return _etiqueta_nota(self.notas_cuerdas[idx])
        return str(numero)

    def _calcular_geometria(self):
        cx = self.center_x
        h_disp = max(dp(180), self.height - dp(8))

        hs_h = min(h_disp, dp(460))
        # Reservar a cada lado: clavija + orbe; el clavijero toma el resto (con límite).
        btn_r = max(dp(19), min(dp(31), self.width * 0.062, hs_h * 0.085))
        peg_w = max(dp(18), min(dp(30), btn_r * 0.95))
        peg_h = max(dp(24), min(dp(40), hs_h * 0.11))
        lateral = peg_w * 1.5 + btn_r * 2 + dp(18)
        hs_w = max(dp(70), min(self.width - 2 * lateral, hs_h * 0.46, dp(190)))
        y_base = self.center_y - hs_h * 0.50
        y_top = y_base + hs_h
        y_cejuela = y_base + hs_h * 0.14
        y_cuerpo_inf = y_base + hs_h * 0.25

        filas_y = (
            y_base + hs_h * 0.78,
            y_base + hs_h * 0.57,
            y_base + hs_h * 0.36,
        )

        peg_offset_x = hs_w * 0.50 + peg_w * 0.72
        btn_offset_x = hs_w * 0.50 + peg_w * 1.48 + btn_r + dp(10)
        max_btn_offset = max(hs_w * 0.50 + btn_r + dp(6), (self.width / 2.0) - btn_r - dp(8))
        btn_offset_x = min(btn_offset_x, max_btn_offset)

        return {
            "cx": cx,
            "hs_w": hs_w,
            "hs_h": hs_h,
            "y_base": y_base,
            "y_top": y_top,
            "y_cejuela": y_cejuela,
            "y_cuerpo_inf": y_cuerpo_inf,
            "filas_y": filas_y,
            "btn_r": btn_r,
            "peg_w": peg_w,
            "peg_h": peg_h,
            "peg_offset_x": peg_offset_x,
            "btn_offset_x": btn_offset_x,
        }

    def cuerda_en_punto(self, x: float, y: float):
        """Devuelve el número de cuerda (1..6) si (x, y) cae sobre un orbe o una clavija."""
        mejor, mejor_d = None, None
        for numero, zonas in self._zonas_toque.items():
            for zx, zy, zr in zonas:
                d2 = (x - zx) ** 2 + (y - zy) ** 2
                if d2 <= zr ** 2 and (mejor_d is None or d2 < mejor_d):
                    mejor, mejor_d = numero, d2
        return mejor

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        cuerda = self.cuerda_en_punto(*touch.pos)
        if cuerda is not None:
            if callable(self.al_pulsar_cuerda):
                self.al_pulsar_cuerda(cuerda)
            return True
        return super().on_touch_down(touch)

    # ------------------------------------------------------------------ piezas de dibujo
    @staticmethod
    def _orbe(bx, by, r, etiqueta, activa, afinada, afinada_actual, referencia):
        """Orbe glossy Frutiger Aero: vidrio celeste / aqua vibrante / esmeralda cristalino."""
        esmeralda = afinada or (activa and afinada_actual)
        if activa:
            col_halo = _ESMERALDA_VIVO if esmeralda else (tema.PRIMARIO_TURQUESA if referencia else tema.PRIMARIO_AQUA)
            for extra, alfa in ((dp(12), 0.10), (dp(7), 0.18), (dp(3.5), 0.30)):
                Color(col_halo[0], col_halo[1], col_halo[2], alfa)
                Ellipse(pos=(bx - r - extra, by - r - extra), size=((r + extra) * 2, (r + extra) * 2))
        # Sombra fría
        Color(*tema.SOMBRA)
        Ellipse(pos=(bx - r, by - r - dp(2.5)), size=(r * 2, r * 2))
        # Cuerpo degradado
        if activa and esmeralda:
            arriba, abajo, letra = (0.45, 0.94, 0.70, 1.0), (0.03, 0.62, 0.38, 1.0), (1.0, 1.0, 1.0, 1.0)
        elif activa:
            arriba, abajo, letra = (0.52, 0.91, 0.99, 1.0), (0.00, 0.55, 0.74, 1.0), (1.0, 1.0, 1.0, 1.0)
        elif esmeralda:
            arriba, abajo, letra = (0.90, 0.99, 0.95, 0.97), (0.62, 0.92, 0.78, 0.97), tema.PRIMARIO_OSCURO
        else:
            arriba, abajo, letra = (0.99, 1.0, 1.0, 0.96), (0.80, 0.92, 0.96, 0.96), tema.PRIMARIO_OSCURO
        _elipse_degradada(bx - r, by - r, r * 2, r * 2, arriba, abajo)
        # Reflejo curvo superior + destello puntual
        Color(1.0, 1.0, 1.0, 0.62 if not activa else 0.48)
        Ellipse(pos=(bx - r * 0.66, by + r * 0.10), size=(r * 1.32, r * 0.78))
        Color(1.0, 1.0, 1.0, 0.85)
        Ellipse(pos=(bx - r * 0.52, by + r * 0.50), size=(r * 0.22, r * 0.14))
        # Borde luminoso / aro persistente
        if esmeralda:
            Color(*_ESMERALDA_VIVO)
            Line(circle=(bx, by, r), width=dp(2.6 if activa else 2.3))
        elif activa:
            Color(1.0, 1.0, 1.0, 0.95)
            Line(circle=(bx, by, r - dp(0.5)), width=dp(2.0))
        else:
            Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.45))
            Line(circle=(bx, by, r), width=dp(1.3))
        dibujo.texto(etiqueta, bx, by - dp(0.5), sp(17) if len(etiqueta) <= 1 else sp(14.5), letra, negrita=True)
        # Check esmeralda persistente
        if afinada:
            cr = max(dp(7.5), r * 0.36)
            ckx, cky = bx + r * 0.72, by + r * 0.72
            Color(1.0, 1.0, 1.0, 1.0)
            Ellipse(pos=(ckx - cr - dp(1.5), cky - cr - dp(1.5)), size=((cr + dp(1.5)) * 2, (cr + dp(1.5)) * 2))
            _elipse_degradada(ckx - cr, cky - cr, cr * 2, cr * 2,
                              (0.40, 0.92, 0.66, 1.0), (0.03, 0.62, 0.36, 1.0))
            dibujo.texto("✓", ckx, cky - dp(0.5), sp(10.5), (1.0, 1.0, 1.0, 1.0), negrita=True)

    def _redibujar(self, *_args):
        self.canvas.clear()
        self._zonas_toque = {}
        if self.width < dp(120) or self.height < dp(140):
            return

        g = self._calcular_geometria()
        cx = g["cx"]
        hs_w = g["hs_w"]
        hs_h = g["hs_h"]
        y_base = g["y_base"]
        y_top = g["y_top"]
        y_cejuela = g["y_cejuela"]
        y_cuerpo_inf = g["y_cuerpo_inf"]
        filas_y = g["filas_y"]
        btn_r = g["btn_r"]
        peg_w = g["peg_w"]
        peg_h = g["peg_h"]
        peg_offset_x = g["peg_offset_x"]
        btn_offset_x = g["btn_offset_x"]

        neck_w = hs_w * 0.56
        post_dx = hs_w * 0.29
        afinadas_set = set(self.cuerdas_afinadas)
        activa = self.cuerda_activa
        if self.afinada_actual:
            col_activo = _ESMERALDA_VIVO
        elif self.referencia_activa:
            col_activo = tema.PRIMARIO_TURQUESA
        else:
            col_activo = tema.PRIMARIO_AQUA

        def _contorno_clavijero(escala=1.0):
            hw_top = hs_w * 0.50 * escala
            hw_mid = hs_w * 0.43 * escala
            hw_bot = hs_w * 0.47 * escala
            hw_neck = neck_w * 0.50 * escala
            y_crown_edge = y_top - hs_h * 0.07
            y_crown_mid = y_top - hs_h * 0.015
            return [
                (cx - hw_neck, y_cejuela),
                (cx - hw_bot, y_cuerpo_inf + hs_h * 0.04),
                (cx - hw_mid, y_base + hs_h * 0.56),
                (cx - hw_top, y_crown_edge),
                (cx - hw_top * 0.55, y_crown_mid),
                (cx, y_top),
                (cx + hw_top * 0.55, y_crown_mid),
                (cx + hw_top, y_crown_edge),
                (cx + hw_mid, y_base + hs_h * 0.56),
                (cx + hw_bot, y_cuerpo_inf + hs_h * 0.04),
                (cx + hw_neck, y_cejuela),
            ]

        def _mesh_poligono(pts):
            mx = sum(p[0] for p in pts) / len(pts)
            my = sum(p[1] for p in pts) / len(pts)
            verts = [mx, my, 0.0, 0.0]
            for px, py in pts:
                verts.extend((px, py, 0.0, 0.0))
            indices = []
            n = len(pts)
            for i in range(n):
                indices.extend((0, i + 1, (i + 1) % n + 1))
            return verts, indices

        with self.canvas:
            # 1. Mástil (palisandro) bajo la cejuela
            Color(*tema.SOMBRA)
            RoundedRectangle(pos=(cx - neck_w * 0.50 + dp(2), y_base - dp(2)),
                             size=(neck_w, y_cejuela - y_base + dp(4)), radius=[dp(3), dp(3), 0, 0])
            Color(0.27, 0.16, 0.10, 1.0)
            RoundedRectangle(pos=(cx - neck_w * 0.50, y_base), size=(neck_w, y_cejuela - y_base + dp(4)),
                             radius=[dp(3), dp(3), 0, 0])
            Color(0.80, 0.80, 0.80, 0.75)
            y_traste = y_base + (y_cejuela - y_base) * 0.42
            Line(points=(cx - neck_w * 0.48, y_traste, cx + neck_w * 0.48, y_traste), width=dp(1.3))
            Color(0.95, 0.90, 0.80, 0.95)
            Line(points=(cx - neck_w * 0.50, y_base, cx - neck_w * 0.50, y_cejuela), width=dp(1.5))
            Line(points=(cx + neck_w * 0.50, y_base, cx + neck_w * 0.50, y_cejuela), width=dp(1.5))

            # 2. Clavijas perladas (detrás del clavijero)
            for lado, fila, numero in self._DISTRIBUCION:
                signo = -1.0 if lado == "izq" else 1.0
                py = filas_y[fila]
                es_activa = activa == numero
                px = cx + signo * peg_offset_x
                self._zonas_toque.setdefault(numero, []).append((px, py, max(peg_w, peg_h) * 0.70))

                # Eje cromado
                Color(0.62, 0.68, 0.73, 1.0)
                Line(points=(cx + signo * (hs_w * 0.42), py, px, py), width=dp(3.4))
                Color(1.0, 1.0, 1.0, 0.65)
                Line(points=(cx + signo * (hs_w * 0.42), py + dp(1.2), px, py + dp(1.2)), width=dp(0.8))

                if es_activa:
                    for extra, alfa in ((dp(9), 0.14), (dp(4.5), 0.28)):
                        Color(col_activo[0], col_activo[1], col_activo[2], alfa)
                        Ellipse(pos=(px - peg_w / 2 - extra, py - peg_h / 2 - extra),
                                size=(peg_w + extra * 2, peg_h + extra * 2))
                Color(*tema.SOMBRA)
                Ellipse(pos=(px - peg_w / 2, py - peg_h / 2 - dp(2)), size=(peg_w, peg_h))
                if es_activa:
                    _elipse_degradada(px - peg_w / 2, py - peg_h / 2, peg_w, peg_h,
                                      (1.0, 1.0, 1.0, 1.0), (0.78, 0.94, 0.98, 1.0))
                else:
                    _elipse_degradada(px - peg_w / 2, py - peg_h / 2, peg_w, peg_h,
                                      (0.99, 0.98, 0.95, 1.0), (0.80, 0.78, 0.74, 1.0))
                Color(1.0, 1.0, 1.0, 0.80)
                Ellipse(pos=(px - peg_w * 0.30, py + peg_h * 0.08), size=(peg_w * 0.60, peg_h * 0.32))
                if es_activa:
                    Color(*col_activo)
                    Line(ellipse=(px - peg_w / 2, py - peg_h / 2, peg_w, peg_h), width=dp(1.8))
                else:
                    Color(0.62, 0.58, 0.52, 0.65)
                    Line(ellipse=(px - peg_w / 2, py - peg_h / 2, peg_w, peg_h), width=dp(1.0))

            # 3. Cuerpo de madera cálida + cenefa crema + sombra fría
            pts_ext = _contorno_clavijero(1.0)
            pts_int = _contorno_clavijero(0.94)
            v_s, i_s = _mesh_poligono([(p[0] + dp(2), p[1] - dp(4)) for p in pts_ext])
            Color(0.02, 0.24, 0.30, 0.20)
            Mesh(vertices=v_s, indices=i_s, mode="triangles")
            v_ext, i_ext = _mesh_poligono(pts_ext)
            Color(0.97, 0.92, 0.82, 1.0)
            Mesh(vertices=v_ext, indices=i_ext, mode="triangles")
            v_int, i_int = _mesh_poligono(pts_int)
            Color(0.60, 0.30, 0.13, 1.0)
            Mesh(vertices=v_int, indices=i_int, mode="triangles")
            # Viñeta cálida hacia los bordes (madera barnizada)
            v_v, i_v = _mesh_poligono(_contorno_clavijero(0.70))
            Color(0.70, 0.38, 0.17, 0.55)
            Mesh(vertices=v_v, indices=i_v, mode="triangles")
            # Vetas
            Color(0.42, 0.18, 0.07, 0.22)
            for frac in (-0.28, -0.16, -0.05, 0.07, 0.18, 0.29):
                vx = cx + hs_w * frac
                Line(bezier=(vx, y_cejuela + dp(8), vx + hs_w * 0.03, y_base + hs_h * 0.55,
                             vx - hs_w * 0.02, y_top - hs_h * 0.10), width=dp(1.0))
            # Barniz: reflejo especular superior
            Color(1.0, 0.96, 0.90, 0.16)
            Ellipse(pos=(cx - hs_w * 0.36, y_top - hs_h * 0.34), size=(hs_w * 0.42, hs_h * 0.26))
            Color(1.0, 1.0, 1.0, 0.10)
            Line(points=[p for pt in _contorno_clavijero(0.90)[2:5] for p in pt], width=dp(1.4))

            dibujo.texto("Wynik", cx, y_top - hs_h * 0.115, sp(12), (0.32, 0.13, 0.05, 0.70), negrita=True)

            # Tapa del alma
            tr_w = hs_w * 0.22
            tr_h = hs_h * 0.20
            Color(0.22, 0.11, 0.06, 0.92)
            Ellipse(pos=(cx - tr_w * 0.50, y_cejuela + dp(6)), size=(tr_w, tr_h))
            Color(1.0, 1.0, 1.0, 0.12)
            Ellipse(pos=(cx - tr_w * 0.30, y_cejuela + dp(6) + tr_h * 0.55), size=(tr_w * 0.60, tr_h * 0.30))
            Color(0.86, 0.86, 0.84, 0.85)
            Ellipse(pos=(cx - dp(2), y_cejuela + tr_h - dp(2)), size=(dp(4), dp(4)))

            # Cejuela marfil
            Color(0.97, 0.94, 0.86, 1.0)
            RoundedRectangle(pos=(cx - neck_w * 0.50, y_cejuela - dp(3)), size=(neck_w, dp(7)), radius=[dp(2)])
            Color(1.0, 1.0, 1.0, 0.8)
            Line(points=(cx - neck_w * 0.48, y_cejuela + dp(3), cx + neck_w * 0.48, y_cejuela + dp(3)),
                 width=dp(0.8))

            # 4. Cuerdas metálicas nítidas (6.ª a la izquierda en la cejuela)
            posiciones_poste = {}
            for lado, fila, numero in self._DISTRIBUCION:
                signo = -1.0 if lado == "izq" else 1.0
                posiciones_poste[numero] = (cx + signo * post_dx, filas_y[fila])

            for numero in (6, 5, 4, 3, 2, 1):
                frac_x = -0.38 + ((6 - numero) / 5.0) * 0.76
                x_nut = cx + neck_w * frac_x
                x_post, y_post = posiciones_poste[numero]
                es_activa = activa == numero
                grosor = dp(0.9 + (numero - 1) * 0.22)
                pts_cuerda = (x_nut, y_base, x_nut, y_cejuela, x_post, y_post)
                if es_activa:
                    Color(col_activo[0], col_activo[1], col_activo[2], 0.30)
                    Line(points=pts_cuerda, width=grosor + dp(5.0), cap="round")
                    Color(col_activo[0], col_activo[1], col_activo[2], 0.55)
                    Line(points=pts_cuerda, width=grosor + dp(2.2), cap="round")
                    Color(1.0, 1.0, 1.0, 1.0)
                    Line(points=pts_cuerda, width=grosor + dp(0.6), cap="round")
                else:
                    Color(0.20, 0.14, 0.10, 0.35)
                    Line(points=(x_nut + dp(1), y_base, x_nut + dp(1), y_cejuela, x_post + dp(1), y_post - dp(1)),
                         width=grosor)
                    Color(0.86, 0.84, 0.80, 0.95)
                    Line(points=pts_cuerda, width=grosor, cap="round")

            # 5. Postes cromados con arandela y destello
            r_poste = max(dp(6.5), hs_w * 0.075)
            for numero, (px, py) in posiciones_poste.items():
                es_activa = activa == numero
                Color(0.22, 0.10, 0.05, 0.45)
                Ellipse(pos=(px - r_poste - dp(1.5), py - r_poste - dp(2.5)),
                        size=((r_poste + dp(1.5)) * 2, (r_poste + dp(1.5)) * 2))
                _elipse_degradada(px - r_poste, py - r_poste, r_poste * 2, r_poste * 2,
                                  (0.98, 0.99, 1.0, 1.0), (0.58, 0.63, 0.68, 1.0))
                _elipse_degradada(px - r_poste * 0.55, py - r_poste * 0.55, r_poste * 1.10, r_poste * 1.10,
                                  (0.66, 0.70, 0.74, 1.0), (0.90, 0.93, 0.95, 1.0))
                Color(1.0, 1.0, 1.0, 0.95)
                Ellipse(pos=(px - r_poste * 0.55, py + r_poste * 0.25), size=(r_poste * 0.42, r_poste * 0.26))
                if es_activa:
                    Color(*col_activo)
                    Line(circle=(px, py, r_poste + dp(1.5)), width=dp(1.6))

            # 6. Orbes glossy por cuerda (la zona del orbe se registra la última)
            for lado, fila, numero in self._DISTRIBUCION:
                signo = -1.0 if lado == "izq" else 1.0
                bx = cx + signo * btn_offset_x
                by = filas_y[fila]
                self._zonas_toque.setdefault(numero, []).append((bx, by, btn_r + dp(8)))
                self._orbe(bx, by, btn_r, self._etiqueta_para_cuerda(numero), activa == numero,
                           numero in afinadas_set, self.afinada_actual, self.referencia_activa)


class OpcionCuerdaAfinador(Opcion):
    numero = NumericProperty(1)
    panel = ObjectProperty(None, allownone=True, rebind=True)


class AfinadorWidget(Superficie):
    """Controlador UI del afinador de guitarra: consume LecturaAfinador sin lógica DSP."""

    abierto = BooleanProperty(False)
    ancho_apaisado = BooleanProperty(False)   # >= 760 dp: dos tarjetas lado a lado
    afinacion = StringProperty("estandar")
    la4 = NumericProperty(440.0)
    umbral_dbfs = NumericProperty(-50.0)
    guia_sonando = BooleanProperty(False)
    microfono_ocupado = BooleanProperty(False)
    referencia_activa = BooleanProperty(False)
    afinada = BooleanProperty(False)
    modo_auto = BooleanProperty(True)
    manual = ObjectProperty(None, allownone=True)
    cuerda = ObjectProperty(None, allownone=True)
    cuerdas_afinadas = ListProperty([])
    notas_cuerdas = ListProperty([nota.nombre for nota in ConfiguracionAfinador().notas])
    desviacion = ObjectProperty(None, allownone=True)
    nota = StringProperty("—")
    nota_corta = StringProperty("—")
    frecuencia = StringProperty("—")
    objetivo = StringProperty("—")
    estado_clave = StringProperty("esperando")
    estado = StringProperty(_ESTADOS["esperando"][0])
    color_estado = ListProperty(list(tema.TINTA_SUAVE))
    error_salida = StringProperty("")
    tolerancia = TOLERANCIA_CENTS

    def __init__(self, **kwargs):
        self._evento = None
        self._controlador = None
        self._mezclador = None
        self._fin_referencia = 0.0
        self._confirmacion_activa = False
        self._cuerda_confirmada = None
        self._lectura_confirmada = None
        self._desde_esperando = None
        self._estado_sin_captura = "no_disponible"
        self._ultima_afinacion = None
        super().__init__(**kwargs)
        self.bind(
            afinacion=self._cambiar_config,
            la4=self._cambiar_config,
            umbral_dbfs=self._cambiar_config,
            manual=self._cambiar_config,
            referencia_activa=self._cambiar_config,
            guia_sonando=self._cambiar_config,
        )

    def abrir(self):
        self.abierto = True
        self._confirmacion_activa = False
        self._cuerda_confirmada = None
        self._lectura_confirmada = None
        self._desde_esperando = None
        self._ultima_afinacion = self.afinacion
        self.referencia_activa = time.monotonic() < self._fin_referencia
        self._cambiar_config()
        if self._evento is not None:
            self._evento.cancel()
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
        self._confirmacion_activa = False
        self._cuerda_confirmada = None
        self._lectura_confirmada = None
        self._desde_esperando = None
        self.afinada = False
        self.manual = self.cuerda = None
        self.modo_auto = True
        self.cuerdas_afinadas = []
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
        return ConfiguracionAfinador(
            self.afinacion,
            self.la4,
            self.umbral_dbfs,
            self.manual,
            self.referencia_activa or self.guia_sonando,
        )

    def _cambiar_config(self, *_args):
        if self._ultima_afinacion is not None and self.afinacion != self._ultima_afinacion:
            self.cuerdas_afinadas = []
            self._cuerda_confirmada = None
        self._ultima_afinacion = self.afinacion
        self.modo_auto = self.manual is None
        config = self._config()
        self.notas_cuerdas = [nota.nombre for nota in config.notas]
        if self._controlador is not None:
            self._controlador.configurar(config)
        if self._confirmacion_activa and self._lectura_confirmada is not None:
            self._mostrar(self._lectura_confirmada, config)
            return
        self._mostrar(LecturaAfinador(), config)

    def seleccionar(self, cuerda):
        self._cuerda_confirmada = None
        self.manual = cuerda
        self.modo_auto = cuerda is None
        self.cuerda = cuerda
        self._mostrar(LecturaAfinador(), self._config())

    def alternar_auto(self):
        if self.manual is None:
            self.seleccionar(self.cuerda or 6)
        else:
            self.seleccionar(None)

    def seleccionar_y_sonar(self, cuerda, volumen: float = 0.8):
        """Pasa a modo manual en `cuerda` (AUTO OFF) y reproduce su tono de referencia."""
        if self._mezclador is not None:
            self._detener_referencia(time.monotonic())
            self._confirmacion_activa = False
            self._lectura_confirmada = None
            self.referencia_activa = False
        self.seleccionar(cuerda)
        self.reproducir(volumen)

    def reproducir(self, volumen):
        if (not self.abierto or self.cuerda is None or self.referencia_activa
                or self.guia_sonando or self.microfono_ocupado):
            return
        frecuencia = self._config().frecuencias[self.cuerda - 1]
        audio = sintetizar([SonidoGuia(0.0, 0.75, (frecuencia,))], duracion_total_s=0.95)
        self.error_salida = ""
        self._confirmacion_activa = False
        self._lectura_confirmada = None
        self.referencia_activa = True
        self._mezclador = MezcladorSalida()
        self._mezclador.cargar_pista(audio.muestras, audio.frecuencia_muestreo)
        ahora = time.monotonic()
        self._fin_referencia = ahora + audio.duracion_s + 1.0
        if not self._mezclador.reproducir_pista(volumen=volumen):
            self.error_salida = "!  Salida de audio no disponible"
            self._detener_referencia(ahora)

    def _reproducir_confirmacion(self, lectura):
        """Reproduce un sonidito corto y suave al confirmar que la cuerda quedó afinada."""
        if (not self.abierto or self.referencia_activa
                or self.guia_sonando or self.microfono_ocupado):
            return
        audio = sintetizar(
            [SonidoGuia(0.0, 0.09, (880.0,)), SonidoGuia(0.08, 0.18, (1318.51,))],
            duracion_total_s=0.30,
        )
        mezclador = MezcladorSalida()
        mezclador.cargar_pista(audio.muestras, audio.frecuencia_muestreo)
        ahora = time.monotonic()
        if not mezclador.reproducir_pista(volumen=0.45):
            return
        self._mezclador = mezclador
        self._confirmacion_activa = True
        self._lectura_confirmada = lectura
        self._fin_referencia = ahora + audio.duracion_s + 0.35
        self.referencia_activa = True

    def _detener_referencia(self, ahora):
        cola = _COLA_CONFIRMACION_S if self._confirmacion_activa else _COLA_REFERENCIA_S
        self._mezclador.detener_pista()
        self._mezclador = None
        self._fin_referencia = ahora + cola

    def _marcar_cuerda_afinada(self, cuerda: int):
        if cuerda not in self.cuerdas_afinadas:
            self.cuerdas_afinadas = sorted([*self.cuerdas_afinadas, cuerda])

    def _actualizar(self, _dt):
        ahora = time.monotonic()
        if self._mezclador is not None:
            if not self._mezclador.pista_sonando or ahora >= self._fin_referencia:
                self._detener_referencia(ahora)
        elif self.referencia_activa and ahora >= self._fin_referencia:
            self._confirmacion_activa = False
            self._lectura_confirmada = None
            self.referencia_activa = False
        if self._confirmacion_activa and self._lectura_confirmada is not None:
            self._mostrar(self._lectura_confirmada, self._config())
            return
        lectura = (
            self._controlador.lectura
            if self._controlador is not None
            else LecturaAfinador(self._estado_sin_captura)
        )
        if lectura.estado == "afinada" and lectura.cuerda is not None:
            self._desde_esperando = None
            self._marcar_cuerda_afinada(lectura.cuerda)
            if lectura.cuerda != self._cuerda_confirmada:
                self._cuerda_confirmada = lectura.cuerda
                self._reproducir_confirmacion(lectura)
        elif lectura.estado in ("grave", "aguda"):
            self._desde_esperando = None
            if (
                lectura.cuerda == self._cuerda_confirmada
                and lectura.desviacion is not None
                and abs(lectura.desviacion) > TOLERANCIA_CENTS + 4.0
            ):
                self._cuerda_confirmada = None
        elif lectura.estado == "esperando":
            if self._desde_esperando is None:
                self._desde_esperando = ahora
            elif ahora - self._desde_esperando >= _REARME_SILENCIO_S:
                self._cuerda_confirmada = None
        self._mostrar(lectura, self._config())

    def _mostrar(self, lectura, config):
        if self._confirmacion_activa and self._lectura_confirmada is not None:
            estado = "afinada"
        else:
            estado = "referencia" if self.referencia_activa else lectura.estado
        if self.guia_sonando and not self.referencia_activa:
            estado = "ocupado"
        self.estado_clave = estado
        self.afinada = estado == "afinada"
        self.estado, color = _ESTADOS[estado]
        self.color_estado = list(color)
        self.cuerda = self.manual or lectura.cuerda or (self.cuerda if self.abierto else None)
        objetivo = config.frecuencias[self.cuerda - 1] if self.cuerda is not None else None
        self.objetivo = self._hz(objetivo)
        frecuencia = (
            lectura.frecuencia
            if self._confirmacion_activa
            else (None if config.pausa else lectura.frecuencia)
        )
        if frecuencia is not None:
            nota_str = nota_detectada(frecuencia, config).nombre
            self.nota = nota_str
            self.nota_corta = _etiqueta_nota(nota_str)
            self.frecuencia = self._hz(frecuencia)
            self.desviacion = lectura.desviacion
        else:
            if self.cuerda is not None and 1 <= self.cuerda <= len(self.notas_cuerdas):
                self.nota = self.notas_cuerdas[self.cuerda - 1]
                self.nota_corta = _etiqueta_nota(self.nota)
            else:
                self.nota = "—"
                self.nota_corta = "—"
            self.frecuencia = self.objetivo if (estado == "referencia" and objetivo is not None) else "—"
            self.desviacion = None

    @staticmethod
    def _hz(valor):
        return "—" if valor is None else f"{valor:.1f}".replace(".", ",") + " Hz"
