"""Geometría compartida y renderizado de la guía de piano."""

from kivy.graphics import (
    Canvas, Color, Ellipse, Line, PopMatrix, PushMatrix, Rectangle, RoundedRectangle,
    StencilPop, StencilPush, StencilUnUse, StencilUse, Translate,
)
from kivy.metrics import dp

from nucleo.musica import Altura

from .. import tema
from ..piano import VENTANA_S
from ..componentes import textura_degradado
from . import dibujo

def _nombre(midi, solfeo, octava):
    altura = Altura.desde_midi(midi)
    nombre = altura.nombre_solfeo if solfeo else altura.nombre
    return nombre if octava else nombre.rstrip("0123456789")


class _Barra:
    def __init__(self):
        self.canvas = Canvas()
        with self.canvas:
            PushMatrix()
            self.movimiento = Translate()
            self.color_halo = Color()
            self.halo = RoundedRectangle()
            self.color = Color()
            self.cuerpo = RoundedRectangle()
            Color(1, 1, 1, 0.34)
            self.brillo = RoundedRectangle()
            self.color_etiqueta = Color(*tema.SOBRE_PRIMARIO)
            self.etiqueta = Rectangle()
            PopMatrix()
        self.estilo = None

    def configurar(self, geometria, tecla, nota, textura):
        x, _, ancho, alto = geometria.caja_nota(tecla, nota, 0)
        radio = min(dp(8), ancho / 2, alto / 2)
        margen = min(dp(2), ancho * 0.25)
        self.halo.pos = x - margen, -margen
        self.halo.size = ancho + 2 * margen, alto + 2 * margen
        self.halo.radius = [radio + margen]
        self.cuerpo.pos = x, 0
        self.cuerpo.size = ancho, alto
        self.cuerpo.radius = [radio]
        self.brillo.pos = x + margen, min(alto, dp(2))
        self.brillo.size = ancho * 0.32, max(0, alto - dp(4))
        self.brillo.radius = [radio * 0.5]
        self.etiqueta.texture = textura
        self.etiqueta.size = textura.size if textura else (0, 0)
        self.x_etiqueta = tecla.centro - self.etiqueta.size[0] / 2
        self.alto = alto
        self.negra = tecla.negra
        self.estilo = None

    def mover(self, y, base, techo, actual, toca, energia, destello):
        self.movimiento.y = y
        if self.etiqueta.size[1]:
            mitad = self.etiqueta.size[1] / 2
            etiqueta_y = max(base, min(techo - 2 * mitad, y + self.alto / 2 - mitad))
            self.etiqueta.pos = self.x_etiqueta, etiqueta_y - y
            self.color_etiqueta.a = float(y + self.alto > base + 2 * mitad)
        estilo = (actual, toca, energia if actual or toca else 0, destello if actual else False)
        if estilo == self.estilo:
            return
        self.estilo = estilo
        if actual and destello:
            color = tema.ESMERALDA
        elif actual or toca:
            color = tema.PRIMARIO_AQUA if self.negra else tema.PRIMARIO_TURQUESA
        else:
            color = tema.con_alfa(tema.PRIMARIO if self.negra else tema.PRIMARIO_AQUA, 0.78)
        self.color.rgba = color
        self.color_halo.rgba = tema.con_alfa(color, 0.30 + 0.24 * energia if actual or toca else 0)


class LienzoPiano:
    def __init__(self, geometria, ancho, alto, solfeo):
        self.geometria = g = geometria
        self.solfeo = solfeo
        self.canvas = Canvas()
        self._barras = {}
        self._libres = []
        self._etiquetas_barras = {}
        self._estado_teclas = None
        self._teclas_blancas = Canvas()
        self._teclas_negras = Canvas()
        self._destacadas_blancas = Canvas()
        self._destacadas_negras = Canvas()
        self._notas = Canvas()
        self._impactos = Canvas()
        self._marcas = Canvas()
        with self.canvas:
            PushMatrix()
            self.posicion = Translate()
            Color(*tema.SUPERFICIE_LIMPIA)
            RoundedRectangle(size=(ancho, alto), radius=[dp(14)])
            if g.alto_cascada:
                caja = dict(pos=(g.x, g.base), size=(g.ancho, g.alto_cascada),
                            radius=[dp(10), dp(10), 0, 0])
                tex = textura_degradado((0.045, 0.220, 0.285, 0.16),
                                        (0.071, 0.710, 0.796, 0.05), "vertical")
                Color(*((1, 1, 1, 1) if tex else (0.05, 0.24, 0.30, 0.12)))
                RoundedRectangle(**caja, texture=tex)
                StencilPush()
                RoundedRectangle(**caja)
                StencilUse()
                Color(1, 1, 1, 0.34)
                for midi, tecla in g.teclas.items():
                    if midi % 12 == 0:
                        Line(points=(tecla.x, g.base, tecla.x, g.base + g.alto_cascada), width=dp(1))
                self.canvas.add(self._notas)
                StencilUnUse()
                RoundedRectangle(**caja)
                StencilPop()
                self.canvas.add(self._impactos)
            for capa in (self._teclas_blancas, self._destacadas_blancas,
                         self._teclas_negras, self._destacadas_negras, self._marcas):
                self.canvas.add(capa)
            PopMatrix()
        for midi, tecla in g.teclas.items():
            with self._teclas_negras if tecla.negra else self._teclas_blancas:
                self._dibujar_tecla(midi, tecla)

    def _dibujar_tecla(self, midi, tecla, activa=False, energia=0.0, destello=False):
        x, y, w, h = self.geometria.caja_tecla(tecla)
        margen = 0 if tecla.negra else min(dp(0.6), w * 0.12)
        radio = min(dp(5), w / 2, h / 2)
        c_obj = tema.ESMERALDA if destello else tema.PRIMARIO_TURQUESA
        if activa:
            Color(*tema.con_alfa(c_obj, (0.42 if tecla.negra else 0.36) + 0.26 * energia))
            halo = min(dp(2.5), w * 0.15)
            RoundedRectangle(pos=(x - halo, y - halo), size=(w + 2 * halo, h + 2 * halo),
                             radius=[0, 0, radio + halo, radio + halo])
            colores = (c_obj, tema.CORRECTO if destello else tema.PRIMARIO_AQUA)
        elif tecla.negra:
            colores = ((0.16, 0.24, 0.28, 1.0), (0.04, 0.09, 0.12, 1.0))
        else:
            colores = ((1, 1, 1, 1), (0.918, 0.960, 0.976, 1.0))
        tex = None if tecla.negra and activa else textura_degradado(*colores, "vertical")
        Color(*((1, 1, 1, 1) if tex else colores[0]))
        RoundedRectangle(pos=(x + margen, y), size=(w - 2 * margen, h),
                         radius=[0, 0, radio, radio], texture=tex)
        if activa or tecla.negra:
            Color(1, 1, 1, 0.36 if activa else 0.22)
            inset = min(dp(2), w * 0.16)
            RoundedRectangle(pos=(x + inset, y + h * 0.57), size=(w - 2 * inset, h * 0.34),
                             radius=[min(dp(3), radio)])
        else:
            Color(0.76, 0.86, 0.90, 0.55)
            RoundedRectangle(pos=(x + margen, y), size=(w - 2 * margen, min(dp(3.5), h)),
                             radius=[0, 0, radio, radio])
        if not tecla.negra:
            Color(*(tema.PRIMARIO if activa else tema.con_alfa(dibujo.TINTA, 0.34)))
            Line(rounded_rectangle=(x + margen, y, w - 2 * margen, h, radio),
                 width=dp(1.2 if activa else 0.75))
        if activa or (not tecla.negra and (w >= dp(17) or midi % 12 == 0)):
            nombre = _nombre(midi, self.solfeo, not tecla.negra and (activa or midi % 12 == 0))
            tam = max(dp(8), min(dp(12), w * 0.44)) * (1 if activa else 0.84)
            color = tema.SOBRE_PRIMARIO if activa else (tema.TINTA if midi % 12 == 0 else dibujo.TINTA_SUAVE)
            self._texto(nombre, tecla.centro, y + min(dp(12), h * 0.42), w, tam, color,
                        activa or midi % 12 == 0)

    @staticmethod
    def _texto(texto, x, y, ancho, tam, color, negrita=True):
        tex = dibujo.textura(texto, tam, negrita)
        if tex.width <= ancho - dp(2):
            Color(*color)
            Rectangle(texture=tex, pos=(x - tex.width / 2, y - tex.height / 2), size=tex.size)

    def actualizar(self, modelo, tiempo, energia, destello):
        g = self.geometria
        pista = modelo.get("pista")
        actuales = set(modelo.get("teclas", ()))
        if pista and g.alto_cascada:
            visibles = {}
            techo = g.base + g.alto_cascada
            for nota in pista.en_ventana(tiempo, tiempo + VENTANA_S):
                y = g.base + (nota.inicio - tiempo) * g.velocidad
                toca = nota.inicio <= tiempo < nota.inicio + nota.duracion
                actual = nota.indice == modelo.get("indice")
                for midi in nota.midis:
                    if midi in g.teclas:
                        visibles[nota.indice, midi] = (nota, y, actual, toca)
                        if toca:
                            actuales.add(midi)
            for clave in self._barras.keys() - visibles.keys():
                barra = self._barras.pop(clave)
                self._notas.remove(barra.canvas)
                self._libres.append(barra)
            for clave, (nota, y, actual, toca) in visibles.items():
                barra = self._barras.get(clave)
                if barra is None:
                    midi = clave[1]
                    tecla = g.teclas[midi]
                    barra = self._libres.pop() if self._libres else _Barra()
                    if midi not in self._etiquetas_barras:
                        ancho = g.caja_nota(tecla, nota, tiempo)[2]
                        tex = dibujo.textura(_nombre(midi, self.solfeo, False),
                                            max(dp(8), min(dp(11), ancho * 0.46)), True)
                        self._etiquetas_barras[midi] = tex if tex.width <= ancho - dp(2) else None
                    barra.configurar(g, tecla, nota, self._etiquetas_barras[midi])
                    self._notas.add(barra.canvas)
                    self._barras[clave] = barra
                barra.mover(y, g.base, techo, actual, toca, energia, destello)
        self._actualizar_teclas(modelo, actuales, energia, destello)

    def _actualizar_teclas(self, modelo, actuales, energia, destello):
        dedos = modelo.get("dedos") or {}
        detectada = modelo.get("detectada")
        acierto = modelo.get("acierto")
        estado = actuales, dedos, detectada, acierto, energia, destello
        if estado == self._estado_teclas:
            return
        self._estado_teclas = estado
        g = self.geometria
        for capa in (self._destacadas_blancas, self._destacadas_negras, self._impactos, self._marcas):
            capa.clear()
        if g.alto_cascada:
            with self._impactos:
                color = tema.ESMERALDA if destello else tema.PRIMARIO_TURQUESA
                Color(*tema.con_alfa(color, 0.28 + 0.35 * energia))
                Rectangle(pos=(g.x, g.base - dp(1.5)), size=(g.ancho, dp(4)))
                Color(*tema.con_alfa(color, 0.85))
                Line(points=(g.x, g.base, g.x + g.ancho, g.base), width=dp(1.5))
                for midi in sorted(actuales & g.teclas.keys()):
                    tecla = g.teclas[midi]
                    radio = min(tecla.centro - g.x, g.x + g.ancho - tecla.centro,
                                tecla.ancho * 0.72 * (1 + 0.22 * energia))
                    Color(*tema.con_alfa(color, 0.45 + 0.35 * energia))
                    Ellipse(pos=(tecla.centro - radio, g.base - dp(5)), size=(2 * radio, dp(11)))
                    Color(1, 1, 1, 0.75)
                    Ellipse(pos=(tecla.centro - radio * 0.45, g.base - dp(2.5)),
                            size=(radio * 0.9, dp(5.5)))
        for midi in sorted(actuales & g.teclas.keys()):
            tecla = g.teclas[midi]
            with self._destacadas_negras if tecla.negra else self._destacadas_blancas:
                self._dibujar_tecla(midi, tecla, True, energia, destello)
        with self._marcas:
            for midi, dedo in dedos.items():
                if (tecla := g.teclas.get(midi)) is not None:
                    _, y, w, h = g.caja_tecla(tecla)
                    self._texto(str(dedo), tecla.centro, y + min(dp(24), h * 0.69), w,
                                dp(11), tema.SOBRE_PRIMARIO)
            if (tecla := g.teclas.get(detectada)) is not None:
                x, y, w, h = g.caja_tecla(tecla)
                margen = min(dp(2), w / 4, h / 4)
                Color(*(dibujo.CORRECTO if acierto else dibujo.INCORRECTO))
                Line(rounded_rectangle=(x + margen, y + margen, w - 2 * margen,
                                        h - 2 * margen, min(dp(3), w / 4)), width=dp(2.2))
