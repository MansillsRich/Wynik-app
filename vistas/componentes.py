"""
Componentes visuales reutilizables de Wynik (Kivy puro + la fuente de iconos de KivyMD).

Su disposición base está en `componentes.kv`; aquí residen las recetas gráficas Neo-Frutiger Aero,
el helper cacheado `textura_degradado`, los 4 niveles de superficie y el comportamiento interactivo:

- `textura_degradado`: texturas RGBA cacheadas `(64, 1)` y `(1, 64)` para degradados sin coste por frame.
- `Pulsable`: microinteracción de pulsación (`0.08 s` / `0.12 s` `out_quad`, escala `0.97 → 1.0` + brillo `+0.08`).
- 4 niveles de superficie (`Superficie.nivel` y variantes de `Boton` / `Opcion`):
  1. `"vidrio"` (vidrio esmerilado con sombra fría `-2 dp`, borde `1 dp` y filete especular superior).
  2. `"gel"` (degradado `PRIMARIO_AQUA → ESMERALDA` o `PRIMARIO → PRIMARIO_AQUA` + banda especular 45 %).
  3. `"secundario"` (vidrio blanco plano `0.78` + `BORDE_CONTROL` `1 dp`, cero bisel ni brillo pesado).
  4. `"aero_limpio"` (`SUPERFICIE_LIMPIA` `0.96` + `BORDE` al `0.70`, cero brillos sobre el pentagrama).
- `Boton`, `BotonIcono`, `Opcion`, `GrupoOpciones`, `Columnas`, `DisposicionPractica`.
- `BarraProgreso`, `TiraResultados`, `MedidorCents`, `AnilloProgreso`, `GraficoSesiones`.

Los dibujos se rehacen solo cuando cambian sus datos o su tamaño: nada se anima mientras se
escucha salvo transiciones cortas de color al cambiar el resultado.
"""

from __future__ import annotations

import math
import weakref

from kivy.animation import Animation
from kivy.base import EventLoop
from kivy.clock import Clock
from kivy.graphics import (
    Color,
    Ellipse,
    InstructionGroup,
    Line,
    PopMatrix,
    PushMatrix,
    Rectangle,
    RoundedRectangle,
    Scale,
    StencilPop,
    StencilPush,
    StencilUnUse,
    StencilUse,
)
from kivy.graphics.texture import Texture
from kivy.metrics import dp, sp
from kivy.properties import (
    BooleanProperty,
    ListProperty,
    NumericProperty,
    ObjectProperty,
    OptionProperty,
    StringProperty,
)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.layout import Layout
from kivy.uix.widget import Widget

from . import tema
from .widgets import dibujo

try:
    from kivymd.icon_definitions import md_icons
except Exception:  # noqa: BLE001
    md_icons = {}


def glifo(nombre: str) -> str:
    """Carácter de la fuente de iconos de KivyMD («Icons») para `nombre`."""
    return md_icons.get(nombre, "") if nombre else ""


def mezcla(a, b, t):
    t = max(0.0, min(1.0, float(t)))
    return [a[i] + (b[i] - a[i]) * t for i in range(4)]


# ------------------------------------------------------------------------------ degradados cacheados
_CACHE_DEGRADADOS: dict[tuple, Texture] = {}


def _bytes_rgba(color) -> tuple[int, int, int, int]:
    r = max(0, min(255, int(round(float(color[0]) * 255))))
    g = max(0, min(255, int(round(float(color[1]) * 255))))
    b = max(0, min(255, int(round(float(color[2]) * 255))))
    a = max(0, min(255, int(round(float(color[3] if len(color) > 3 else 1.0) * 255))))
    return (r, g, b, a)


def textura_degradado(
    color_inicio,
    color_fin,
    orientacion: str = "horizontal",
    pasos: int = 64,
):
    """Devuelve una `Texture` RGBA cacheada de `(64, 1)` (horizontal: izquierda → derecha),
    `(1, 64)` (vertical: arriba → abajo) o `(32, 32)` (diagonal: arriba-izquierda → abajo-derecha).
    Si aún no hay ventana OpenGL, devuelve `None`."""
    if EventLoop.window is None:
        return None
    pasos = max(2, int(pasos))
    c0 = _bytes_rgba(color_inicio)
    c1 = _bytes_rgba(color_fin)

    if orientacion == "diagonal":
        lado = min(32, pasos)
        clave = (c0, c1, "d", lado)
        tex = _CACHE_DEGRADADOS.get(clave)
        if tex is not None:
            return tex
        buf = bytearray(lado * lado * 4)
        denom = max(1, (lado - 1) * 2)
        for y in range(lado):
            ny = (lado - 1) - y
            for x in range(lado):
                t = (x + ny) / denom
                base = (y * lado + x) * 4
                buf[base] = int(round(c0[0] + (c1[0] - c0[0]) * t))
                buf[base + 1] = int(round(c0[1] + (c1[1] - c0[1]) * t))
                buf[base + 2] = int(round(c0[2] + (c1[2] - c0[2]) * t))
                buf[base + 3] = int(round(c0[3] + (c1[3] - c0[3]) * t))
        datos = bytes(buf)
        tex = Texture.create(size=(lado, lado), colorfmt="rgba")
    else:
        es_vertical = orientacion == "vertical"
        clave = (c0, c1, "v" if es_vertical else "h", pasos)
        tex = _CACHE_DEGRADADOS.get(clave)
        if tex is not None:
            return tex

        buf = bytearray(pasos * 4)
        for i in range(pasos):
            t = i / (pasos - 1)
            # En OpenGL v=0 es el borde inferior y v=1 el superior.
            if es_vertical:
                t = 1.0 - t
            base = i * 4
            buf[base] = int(round(c0[0] + (c1[0] - c0[0]) * t))
            buf[base + 1] = int(round(c0[1] + (c1[1] - c0[1]) * t))
            buf[base + 2] = int(round(c0[2] + (c1[2] - c0[2]) * t))
            buf[base + 3] = int(round(c0[3] + (c1[3] - c0[3]) * t))
        datos = bytes(buf)
        tam = (1, pasos) if es_vertical else (pasos, 1)
        tex = Texture.create(size=tam, colorfmt="rgba")

    def _cargar(textura):
        textura.blit_buffer(datos, colorfmt="rgba", bufferfmt="ubyte")
        textura.wrap = "clamp_to_edge"

    _cargar(tex)
    tex.add_reload_observer(_cargar)
    _CACHE_DEGRADADOS[clave] = tex
    return tex


_CACHE_IMAGENES: dict[str, Texture] = {}


def textura_imagen(ruta: str):
    """Carga y cachea una textura de imagen (p. ej. `fondo_aero.jpg`). Devuelve `None` si no hay
    ventana OpenGL o si el archivo no existe."""
    if not ruta or EventLoop.window is None:
        return None
    tex = _CACHE_IMAGENES.get(ruta)
    if tex is not None:
        return tex
    try:
        from kivy.core.image import Image as CoreImage
        tex = CoreImage(ruta, mipmap=True).texture
        if tex is not None:
            _CACHE_IMAGENES[ruta] = tex
        return tex
    except Exception:
        return None


# ------------------------------------------------------------------------------ recetas de superficie
NIVELES_SUPERFICIE = ("vidrio", "gel", "secundario", "aero_limpio", "limpio")


def _dibujar_superficie_aero(
    grupo: InstructionGroup,
    *,
    nivel: str,
    x: float,
    y: float,
    w: float,
    h: float,
    radio: float,
    fondo,
    borde,
    sombra: bool = True,
    especular: bool = True,
    color_inicio=None,
    color_fin=None,
    orientacion_degradado: str = "horizontal",
    grosor_borde: float | None = None,
):
    """Rellena `grupo` con uno de los 4 niveles de superficie Neo-Frutiger Aero (Liquid Glass)."""
    grupo.clear()
    if w <= 1 or h <= 1:
        return
    r = max(dp(1), min(float(radio), w / 2, h / 2))
    r_linea = max(dp(1), min(float(radio), w / 2 - 0.5, h / 2 - 0.5))
    ancho_linea = dp(1.2) if grosor_borde is None else grosor_borde

    if nivel == "limpio":
        nivel = "aero_limpio"

    # 1. Sombra ambiental fría + halo exterior cian sutil en Liquid Glass y gel.
    if sombra and nivel != "secundario":
        grupo.add(Color(*tema.SOMBRA))
        grupo.add(RoundedRectangle(pos=(x, y - dp(2.8)), size=(w, h), radius=[r]))
        if nivel in ("vidrio", "gel"):
            grupo.add(Color(*tema.con_alfa(tema.PRIMARIO_TURQUESA, 0.13 if nivel == "vidrio" else 0.20)))
            grupo.add(
                Line(
                    rounded_rectangle=(x - dp(1.4), y - dp(1.4), w + dp(2.8), h + dp(2.8), r + dp(1.2)),
                    width=dp(1.6),
                )
            )

    # 2. Relleno según nivel de superficie.
    if nivel == "gel":
        c_ini = color_inicio if color_inicio is not None else tema.PRIMARIO_AQUA
        c_fin = color_fin if color_fin is not None else tema.ESMERALDA
        tex = textura_degradado(c_ini, c_fin, orientacion_degradado)
        if tex is not None:
            grupo.add(Color(1.0, 1.0, 1.0, 1.0))
            grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r], texture=tex))
        else:
            grupo.add(Color(*c_ini))
            grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r]))
    else:
        tex = None
        if color_inicio is not None and color_fin is not None:
            tex = textura_degradado(color_inicio, color_fin, orientacion_degradado)
        if tex is not None:
            grupo.add(Color(1.0, 1.0, 1.0, 1.0))
            grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r], texture=tex))
        elif len(fondo) > 3 and fondo[3] > 0:
            grupo.add(Color(*fondo))
            grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r]))

    # 3. Reflejo especular curvo translúcido (solo en gel y vidrio Liquid Glass; cero en secundario y Aero Limpio).
    if especular:
        if nivel == "gel" and w > dp(10) and h > dp(10):
            grupo.add(StencilPush())
            grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r]))
            grupo.add(StencilUse())
            # Reflejo curvo vítreo prominente en la mitad superior
            grupo.add(Color(1.0, 1.0, 1.0, 0.27))
            grupo.add(
                Ellipse(
                    pos=(x - w * 0.24, y + h * 0.42),
                    size=(w * 1.48, h * 1.02),
                )
            )
            # Destello superior cristalino
            alto_banda = max(dp(3.0), min(h * 0.26, dp(24)))
            r_sup = max(dp(1.5), min(r - dp(1.5), alto_banda / 2, (w - dp(4)) / 2))
            grupo.add(Color(1.0, 1.0, 1.0, 0.34))
            grupo.add(
                RoundedRectangle(
                    pos=(x + dp(2), y + h - alto_banda - dp(1.2)),
                    size=(w - dp(4), alto_banda),
                    radius=[r_sup, r_sup, dp(4), dp(4)],
                )
            )
            grupo.add(StencilUnUse())
            grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r]))
            grupo.add(StencilPop())
            # Borde interior luminoso
            if w > dp(8) and h > dp(8):
                grupo.add(Color(1.0, 1.0, 1.0, 0.46))
                grupo.add(
                    Line(
                        rounded_rectangle=(x + dp(1.2), y + dp(1.2), w - dp(2.4), h - dp(2.4), max(dp(1), r - dp(1.2))),
                        width=dp(1.1),
                    )
                )
        elif nivel == "vidrio" and w > dp(16) and h > dp(8):
            lum = 0.299 * fondo[0] + 0.587 * fondo[1] + 0.114 * fondo[2]
            alfa_filete = 0.85 if lum >= 0.35 else 0.30
            # Reflejo suave superior Liquid Glass
            grupo.add(Color(1.0, 1.0, 1.0, alfa_filete * 0.24))
            grupo.add(
                RoundedRectangle(
                    pos=(x + dp(2.5), y + h * 0.54),
                    size=(w - dp(5), max(dp(2), h * 0.44 - dp(2))),
                    radius=[max(dp(1), r - dp(2)), max(dp(1), r - dp(2)), dp(4), dp(4)],
                )
            )
            # Borde interior especular blanco brillante (1.2 dp)
            grupo.add(Color(*tema.BORDE_BRILLO))
            grupo.add(
                Line(
                    rounded_rectangle=(x + dp(1.2), y + dp(1.2), max(2.0, w - dp(2.4)), max(2.0, h - dp(2.4)), max(dp(1), r - dp(1.2))),
                    width=dp(1.2),
                )
            )

    # 4. Borde exterior vítreo luminoso (1.2 dp).
    if len(borde) > 3 and borde[3] > 0:
        grupo.add(Color(*borde))
        grupo.add(
            Line(
                rounded_rectangle=(x, y, max(2.0, w), max(2.0, h), r_linea),
                width=ancho_linea,
            )
        )


# ------------------------------------------------------------------------------ visibilidad
class Ocultable:
    """`visible=False` saca el widget de su contenedor (no ocupa sitio ni deja el hueco del
    espaciado, a diferencia de alto 0 + opacidad 0); `visible=True` lo devuelve a su sitio."""
    visible = BooleanProperty(True)

    def on_visible(self, *args):
        if not hasattr(self, "_aplicar_visible"):
            self._aplicar_visible = Clock.create_trigger(self._colocar, -1)
        self._aplicar_visible()

    def on_parent(self, *args):
        if self.parent is not None and not self.visible:
            self.on_visible()

    def _colocar(self, *args):
        if not self.visible:
            padre = self.parent
            if padre is None:
                return
            self._padre_original = weakref.ref(padre)
            self._orden_original = list(padre.children)
            ocultos = getattr(padre, "_hijos_ocultos", None)
            if ocultos is None:
                ocultos = {}
                padre._hijos_ocultos = ocultos
            # Mantener referencia fuerte desde el padre evita que el GC destruya widgets ocultos
            # referenciados solo por WeakProxy (p. ej. `ids.panel_afinador`).
            ocultos[id(self)] = self
            padre.remove_widget(self)
            return
        ref_padre = getattr(self, "_padre_original", None)
        padre = ref_padre() if ref_padre is not None else None
        if padre is None or self.parent is not None:
            return
        orden = self._orden_original
        posicion = orden.index(self) if self in orden else 0
        indice = sum(1 for w in orden[:posicion] if w.parent is padre)
        ocultos = getattr(padre, "_hijos_ocultos", None)
        if ocultos is not None:
            ocultos.pop(id(self), None)
        self._padre_original = None
        self._orden_original = None
        padre.add_widget(self, index=indice)


class Bloque(Ocultable, BoxLayout):
    """BoxLayout que se puede ocultar (ver `Ocultable`)."""


# ------------------------------------------------------------------------------ texto e iconos
class Etiqueta(Ocultable, Label):
    """Texto que ocupa el ancho disponible, se parte en líneas y toma la altura de su contenido.
    `lineas` > 0 limita las líneas (lo que no cabe termina en «…»)."""
    lineas = NumericProperty(0)


class Icono(Label):
    icono = StringProperty("")


class IconoCirculo(Icono):
    fondo = ListProperty(list(tema.PRIMARIO_SUAVE))


# ------------------------------------------------------------------------------ pulsación
class Pulsable(ButtonBehavior):
    """Microinteracción de pulsación Neo-Frutiger Aero:
    escala `1.0 → 0.97 → 1.0` y brillo especular `+0.08` (`0.08 s` / `0.12 s`, `out_quad`).
    Conserva `capa` (`0 → 1`) por compatibilidad con reglas `.kv`."""
    capa = NumericProperty(0.0)
    escala = NumericProperty(1.0)
    brillo = NumericProperty(0.0)
    _forma_pulsacion = "rectangulo"

    def on_kv_post(self, *args):
        super().on_kv_post(*args)
        self._instalar_pulsacion()

    def _radio_pulsacion(self) -> float:
        base = float(getattr(self, "radio", dp(tema.RADIO_BOTON)))
        return max(dp(1), min(base, self.width / 2, self.height / 2))

    def _instalar_pulsacion(self):
        if getattr(self, "_pulsable_listo", False):
            return
        self._pulsable_listo = True

        self._grupo_escala_antes = InstructionGroup()
        self._grupo_escala_antes.add(PushMatrix())
        self._inst_escala = Scale(1.0, 1.0, 1.0)
        self._inst_escala.origin = self.center
        self._grupo_escala_antes.add(self._inst_escala)
        self.canvas.before.insert(0, self._grupo_escala_antes)

        self._grupo_escala_despues = InstructionGroup()
        self._color_brillo = Color(1.0, 1.0, 1.0, 0.0)
        self._grupo_escala_despues.add(self._color_brillo)
        if self._forma_pulsacion == "elipse":
            self._figura_brillo = Ellipse(pos=self.pos, size=self.size)
        else:
            self._figura_brillo = RoundedRectangle(
                pos=self.pos,
                size=self.size,
                radius=[self._radio_pulsacion()],
            )
        self._grupo_escala_despues.add(self._figura_brillo)
        self._grupo_escala_despues.add(PopMatrix())
        self.canvas.after.add(self._grupo_escala_despues)

        self.bind(
            pos=self._actualizar_pulsacion,
            size=self._actualizar_pulsacion,
            escala=self._actualizar_pulsacion,
            brillo=self._actualizar_pulsacion,
        )
        if hasattr(self, "radio"):
            self.bind(radio=self._actualizar_pulsacion)
        self._actualizar_pulsacion()

    def _actualizar_pulsacion(self, *args):
        if not getattr(self, "_pulsable_listo", False):
            return
        s = float(self.escala)
        self._inst_escala.origin = self.center
        self._inst_escala.xyz = (s, s, 1.0)
        self._color_brillo.rgba = (1.0, 1.0, 1.0, max(0.0, float(self.brillo)))
        self._figura_brillo.pos = self.pos
        self._figura_brillo.size = self.size
        if self._forma_pulsacion != "elipse":
            self._figura_brillo.radius = [self._radio_pulsacion()]

    def on_state(self, _instancia, estado):
        self._instalar_pulsacion()
        Animation.cancel_all(self, "capa", "escala", "brillo")
        if estado == "down":
            Animation(
                capa=1.0,
                escala=0.96,
                brillo=0.10,
                d=tema.DURACION_PULSACION_ENTRADA,
                t="out_quad",
            ).start(self)
        else:
            Animation(
                capa=0.0,
                escala=1.0,
                brillo=0.0,
                d=tema.DURACION_PULSACION_SALIDA,
                t="out_back",
            ).start(self)


TRANSPARENTE = (0, 0, 0, 0)
# variante → (fondo, texto, borde)
COLORES_BOTON = {
    "primario": (
        tema.PRIMARIO_AQUA,
        tema.SOBRE_PRIMARIO,
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.24),
    ),
    "hero": (
        tema.PRIMARIO,
        tema.SOBRE_PRIMARIO,
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.24),
    ),
    "secundario": (tema.SUPERFICIE_CONTROL, tema.TINTA, tema.BORDE_CONTROL),
    "contorno": (tema.SUPERFICIE_CONTROL, tema.TINTA, tema.BORDE_CONTROL),
    "tonal": (tema.PRIMARIO_SUAVE, tema.PRIMARIO_OSCURO, tema.BORDE),
    "texto": (TRANSPARENTE, tema.PRIMARIO, TRANSPARENTE),
    "claro": (
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.90),
        tema.PRIMARIO_OSCURO,
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.95),
    ),
    "acento": (
        tema.ACENTO,
        tema.SOBRE_PRIMARIO,
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.24),
    ),
}
COLORES_BOTON_ICONO = {
    "plano": (TRANSPARENTE, tema.TINTA_SUAVE, TRANSPARENTE),
    "tonal": (tema.SUPERFICIE_2, tema.TINTA, tema.BORDE),
    "secundario": (tema.SUPERFICIE_CONTROL, tema.TINTA, tema.BORDE_CONTROL),
    "contorno": (tema.SUPERFICIE_CONTROL, tema.TINTA, tema.BORDE_CONTROL),
    "primario": (tema.PRIMARIO_AQUA, tema.SOBRE_PRIMARIO, TRANSPARENTE),
    "claro": (
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.20),
        tema.SOBRE_PRIMARIO,
        tema.con_alfa(tema.SOBRE_PRIMARIO, 0.30),
    ),
}


class _Coloreado:
    """`fondo`, `tinta` y `borde` según `variante` (y `activo`, si lo hay)."""
    fondo = ListProperty(list(TRANSPARENTE))
    tinta = ListProperty(list(tema.TINTA))
    borde = ListProperty(list(TRANSPARENTE))
    _TABLA = {}

    def on_kv_post(self, *args):
        self._colorear()
        super().on_kv_post(*args)

    def on_variante(self, *args):
        self._colorear()

    def _colorear(self, *args):
        fondo, tinta, borde = self._TABLA[self.variante]
        if getattr(self, "activo", False):
            fondo, tinta, borde = tema.PRIMARIO_SUAVE, tema.PRIMARIO, tema.PRIMARIO_AQUA
        self.fondo, self.tinta, self.borde = list(fondo), list(tinta), list(borde)


class Boton(_Coloreado, Pulsable, Label):
    """Botón Neo-Frutiger Aero:
    - `"primario"` / `"hero"` / `"acento"`: gel con degradado cacheado + banda especular superior (45 %).
    - `"secundario"` / `"contorno"`: vidrio blanco plano (`0.78`) + `BORDE_CONTROL` (`1 dp`), sin bisel.
    - `"tonal"` / `"claro"` / `"texto"`: variantes complementarias."""
    texto = StringProperty("")
    icono = StringProperty("")
    variante = OptionProperty("primario", options=tuple(COLORES_BOTON))
    relleno_x = NumericProperty(dp(20))
    ajustar = BooleanProperty(False)
    radio = NumericProperty(dp(tema.RADIO_BOTON))
    brillo_periodico = BooleanProperty(False)
    _fase_destello = NumericProperty(-0.4)
    _TABLA = COLORES_BOTON

    def on_kv_post(self, *args):
        if not getattr(self, "_boton_lienzo_listo", False):
            self._boton_lienzo_listo = True
            self._anim_destello = None
            self.canvas.before.clear()
            self._grupo_fondo = InstructionGroup()
            self.canvas.before.add(self._grupo_fondo)
            self._grupo_destello = InstructionGroup()
            self.canvas.after.add(self._grupo_destello)
            self._redibujar_boton = Clock.create_trigger(self._dibujar_boton, -1)
            self.bind(
                pos=self._redibujar_boton,
                size=self._redibujar_boton,
                fondo=self._redibujar_boton,
                borde=self._redibujar_boton,
                variante=self._redibujar_boton,
                radio=self._redibujar_boton,
                brillo_periodico=self._gestionar_destello,
                _fase_destello=self._dibujar_destello,
                parent=self._gestionar_destello,
            )
        super().on_kv_post(*args)
        self._dibujar_boton()
        self._gestionar_destello()

    def _gestionar_destello(self, *args):
        if getattr(self, "_anim_destello", None) is not None:
            self._anim_destello.cancel(self)
            self._anim_destello = None
        if self.brillo_periodico and self.parent is not None:
            self._fase_destello = -0.35
            anim = (
                Animation(_fase_destello=-0.35, d=2.6)
                + Animation(_fase_destello=1.35, d=0.95, t="in_out_quad")
            )
            anim.repeat = True
            self._anim_destello = anim
            anim.start(self)
        else:
            self._fase_destello = -0.4
            grupo = getattr(self, "_grupo_destello", None)
            if grupo is not None:
                grupo.clear()

    def _dibujar_destello(self, *args):
        grupo = getattr(self, "_grupo_destello", None)
        if grupo is None:
            return
        grupo.clear()
        f = float(self._fase_destello)
        if not self.brillo_periodico or f < -0.2 or f > 1.25 or self.width <= dp(20) or self.height <= dp(10):
            return
        r = max(dp(1), min(float(self.radio), self.width / 2, self.height / 2))
        cx = self.x + self.width * f
        ancho_haz = max(dp(18), self.width * 0.22)
        grupo.add(StencilPush())
        grupo.add(RoundedRectangle(pos=self.pos, size=self.size, radius=[r]))
        grupo.add(StencilUse())
        grupo.add(Color(1.0, 1.0, 1.0, 0.42))
        grupo.add(
            Line(
                points=[cx - ancho_haz * 0.45, self.y - dp(4), cx + ancho_haz * 0.45, self.top + dp(4)],
                width=ancho_haz * 0.36,
            )
        )
        grupo.add(Color(1.0, 1.0, 1.0, 0.24))
        grupo.add(
            Line(
                points=[cx - ancho_haz * 0.45 + dp(10), self.y - dp(4), cx + ancho_haz * 0.45 + dp(10), self.top + dp(4)],
                width=ancho_haz * 0.14,
            )
        )
        grupo.add(StencilUnUse())
        grupo.add(RoundedRectangle(pos=self.pos, size=self.size, radius=[r]))
        grupo.add(StencilPop())

    def _dibujar_boton(self, *args):
        grupo = getattr(self, "_grupo_fondo", None)
        if grupo is None:
            return
        var = self.variante
        if var == "primario":
            _dibujar_superficie_aero(
                grupo,
                nivel="gel",
                x=self.x,
                y=self.y,
                w=self.width,
                h=self.height,
                radio=self.radio,
                fondo=self.fondo,
                borde=self.borde,
                sombra=True,
                especular=True,
                color_inicio=tema.PRIMARIO_AQUA,
                color_fin=tema.ESMERALDA,
            )
        elif var == "hero":
            _dibujar_superficie_aero(
                grupo,
                nivel="gel",
                x=self.x,
                y=self.y,
                w=self.width,
                h=self.height,
                radio=self.radio,
                fondo=self.fondo,
                borde=self.borde,
                sombra=True,
                especular=True,
                color_inicio=tema.PRIMARIO,
                color_fin=tema.PRIMARIO_AQUA,
            )
        elif var == "acento":
            _dibujar_superficie_aero(
                grupo,
                nivel="gel",
                x=self.x,
                y=self.y,
                w=self.width,
                h=self.height,
                radio=self.radio,
                fondo=self.fondo,
                borde=self.borde,
                sombra=True,
                especular=True,
                color_inicio=tema.ACENTO,
                color_fin=mezcla(tema.ACENTO, tema.SOBRE_PRIMARIO, 0.14),
            )
        elif var in ("secundario", "contorno"):
            _dibujar_superficie_aero(
                grupo,
                nivel="secundario",
                x=self.x,
                y=self.y,
                w=self.width,
                h=self.height,
                radio=self.radio,
                fondo=self.fondo,
                borde=self.borde,
                sombra=False,
                especular=False,
            )
        elif var == "claro":
            _dibujar_superficie_aero(
                grupo,
                nivel="vidrio",
                x=self.x,
                y=self.y,
                w=self.width,
                h=self.height,
                radio=max(self.radio, self.height / 2),
                fondo=self.fondo,
                borde=self.borde,
                sombra=True,
                especular=True,
            )
        else:
            _dibujar_superficie_aero(
                grupo,
                nivel="secundario",
                x=self.x,
                y=self.y,
                w=self.width,
                h=self.height,
                radio=self.radio,
                fondo=self.fondo,
                borde=self.borde,
                sombra=False,
                especular=False,
            )

    def contenido(self, texto, icono, tam_icono):
        partes = []
        if icono and glifo(icono):
            partes.append(f"[font=Icons][size={int(tam_icono)}]{glifo(icono)}[/size][/font]")
        if texto:
            partes.append(texto.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;"))
        return "  ".join(partes)


class BotonPulso(Boton):
    """Botón gel principal de práctica:
    - En espera («Empezar»): animación suave de respiración luminosa (si `respirar=True`).
    - Escuchando («Pausar»): 3 ondas acústicas concéntricas reactivas a `nivel_dbfs` (`30 Hz`, `lerp 0.20`)."""
    escuchando = BooleanProperty(False)
    respirar = BooleanProperty(True)
    nivel_dbfs = NumericProperty(-60.0)

    def __init__(self, **kwargs):
        self._evento_pulso = None
        self._pulso_suave = 0.0
        self._fase_pulso = 0.0
        super().__init__(**kwargs)
        self.bind(
            escuchando=self._gestionar_pulso,
            respirar=self._gestionar_pulso,
            parent=self._gestionar_pulso,
            pos=self._dibujar_pulso,
            size=self._dibujar_pulso,
            radio=self._dibujar_pulso,
        )

    def on_kv_post(self, *args):
        super().on_kv_post(*args)
        if not getattr(self, "_pulso_listo", False):
            self._pulso_listo = True
            self._grupo_pulso = InstructionGroup()
            self.canvas.before.insert(0, self._grupo_pulso)
        self._gestionar_pulso()

    def _gestionar_pulso(self, *args):
        activo = (bool(self.escuchando) or bool(self.respirar)) and self.parent is not None
        if activo:
            if self._evento_pulso is None:
                self._evento_pulso = Clock.schedule_interval(self._tick_pulso, 1.0 / 30.0)
            self._dibujar_pulso()
        else:
            if self._evento_pulso is not None:
                self._evento_pulso.cancel()
                self._evento_pulso = None
            self._pulso_suave = 0.0
            self._fase_pulso = 0.0
            grupo = getattr(self, "_grupo_pulso", None)
            if grupo is not None:
                grupo.clear()

    def _tick_pulso(self, dt):
        if (not self.escuchando and not self.respirar) or self.parent is None:
            self._gestionar_pulso()
            return False
        vel = 2.6 if self.escuchando else 1.8
        self._fase_pulso = (self._fase_pulso + dt * vel) % (math.pi * 2.0)
        if self.escuchando:
            frac_db = max(0.0, min(1.0, (float(self.nivel_dbfs) + 60.0) / 48.0))
            respiracion = 0.28 + 0.16 * (0.5 + 0.5 * math.sin(self._fase_pulso))
            objetivo = max(respiracion, min(1.0, 0.30 + 0.70 * frac_db))
            self._pulso_suave += (objetivo - self._pulso_suave) * 0.20
        else:
            objetivo = 0.5 + 0.5 * math.sin(self._fase_pulso)
            self._pulso_suave += (objetivo - self._pulso_suave) * 0.14
        self._dibujar_pulso()
        return True

    def _dibujar_pulso(self, *args):
        grupo = getattr(self, "_grupo_pulso", None)
        if grupo is None:
            return
        grupo.clear()
        if (not self.escuchando and not self.respirar) or self.width <= 2 or self.height <= 2:
            return
        base_r = max(dp(4), min(float(self.radio), self.height / 2))
        if self.escuchando:
            amp = max(0.18, min(1.0, self._pulso_suave))
            # Halo vítreo reactivo inmediato + 3 ondas acústicas concéntricas
            m_halo = dp(3.0) + dp(3.0) * amp
            grupo.add(Color(*tema.con_alfa(tema.PRIMARIO_TURQUESA, 0.18 * (0.6 + 0.4 * amp))))
            grupo.add(
                RoundedRectangle(
                    pos=(self.x - m_halo, self.y - m_halo),
                    size=(self.width + 2 * m_halo, self.height + 2 * m_halo),
                    radius=[base_r + m_halo * 0.6],
                )
            )
            anillos = (
                (dp(5.0) + dp(4.5) * amp, 0.36 * (0.65 + 0.35 * amp), dp(1.8)),
                (dp(11.0) + dp(8.5) * amp, 0.22 * (0.65 + 0.35 * amp), dp(1.4)),
                (dp(18.0) + dp(12.5) * amp, 0.11 * (0.65 + 0.35 * amp), dp(1.1)),
            )
            for margen, alfa, grosor in anillos:
                grupo.add(Color(*tema.con_alfa(tema.PRIMARIO_AQUA, alfa)))
                grupo.add(
                    Line(
                        rounded_rectangle=(
                            self.x - margen,
                            self.y - margen,
                            self.width + 2 * margen,
                            self.height + 2 * margen,
                            base_r + margen * 0.65,
                        ),
                        width=grosor,
                    )
                )
        else:
            # Respiración luminosa suave en «Empezar»
            resp = max(0.0, min(1.0, self._pulso_suave))
            m1 = dp(2.5) + dp(4.0) * resp
            grupo.add(Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.10 + 0.14 * resp)))
            grupo.add(
                RoundedRectangle(
                    pos=(self.x - m1, self.y - m1),
                    size=(self.width + 2 * m1, self.height + 2 * m1),
                    radius=[base_r + m1 * 0.55],
                )
            )
            m2 = dp(4.5) + dp(5.5) * resp
            grupo.add(Color(*tema.con_alfa(tema.ESMERALDA, 0.14 + 0.16 * resp)))
            grupo.add(
                Line(
                    rounded_rectangle=(
                        self.x - m2,
                        self.y - m2,
                        self.width + 2 * m2,
                        self.height + 2 * m2,
                        base_r + m2 * 0.6,
                    ),
                    width=dp(1.2),
                )
            )


class BotonIcono(Ocultable, _Coloreado, Pulsable, Label):
    icono = StringProperty("")
    variante = OptionProperty("plano", options=tuple(COLORES_BOTON_ICONO))
    activo = BooleanProperty(False)
    _TABLA = COLORES_BOTON_ICONO
    _forma_pulsacion = "elipse"

    def on_kv_post(self, *args):
        if not getattr(self, "_icono_lienzo_listo", False):
            self._icono_lienzo_listo = True
            self.canvas.before.clear()
            self._grupo_fondo = InstructionGroup()
            self.canvas.before.add(self._grupo_fondo)
            self._redibujar_icono = Clock.create_trigger(self._dibujar_icono, -1)
            self.bind(
                pos=self._redibujar_icono,
                size=self._redibujar_icono,
                fondo=self._redibujar_icono,
                borde=self._redibujar_icono,
                variante=self._redibujar_icono,
                activo=self._redibujar_icono,
            )
        super().on_kv_post(*args)
        self._dibujar_icono()

    def _dibujar_icono(self, *args):
        grupo = getattr(self, "_grupo_fondo", None)
        if grupo is None:
            return
        grupo.clear()
        if self.width <= 1 or self.height <= 1:
            return
        if self.variante == "primario" and not self.activo:
            tex = textura_degradado(tema.PRIMARIO_AQUA, tema.ESMERALDA, "horizontal")
            if tex is not None:
                grupo.add(Color(1.0, 1.0, 1.0, 1.0))
                grupo.add(Ellipse(pos=self.pos, size=self.size, texture=tex))
            else:
                grupo.add(Color(*self.fondo))
                grupo.add(Ellipse(pos=self.pos, size=self.size))
            grupo.add(Color(1.0, 1.0, 1.0, 0.22))
            grupo.add(
                Ellipse(
                    pos=(self.x + dp(3), self.y + self.height * 0.52),
                    size=(max(0.0, self.width - dp(6)), max(0.0, self.height * 0.42)),
                )
            )
        elif len(self.fondo) > 3 and self.fondo[3] > 0:
            grupo.add(Color(*self.fondo))
            grupo.add(Ellipse(pos=self.pos, size=self.size))
        if len(self.borde) > 3 and self.borde[3] > 0:
            grupo.add(Color(*self.borde))
            grupo.add(
                Line(
                    ellipse=(self.x + 0.5, self.y + 0.5, self.width - 1, self.height - 1),
                    width=dp(1),
                )
            )

    def on_activo(self, *args):
        self._colorear()


class Opcion(Pulsable, BoxLayout):
    """Tarjeta seleccionable: inactiva en estilo secundario limpio (`0.78` + `BORDE_CONTROL`),
    activa con relleno suave y borde luminoso cian (`tono="aqua"`) o esmeralda (`tono="esmeralda"`)
    más la marca ✓ (el color no es la única señal)."""
    texto = StringProperty("")
    detalle = StringProperty("")
    icono = StringProperty("")
    dibujo = StringProperty("")       # «guitarra», «piano»…: ilustración en lugar del icono
    activa = BooleanProperty(False)
    habilitada = BooleanProperty(True)
    t_activa = NumericProperty(0.0)
    tono = OptionProperty("aqua", options=("aqua", "esmeralda"))
    radio = NumericProperty(dp(tema.RADIO_BOTON))

    def on_kv_post(self, *args):
        if not getattr(self, "_opcion_lienzo_listo", False):
            self._opcion_lienzo_listo = True
            self.canvas.before.clear()
            self._grupo_fondo = InstructionGroup()
            self.canvas.before.add(self._grupo_fondo)
            self._redibujar_opcion = Clock.create_trigger(self._dibujar_opcion, -1)
            self.bind(
                pos=self._redibujar_opcion,
                size=self._redibujar_opcion,
                t_activa=self._redibujar_opcion,
                tono=self._redibujar_opcion,
                radio=self._redibujar_opcion,
            )
        self.t_activa = 1.0 if self.activa else 0.0
        super().on_kv_post(*args)
        self._dibujar_opcion()

    def _dibujar_opcion(self, *args):
        grupo = getattr(self, "_grupo_fondo", None)
        if grupo is None:
            return
        t = float(self.t_activa)
        fondo_activo = tema.ESMERALDA_SUAVE if self.tono == "esmeralda" else tema.PRIMARIO_SUAVE
        borde_activo = tema.ESMERALDA if self.tono == "esmeralda" else tema.PRIMARIO_AQUA
        fondo = mezcla(tema.SUPERFICIE_CONTROL, fondo_activo, t)
        borde = mezcla(tema.BORDE_CONTROL, borde_activo, t)
        _dibujar_superficie_aero(
            grupo,
            nivel="vidrio" if t > 0.05 else "secundario",
            x=self.x,
            y=self.y,
            w=self.width,
            h=self.height,
            radio=self.radio,
            fondo=fondo,
            borde=borde,
            sombra=t > 0.35,
            especular=t > 0.25,
            grosor_borde=dp(1) + dp(0.6) * t,
        )

    def on_activa(self, *args):
        Animation.cancel_all(self, "t_activa")
        Animation(
            t_activa=1.0 if self.activa else 0.0,
            d=tema.DURACION_FILTRO,
            t="out_cubic",
        ).start(self)

    def on_release(self):
        pass


class GrupoOpciones(GridLayout):
    """Rejilla de `Opcion`: columnas según el ancho (`ancho_minimo` por opción, como mucho
    `max_columnas`) y todas las filas con la altura de la opción más alta."""
    ancho_minimo = NumericProperty(dp(140))
    max_columnas = NumericProperty(0)       # 0: tantas como opciones

    def __init__(self, **kwargs):
        self._aplazado = Clock.create_trigger(self._recalcular, -1)
        super().__init__(**kwargs)
        self.bind(width=self._aplazado, children=self._aplazado, ancho_minimo=self._aplazado)

    def add_widget(self, widget, *args, **kwargs):
        super().add_widget(widget, *args, **kwargs)
        widget.bind(minimum_height=self._aplazado)
        self._aplazado()

    def _recalcular(self, *args):
        n = len(self.children)
        if not n:
            return
        tope = int(self.max_columnas) or n
        hueco = self.spacing[0] if isinstance(self.spacing, (list, tuple)) else self.spacing
        caben = int((self.width + hueco) // (self.ancho_minimo + hueco)) if self.width > 1 else 1
        cols = max(1, min(tope, n, caben))
        # reparto equilibrado: 4 opciones en 3 columnas → 2 + 2
        filas = -(-n // cols)
        cols = -(-n // filas)
        self.cols = cols
        alto = max((getattr(c, "minimum_height", c.height) for c in self.children), default=dp(48))
        self.row_default_height = max(dp(tema.ALTO_TOQUE), alto)


class Columnas(BoxLayout):
    """Dos columnas desde `ancho_corte`; una sola por debajo. Las columnas son hijos con
    `size_hint_y: None` y `height: self.minimum_height`."""
    ancho_corte = NumericProperty(dp(860))
    amplia = BooleanProperty(False)

    def on_width(self, *args):
        self.amplia = self.width >= self.ancho_corte
        self.orientation = "horizontal" if self.amplia else "vertical"


class Superficie(Ocultable, BoxLayout):
    """Contenedor con los 4 niveles de superficie Neo-Frutiger Aero:
    - `"vidrio"` (por defecto): vidrio esmerilado (`SUPERFICIE` 0.82, sombra `-2 dp`, `BORDE` `1 dp`,
      filete especular blanco superior `1.2 dp` recortado `14 dp` en los costados).
    - `"gel"`: degradado cacheado `color_inicio → color_fin` + banda especular superior (45 %).
    - `"secundario"`: vidrio blanco plano `0.78` + `BORDE_CONTROL` `1 dp`, sin bisel ni brillo.
    - `"aero_limpio"` (o `"limpio"`): `SUPERFICIE_LIMPIA` `0.96` + `BORDE` al `0.70`, cero brillos."""
    nivel = OptionProperty("vidrio", options=NIVELES_SUPERFICIE)
    fondo = ListProperty(list(tema.SUPERFICIE))
    borde = ListProperty(list(tema.BORDE))
    radio = NumericProperty(dp(tema.RADIO))
    sombra = BooleanProperty(True)
    especular = BooleanProperty(True)
    degradado = BooleanProperty(False)
    color_inicio = ListProperty(list(tema.PRIMARIO))
    color_fin = ListProperty(list(tema.PRIMARIO_AQUA))
    orientacion_degradado = OptionProperty("horizontal", options=("horizontal", "vertical", "diagonal"))

    def on_kv_post(self, *args):
        if not getattr(self, "_superficie_lista", False):
            self._superficie_lista = True
            self.canvas.before.clear()
            self._grupo_fondo = InstructionGroup()
            self.canvas.before.add(self._grupo_fondo)
            self._redibujar_superficie = Clock.create_trigger(self._dibujar_superficie, -1)
            self.bind(
                pos=self._redibujar_superficie,
                size=self._redibujar_superficie,
                nivel=self._redibujar_superficie,
                fondo=self._redibujar_superficie,
                borde=self._redibujar_superficie,
                radio=self._redibujar_superficie,
                sombra=self._redibujar_superficie,
                especular=self._redibujar_superficie,
                degradado=self._redibujar_superficie,
                color_inicio=self._redibujar_superficie,
                color_fin=self._redibujar_superficie,
                orientacion_degradado=self._redibujar_superficie,
            )
        super().on_kv_post(*args)
        self._dibujar_superficie()

    def _colores_efectivos(self):
        nivel = "aero_limpio" if self.nivel == "limpio" else self.nivel
        fondo = self.fondo
        borde = self.borde
        es_fondo_defecto = tuple(round(v, 3) for v in fondo) == tuple(
            round(v, 3) for v in tema.SUPERFICIE
        )
        es_borde_defecto = tuple(round(v, 3) for v in borde) == tuple(
            round(v, 3) for v in tema.BORDE
        )
        if nivel == "secundario":
            if es_fondo_defecto:
                fondo = tema.SUPERFICIE_CONTROL
            if es_borde_defecto:
                borde = tema.BORDE_CONTROL
        elif nivel == "aero_limpio":
            if es_fondo_defecto:
                fondo = tema.SUPERFICIE_LIMPIA
            if es_borde_defecto:
                borde = tema.con_alfa(tema.BORDE, 0.70)
        elif nivel == "gel":
            if es_borde_defecto:
                borde = tema.con_alfa(tema.SOBRE_PRIMARIO, 0.24)
        return nivel, fondo, borde

    def _dibujar_superficie(self, *args):
        grupo = getattr(self, "_grupo_fondo", None)
        if grupo is None:
            return
        nivel, fondo, borde = self._colores_efectivos()
        usar_deg = nivel == "gel" or bool(self.degradado)
        especular = bool(self.especular) and nivel in ("vidrio", "gel")
        sombra = bool(self.sombra) and nivel != "secundario"
        _dibujar_superficie_aero(
            grupo,
            nivel=nivel,
            x=self.x,
            y=self.y,
            w=self.width,
            h=self.height,
            radio=self.radio,
            fondo=fondo,
            borde=borde,
            sombra=sombra,
            especular=especular,
            color_inicio=self.color_inicio if usar_deg else None,
            color_fin=self.color_fin if usar_deg else None,
            orientacion_degradado=self.orientacion_degradado,
        )


class SuperficieGel(Superficie):
    """Superficie de nivel 2 (gel primario / hero con degradado y reflejo superior)."""
    nivel = OptionProperty("gel", options=NIVELES_SUPERFICIE)
    radio = NumericProperty(dp(tema.RADIO_HERO))


class SuperficieSecundaria(Superficie):
    """Superficie de nivel 3 (vidrio blanco plano 0.78 + BORDE_CONTROL, cero brillo pesado)."""
    nivel = OptionProperty("secundario", options=NIVELES_SUPERFICIE)
    sombra = BooleanProperty(False)
    especular = BooleanProperty(False)


class SuperficieLimpia(Superficie):
    """Superficie de nivel 4 («Aero Limpio» para pentagrama y guía de instrumento)."""
    nivel = OptionProperty("aero_limpio", options=NIVELES_SUPERFICIE)
    especular = BooleanProperty(False)


class TarjetaPulsable(Pulsable, Superficie):
    def on_kv_post(self, *args):
        if not getattr(self, "_tarjeta_pulsable_lista", False):
            self._tarjeta_pulsable_lista = True
            # Sustituye el oscurecimiento heredado de `componentes.kv` por el brillo `+0.08` de `Pulsable`.
            self.canvas.after.clear()
        super().on_kv_post(*args)


class FilaPartitura(TarjetaPulsable):
    """Partitura de la biblioteca (se crea desde Python con sus datos)."""
    __events__ = ("on_borrar",)

    titulo = StringProperty("")
    detalle = StringProperty("")
    existe = BooleanProperty(True)
    instrumento = StringProperty("partitura")

    def on_borrar(self):
        pass


class FilaSesion(Superficie):
    titulo = StringProperty("")
    detalle = StringProperty("")
    porcentaje = NumericProperty(0)


class FilaPartituraProgreso(Superficie):
    titulo = StringProperty("")
    detalle = StringProperty("")
    mejor = NumericProperty(0)


class Chip(BoxLayout):
    texto = StringProperty("")
    icono = StringProperty("")
    color = ListProperty(list(tema.TINTA_SUAVE))
    fondo = ListProperty(list(tema.SUPERFICIE_2))


class EstadoPildora(Chip):
    """Píldora de estado de evaluación (`clave` de `tema.ESTADOS`) con transición de color."""
    clave = StringProperty("neutro")

    def on_kv_post(self, *args):
        super().on_kv_post(*args)
        self._aplicar(animar=False)

    def on_clave(self, *args):
        self._aplicar(animar=True)

    def _aplicar(self, animar=True):
        color, fondo, icono, texto = tema.ESTADOS.get(self.clave, tema.ESTADOS["neutro"])
        self.icono, self.texto = icono, texto
        Animation.cancel_all(self, "color", "fondo")
        if animar:
            Animation(
                color=list(color),
                fondo=list(fondo),
                d=tema.DURACION_FILTRO,
                t="out_cubic",
            ).start(self)
        else:
            self.color, self.fondo = list(color), list(fondo)


class BarraSuperior(BoxLayout):
    titulo = StringProperty("")
    atras = BooleanProperty(True)
    fuente = StringProperty(tema.FUENTE_ROTULO)

    def on_atras_pulsado(self):
        from kivy.app import App
        App.get_running_app().atras()


class ItemNavMovil(Pulsable, BoxLayout):
    """Pestaña de la barra inferior móvil (`Window.width < 600 dp`) con píldora aqua activa."""
    icono = StringProperty("")
    texto = StringProperty("")
    activo = BooleanProperty(False)
    t_activo = NumericProperty(0.0)
    radio = NumericProperty(dp(18))

    def on_kv_post(self, *args):
        if not getattr(self, "_nav_lienzo_listo", False):
            self._nav_lienzo_listo = True
            self._grupo_pildora = InstructionGroup()
            self.canvas.before.add(self._grupo_pildora)
            self._redibujar_nav = Clock.create_trigger(self._dibujar_pildora, -1)
            self.bind(
                pos=self._redibujar_nav,
                size=self._redibujar_nav,
                t_activo=self._redibujar_nav,
            )
        self.t_activo = 1.0 if self.activo else 0.0
        super().on_kv_post(*args)
        self._dibujar_pildora()

    def on_activo(self, *args):
        Animation.cancel_all(self, "t_activo")
        Animation(
            t_activo=1.0 if self.activo else 0.0,
            d=tema.DURACION_FILTRO,
            t="out_cubic",
        ).start(self)

    def _dibujar_pildora(self, *args):
        grupo = getattr(self, "_grupo_pildora", None)
        if grupo is None:
            return
        grupo.clear()
        t = float(self.t_activo)
        if t <= 0.02 or self.width <= 4 or self.height <= 4:
            return
        mx, my = dp(4), dp(5)
        x = self.x + mx
        y = self.y + my
        w = max(dp(2), self.width - 2 * mx)
        h = max(dp(2), self.height - 2 * my)
        r = min(h / 2, dp(22))
        grupo.add(Color(*tema.con_alfa(tema.PRIMARIO_SUAVE, 0.92 * t)))
        grupo.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[r]))
        grupo.add(Color(1.0, 1.0, 1.0, 0.55 * t))
        grupo.add(
            RoundedRectangle(
                pos=(x + dp(6), y + h * 0.55),
                size=(max(dp(2), w - dp(12)), h * 0.34),
                radius=[r * 0.6],
            )
        )
        grupo.add(Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.58 * t)))
        grupo.add(Line(rounded_rectangle=(x, y, w, h, r), width=dp(1.1)))


# ------------------------------------------------------------------------------ dibujos de estado
class _Dibujo(Ocultable, Widget):
    def __init__(self, **kwargs):
        self._redibujar = Clock.create_trigger(self.redibujar, -1)
        super().__init__(**kwargs)
        self.bind(pos=self._redibujar, size=self._redibujar)

    def redibujar(self, *args):
        pass


class BarraProgreso(_Dibujo):
    """Barra líquida de 0 a 1 con transición suave y degradado `PRIMARIO_AQUA → ESMERALDA`.
    Con `buscable`, se puede arrastrar y llama a `al_buscar(fraccion)`; sin él es de solo lectura."""
    valor = NumericProperty(0)
    mostrado = NumericProperty(0)
    color = ListProperty(list(tema.PRIMARIO))
    degradado = BooleanProperty(True)
    buscable = BooleanProperty(False)
    al_buscar = ObjectProperty(None, allownone=True)
    animar = BooleanProperty(True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(
            mostrado=self._redibujar,
            color=self._redibujar,
            degradado=self._redibujar,
            buscable=self._redibujar,
        )

    def on_valor(self, *args):
        Animation.cancel_all(self, "mostrado")
        destino = max(0.0, min(1.0, float(self.valor)))
        if self.animar and abs(destino - self.mostrado) < 0.5:
            Animation(mostrado=destino, d=0.2, t="out_quad").start(self)
        else:
            self.mostrado = destino

    def animar_desde_cero(self, retraso: float = 0.0):
        """Anima el llenado líquido de `0 → valor` en `0.55 s` (`out_cubic`)."""
        Animation.cancel_all(self, "mostrado")
        destino = max(0.0, min(1.0, float(self.valor)))
        self.mostrado = 0.0
        if destino <= 0.001:
            return
        def _arrancar(_dt=0):
            Animation(mostrado=destino, d=tema.DURACION_PROGRESO, t="out_cubic").start(self)
        if retraso > 0:
            Clock.schedule_once(_arrancar, retraso)
        else:
            _arrancar()

    def redibujar(self, *args):
        self.canvas.clear()
        alto = min(self.height, dp(8))
        y = self.center_y - alto / 2
        es_color_defecto = tuple(round(v, 3) for v in self.color[:3]) == tuple(
            round(v, 3) for v in tema.PRIMARIO[:3]
        )
        tex = (
            textura_degradado(tema.PRIMARIO_AQUA, tema.ESMERALDA, "horizontal")
            if (self.degradado and es_color_defecto)
            else None
        )
        with self.canvas:
            Color(*tema.SUPERFICIE_2)
            RoundedRectangle(pos=(self.x, y), size=(self.width, alto), radius=[alto / 2])
            ancho = self.width * self.mostrado
            if ancho > 0.5:
                ancho_barra = max(alto, ancho)
                if tex is not None:
                    Color(1.0, 1.0, 1.0, 1.0)
                    RoundedRectangle(
                        pos=(self.x, y),
                        size=(ancho_barra, alto),
                        radius=[alto / 2],
                        texture=tex,
                    )
                else:
                    Color(*self.color)
                    RoundedRectangle(
                        pos=(self.x, y),
                        size=(ancho_barra, alto),
                        radius=[alto / 2],
                    )
                if alto >= dp(5) and ancho_barra > dp(6):
                    Color(1.0, 1.0, 1.0, 0.28)
                    RoundedRectangle(
                        pos=(self.x + dp(2), y + alto * 0.55),
                        size=(ancho_barra - dp(4), alto * 0.32),
                        radius=[alto * 0.16],
                    )
            if self.buscable:
                Color(*tema.SOBRE_PRIMARIO)
                Ellipse(
                    pos=(self.x + ancho - dp(8), self.center_y - dp(8)),
                    size=(dp(16), dp(16)),
                )
                Color(*tema.PRIMARIO_AQUA)
                Line(
                    ellipse=(self.x + ancho - dp(8), self.center_y - dp(8), dp(16), dp(16)),
                    width=dp(1.2),
                )

    def _buscar(self, toque):
        if self.width > 0 and self.al_buscar is not None:
            fraccion = max(0.0, min(1.0, (toque.x - self.x) / self.width))
            self.valor = fraccion
            self.al_buscar(fraccion)

    def on_touch_down(self, toque):
        if self.buscable and self.collide_point(*toque.pos):
            toque.grab(self)
            self._buscar(toque)
            return True
        return super().on_touch_down(toque)

    def on_touch_move(self, toque):
        if toque.grab_current is self:
            self._buscar(toque)
            return True
        return super().on_touch_move(toque)

    def on_touch_up(self, toque):
        if toque.grab_current is self:
            toque.ungrab(self)
            return True
        return super().on_touch_up(toque)


class TiraResultados(_Dibujo):
    """Una marca por nota de la práctica con el color de su resultado (pendiente: tenue) y la
    posición actual resaltada. Sustituye a una barra de progreso genérica."""
    estados = ListProperty([])
    indice = NumericProperty(0)

    COLORES = {
        "correcta": tema.CORRECTO, "desafinada": tema.DESAFINADO,
        "nota_incorrecta": tema.ERROR, "octava_incorrecta": tema.ERROR, "fuera_de_rango": tema.ERROR,
        "sin_evaluar": tema.BORDE_FUERTE, "omitida": tema.TINTA_TENUE,
        "senal_insuficiente": tema.TINTA_TENUE, "baja_confianza": tema.TINTA_TENUE,
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(estados=self._redibujar, indice=self._redibujar)

    def redibujar(self, *args):
        self.canvas.clear()
        n = len(self.estados)
        alto = min(self.height, dp(8))
        y = self.center_y - alto / 2
        with self.canvas:
            Color(*tema.SUPERFICIE_2)
            RoundedRectangle(pos=(self.x, y), size=(self.width, alto), radius=[alto / 2])
            if not n or self.width < 4:
                return
            paso = self.width / n
            hueco = 1 if paso >= 4 else 0
            # tramos consecutivos del mismo color en un solo rectángulo
            inicio = 0
            for i in range(1, n + 1):
                if i < n and self.estados[i] == self.estados[inicio]:
                    continue
                color = self.COLORES.get(self.estados[inicio])
                if color is not None:
                    Color(*color)
                    Rectangle(pos=(self.x + inicio * paso, y), size=((i - inicio) * paso - hueco, alto))
                inicio = i
            actual = min(max(int(self.indice), 0), n - 1)
            Color(*tema.PRIMARIO_AQUA)
            ancho = max(dp(3), paso)
            RoundedRectangle(pos=(self.x + actual * paso + paso / 2 - ancho / 2, y - dp(2)),
                             size=(ancho, alto + dp(4)), radius=[dp(1.5)])


class MedidorCents(_Dibujo):
    """Afinación de la última nota oída: escala translúcida de −50 a +50 cents con la zona
    afinada (±25) en verde suave y aguja amortiguada (`lerp 0.25` a `30 Hz`)."""
    cents = ObjectProperty(None, allownone=True)
    tolerancia = NumericProperty(25)
    cents_mostrados = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        self._evento_lerp = None
        super().__init__(**kwargs)
        self.bind(cents=self._on_cents_cambiados, cents_mostrados=self._redibujar, parent=self._on_parent_cents)

    def _on_parent_cents(self, *args):
        if self.parent is None and self._evento_lerp is not None:
            self._evento_lerp.cancel()
            self._evento_lerp = None

    def _on_cents_cambiados(self, *args):
        if self.cents is None:
            if self._evento_lerp is not None:
                self._evento_lerp.cancel()
                self._evento_lerp = None
            self.cents_mostrados = None
            return
        objetivo = float(self.cents)
        if self.cents_mostrados is None:
            self.cents_mostrados = objetivo
            return
        if self._evento_lerp is None:
            self._evento_lerp = Clock.schedule_interval(self._tick_lerp, 1.0 / 30.0)

    def _tick_lerp(self, _dt):
        if self.cents is None or self.parent is None:
            self._evento_lerp = None
            return False
        objetivo = float(self.cents)
        actual = float(self.cents_mostrados) if self.cents_mostrados is not None else objetivo
        siguiente = actual + (objetivo - actual) * 0.25
        if abs(objetivo - siguiente) < 0.15:
            self.cents_mostrados = objetivo
            self._evento_lerp = None
            return False
        self.cents_mostrados = siguiente
        return True

    def redibujar(self, *args):
        self.canvas.clear()
        if self.width < dp(60):
            return
        izq, der = self.x + dp(22), self.right - dp(22)
        ancho = der - izq
        y = self.y + self.height * 0.62

        def x_de(c):
            return izq + (max(-50.0, min(50.0, c)) + 50.0) / 100.0 * ancho

        with self.canvas:
            # Pista translúcida con borde fino
            Color(*tema.SUPERFICIE_2)
            RoundedRectangle(pos=(izq, y - dp(4)), size=(ancho, dp(8)), radius=[dp(4)])
            Color(*tema.BORDE)
            Line(rounded_rectangle=(izq, y - dp(4), ancho, dp(8), dp(4)), width=dp(0.8))
            # Zona afinada central (±tolerancia) en verde translúcido
            x_tol_izq = x_de(-self.tolerancia)
            w_tol = x_de(self.tolerancia) - x_tol_izq
            Color(*tema.con_alfa(tema.ESMERALDA, 0.26))
            RoundedRectangle(pos=(x_tol_izq, y - dp(4)), size=(w_tol, dp(8)), radius=[dp(4)])
            Color(*tema.con_alfa(tema.ESMERALDA, 0.55))
            Line(rounded_rectangle=(x_tol_izq, y - dp(4), w_tol, dp(8), dp(4)), width=dp(0.8))
            # Marcas de referencia (-50, -25, 0, +25, +50)
            Color(*tema.BORDE_CONTROL)
            for c in (-50, -25, 0, 25, 50):
                alto_m = dp(6) if c == 0 else dp(4.5)
                Line(points=[x_de(c), y - alto_m, x_de(c), y + alto_m], width=dp(0.9 if c == 0 else 0.7))
            tam = sp(10)
            dibujo.texto("−50", izq - dp(12), y, tam, tema.TINTA_TENUE)
            dibujo.texto("+50", der + dp(12), y, tam, tema.TINTA_TENUE)
            if self.cents_mostrados is None:
                dibujo.texto("afinación (±25 cents)", (izq + der) / 2, self.y + dp(6), tam, tema.TINTA_TENUE)
                return
            c = float(self.cents_mostrados)
            color = (tema.CORRECTO if abs(c) <= self.tolerancia else
                     tema.DESAFINADO if abs(c) <= 50 else tema.ERROR)
            x = x_de(c)
            # Halo + aguja cristalina vertical
            Color(*tema.con_alfa(color, 0.28))
            RoundedRectangle(pos=(x - dp(6), y - dp(9)), size=(dp(12), dp(18)), radius=[dp(6)])
            Color(*color)
            RoundedRectangle(pos=(x - dp(3), y - dp(7)), size=(dp(6), dp(14)), radius=[dp(3)])
            Color(1.0, 1.0, 1.0, 0.75)
            RoundedRectangle(pos=(x - dp(1.2), y - dp(4)), size=(dp(2.4), dp(8)), radius=[dp(1.2)])
            etiqueta_c = float(self.cents) if self.cents is not None else c
            dibujo.texto(
                f"{etiqueta_c:+.0f} cents",
                x if izq + dp(34) < x < der - dp(34) else (izq + der) / 2,
                self.y + dp(6),
                tam,
                color,
                negrita=True,
            )


class AnilloProgreso(_Dibujo):
    """Porcentaje (0–1) como anillo con degradado aqua-esmeralda y llenado animado `0 → valor`."""
    valor = NumericProperty(0)
    mostrado = NumericProperty(0)
    color = ListProperty(list(tema.PRIMARIO))
    grosor = NumericProperty(dp(10))
    rotulo = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(mostrado=self._redibujar, color=self._redibujar, rotulo=self._redibujar)

    def on_valor(self, *args):
        Animation.cancel_all(self, "mostrado")
        Animation(mostrado=float(self.valor), d=tema.DURACION_PROGRESO, t="out_cubic").start(self)

    def animar_desde_cero(self):
        """Reinicia a 0 y anima el llenado hasta `valor` en `0.55 s` (`out_cubic`)."""
        Animation.cancel_all(self, "mostrado")
        self.mostrado = 0.0
        destino = max(0.0, min(1.0, float(self.valor)))
        if destino > 0.001:
            Animation(mostrado=destino, d=tema.DURACION_PROGRESO, t="out_cubic").start(self)

    def redibujar(self, *args):
        self.canvas.clear()
        r = min(self.width, self.height) / 2 - self.grosor
        if r <= dp(8):
            return
        cx, cy = self.center
        ancho_linea = self.grosor / 2
        with self.canvas:
            # Pista translúcida
            Color(*tema.SUPERFICIE_2)
            Line(circle=(cx, cy, r), width=ancho_linea)
            Color(*tema.con_alfa(tema.BORDE, 0.7))
            Line(circle=(cx, cy, r + ancho_linea), width=dp(0.7))
            frac = max(0.0, min(1.0, float(self.mostrado)))
            if frac > 0.001:
                total_grados = 360.0 * frac
                segmentos = max(12, int(round(total_grados / 10.0)))
                # Halo exterior suave
                Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.18))
                Line(circle=(cx, cy, r, 0, total_grados), width=ancho_linea + dp(2.5), cap="round")
                # Arco en degradado aqua -> esmeralda
                for k in range(segmentos):
                    t0 = k / segmentos
                    t1 = (k + 1) / segmentos
                    ang0 = total_grados * t0
                    ang1 = total_grados * t1
                    c = mezcla(tema.PRIMARIO_AQUA, tema.ESMERALDA, (t0 + t1) * 0.5)
                    Color(*c)
                    cap = "round" if (k == 0 or k == segmentos - 1) else "none"
                    Line(circle=(cx, cy, r, ang0, ang1), width=ancho_linea, cap=cap)
                # Filete especular interior sutil
                Color(1.0, 1.0, 1.0, 0.30)
                Line(circle=(cx, cy, r + ancho_linea * 0.25, 0, total_grados), width=dp(1.0), cap="round")
            pct_mostrado = round(100 * (self.mostrado if self.mostrado > 0.001 else self.valor))
            dibujo.texto(f"{pct_mostrado} %", cx, cy + (dp(7) if self.rotulo else 0),
                         max(sp(14), r * 0.48), tema.TINTA, negrita=True)
            if self.rotulo:
                dibujo.texto(self.rotulo, cx, cy - r * 0.38, max(sp(10), r * 0.2), tema.TINTA_SUAVE)


class GraficoSesiones(_Dibujo):
    """Precisión de las últimas sesiones (curva/barras con relleno suave aqua-esmeralda y
    animación de entrada en `0.55 s` `out_cubic`) sobre escala fija de 0 a 100 %."""
    valores = ListProperty([])
    progreso_anim = NumericProperty(1.0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(valores=self._redibujar, progreso_anim=self._redibujar)

    def animar_desde_cero(self):
        Animation.cancel_all(self, "progreso_anim")
        self.progreso_anim = 0.0
        Animation(progreso_anim=1.0, d=tema.DURACION_PROGRESO, t="out_cubic").start(self)

    def redibujar(self, *args):
        self.canvas.clear()
        if self.width < dp(80) or self.height < dp(60):
            return
        izq, der = self.x + dp(40), self.right - dp(10)
        abajo, arriba = self.y + dp(12), self.top - dp(14)
        alto = arriba - abajo
        escala_anim = max(0.0, min(1.0, float(self.progreso_anim)))
        with self.canvas:
            for pct in (0, 50, 100):
                y = abajo + alto * pct / 100
                Color(*(tema.BORDE if pct else tema.BORDE_CONTROL))
                Line(points=[izq, y, der, y], width=dp(0.7))
                dibujo.texto(f"{pct} %", self.x + dp(34), y, sp(10), tema.TINTA_TENUE, ancla="derecha")
            n = len(self.valores)
            if not n:
                dibujo.texto("Sin sesiones todavía", (izq + der) / 2, abajo + alto / 2, sp(12), tema.TINTA_SUAVE)
                return

            vals = [max(0.0, min(1.0, float(v))) * escala_anim for v in self.valores]
            tex_area = textura_degradado(
                tema.con_alfa(tema.PRIMARIO_AQUA, 0.28),
                tema.con_alfa(tema.ESMERALDA, 0.03),
                "vertical",
            )
            if n == 1:
                cx = (izq + der) / 2
                h = max(dp(4), alto * vals[0])
                ancho_b = min(dp(34), (der - izq) * 0.25)
                tex_bar = textura_degradado(tema.PRIMARIO_AQUA, tema.ESMERALDA, "vertical")
                if tex_bar is not None:
                    Color(1.0, 1.0, 1.0, 1.0)
                    RoundedRectangle(
                        pos=(cx - ancho_b / 2, abajo),
                        size=(ancho_b, h),
                        radius=[dp(6), dp(6), 0, 0],
                        texture=tex_bar,
                    )
                else:
                    Color(*tema.PRIMARIO_AQUA)
                    RoundedRectangle(
                        pos=(cx - ancho_b / 2, abajo),
                        size=(ancho_b, h),
                        radius=[dp(6), dp(6), 0, 0],
                    )
                ultimo = max(0.0, min(1.0, float(self.valores[-1])))
                dibujo.texto(f"{round(100 * ultimo)} %", cx, min(arriba + dp(2), abajo + h + dp(10)),
                             sp(10.5), tema.PRIMARIO, negrita=True)
                return

            paso = (der - izq) / (n - 1)
            puntos = []
            xs = [izq + i * paso for i in range(n)]
            ys = [abajo + alto * v for v in vals]

            # Relleno vertical suave por franjas bajo la curva
            for i in range(n - 1):
                sub = 6
                for s in range(sub):
                    t0 = s / sub
                    t1 = (s + 1) / sub
                    x0 = xs[i] + (xs[i + 1] - xs[i]) * t0
                    x1 = xs[i] + (xs[i + 1] - xs[i]) * t1
                    ym = ys[i] + (ys[i + 1] - ys[i]) * ((t0 + t1) * 0.5)
                    h_franja = max(dp(1), ym - abajo)
                    if tex_area is not None:
                        Color(1.0, 1.0, 1.0, 1.0)
                        Rectangle(pos=(x0, abajo), size=(x1 - x0 + 0.6, h_franja), texture=tex_area)
                    else:
                        Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.14))
                        Rectangle(pos=(x0, abajo), size=(x1 - x0 + 0.6, h_franja))

            for x, y in zip(xs, ys):
                puntos.extend((x, y))

            # Halo y línea principal aqua-esmeralda
            Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.22))
            Line(points=puntos, width=dp(4.2), cap="round", joint="round")
            Color(*tema.PRIMARIO_AQUA)
            Line(points=puntos, width=dp(2.0), cap="round", joint="round")

            # Nodos cristalinos
            for i, (x, y) in enumerate(zip(xs, ys)):
                es_ultimo = i == n - 1
                r_nodo = dp(4.8) if es_ultimo else dp(3.6)
                Color(*tema.con_alfa(tema.ESMERALDA if es_ultimo else tema.PRIMARIO_AQUA, 0.28))
                Ellipse(pos=(x - r_nodo * 1.6, y - r_nodo * 1.6), size=(r_nodo * 3.2, r_nodo * 3.2))
                Color(*tema.SOBRE_PRIMARIO)
                Ellipse(pos=(x - r_nodo, y - r_nodo), size=(r_nodo * 2, r_nodo * 2))
                Color(*(tema.ESMERALDA if es_ultimo else tema.PRIMARIO_AQUA))
                Line(circle=(x, y, r_nodo), width=dp(1.5))

            ultimo = max(0.0, min(1.0, float(self.valores[-1])))
            dibujo.texto(
                f"{round(100 * ultimo)} %",
                xs[-1] - dp(6),
                min(arriba + dp(2), ys[-1] + dp(12)),
                sp(10.5),
                tema.PRIMARIO,
                negrita=True,
                ancla="derecha",
            )


# ------------------------------------------------------------------------------ práctica
class DisposicionPractica(Layout):
    """Coloca los cuatro bloques de la práctica (`foco`, `partitura`, `guia`, `pie`) según el
    tamaño disponible. Modos:

    - «vertical» (teléfono, ventana estrecha): foco, partitura, guía y pie apilados.
    - «amplia» (≥ 480 dp de alto y ≥ 900 dp de ancho, o ≥ 720 dp y claramente más ancha que
      alta): partitura arriba a todo el ancho; abajo,
      foco y pie a la izquierda y guía a la derecha.
    - «apaisada» (< 480 dp de alto y más ancha que alta): foco y partitura a la izquierda; guía
      y pie a la derecha.

    Cada bloque tiene una altura mínima; si la ventana no la alcanza, la disposición crece por
    encima del alto visible (`alto_minimo`) y el ScrollView que la contiene se desplaza.
    `pie` y `foco` aportan su altura natural (`height`)."""
    foco = ObjectProperty(None, allownone=True)
    partitura = ObjectProperty(None, allownone=True)
    guia = ObjectProperty(None, allownone=True)
    pie = ObjectProperty(None, allownone=True)
    guia_piano = BooleanProperty(False)
    modo = StringProperty("vertical")
    alto_visible = NumericProperty(0)
    alto_minimo = NumericProperty(0)
    hueco = NumericProperty(dp(10))
    margen = NumericProperty(dp(12))

    MIN_PARTITURA = dp(140)
    MIN_GUIA = dp(120)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._trigger_layout, size=self._trigger_layout,
                  alto_visible=self._trigger_layout, guia_piano=self._trigger_layout)

    def on_pie(self, *args):
        if self.pie is not None:
            self.pie.bind(height=self._trigger_layout)

    def on_foco(self, *args):
        if self.foco is not None:
            self.foco.bind(height=self._trigger_layout)

    def _modo(self, ancho, alto):
        return tema.modo_practica(ancho / dp(1), alto / dp(1))

    def do_layout(self, *args):
        if None in (self.foco, self.partitura, self.guia, self.pie):
            return
        m, g = self.margen, self.hueco
        ancho = self.width - 2 * m
        visible = max(self.alto_visible, dp(100))
        modo = self._modo(self.width, visible)
        self.modo = modo
        h_foco, h_pie = self.foco.height, self.pie.height
        if modo == "vertical":
            necesario = h_foco + h_pie + self.MIN_PARTITURA + self.MIN_GUIA + 3 * g + 2 * m
        elif modo == "amplia":
            necesario = max(self.MIN_PARTITURA + g + max(h_foco + g + h_pie, self.MIN_GUIA), 0) + 2 * m
        else:
            necesario = max(h_foco + g + self.MIN_PARTITURA, self.MIN_GUIA + g + h_pie) + 2 * m
        self.alto_minimo = necesario
        alto_total = max(visible, necesario)
        if abs(self.height - alto_total) > 0.5:
            self.height = alto_total        # vuelve a llamar a do_layout
            return
        x0, y_top = self.x + m, self.top - m
        alto = alto_total - 2 * m
        if modo == "vertical":
            resto = alto - h_foco - h_pie - 3 * g
            h_part = max(self.MIN_PARTITURA, resto * 0.52)
            h_guia = max(self.MIN_GUIA, resto - h_part)
            y = y_top - h_foco
            self._poner(self.foco, x0, y, ancho, h_foco)
            y -= g + h_part
            self._poner(self.partitura, x0, y, ancho, h_part)
            y -= g + h_guia
            self._poner(self.guia, x0, y, ancho, h_guia)
            self._poner(self.pie, x0, self.y + m, ancho, h_pie)
        elif modo == "amplia":
            h_part = max(self.MIN_PARTITURA, min(alto * 0.5, dp(320)))
            if self.guia_piano:
                # Reserva las alturas naturales de la evaluación y el pie antes
                # de repartir el resto entre pentagrama y piano.
                abajo_minimo = max(h_foco + g + h_pie, self.MIN_GUIA)
                h_part = max(self.MIN_PARTITURA, min(h_part, alto - g - abajo_minimo))
            self._poner(self.partitura, x0, y_top - h_part, ancho, h_part)
            abajo = alto - h_part - g
            ancho_izq = max(dp(320), min(ancho * 0.42, dp(480)))
            self._poner(self.foco, x0, y_top - h_part - g - h_foco, ancho_izq, h_foco)
            self._poner(self.pie, x0, self.y + m, ancho_izq, h_pie)
            self._poner(self.guia, x0 + ancho_izq + g, self.y + m, ancho - ancho_izq - g, abajo)
        else:
            ancho_izq = ancho * 0.55
            ancho_der = ancho - ancho_izq - g
            self._poner(self.foco, x0, y_top - h_foco, ancho_izq, h_foco)
            self._poner(self.partitura, x0, self.y + m, ancho_izq, alto - h_foco - g)
            self._poner(self.pie, x0 + ancho_izq + g, self.y + m, ancho_der, h_pie)
            self._poner(self.guia, x0 + ancho_izq + g, self.y + m + h_pie + g, ancho_der, alto - h_pie - g)

    @staticmethod
    def _poner(widget, x, y, ancho, alto):
        widget.size_hint = (None, None)
        widget.pos = (x, y)
        widget.size = (max(0, ancho), max(0, alto))
