"""
Guía visual de cómo tocar la nota (o el acorde) esperada: diapasón de guitarra o teclado de
piano. El widget solo dibuja; las posiciones salen de `nucleo.digitacion` (calculadas por la
aplicación a partir de la altura sonora y de la afinación configurada).

`modelo` (dict):
- {"tipo": "guitarra", "afinacion": (E4 … E2), "posicion": (cuerda, traste, dedo|None) | None,
   "alternativas": [(cuerda, traste), …]}
- {"tipo": "guitarra_acorde", "afinacion": …, "trastes": (6.ª … 1.ª), "dedos": (…)|None,
   "validado": bool, "cejillas": [(traste, cuerda_desde, cuerda_hasta, dedo), …]}
  Con digitación verificada se dibujan los dedos y la cejilla como una barra sobre las cuerdas
  que cubre. Sin ella (`validado` falso) solo se marcan las posiciones, en gris y huecas: no se
  afirma ningún dedo.
- {"tipo": "piano", "rango": (midi_inicial, midi_final), "teclas": [midi…],
   "dedos": {midi: dedo}, "detectada": midi|None, "acierto": bool|None}
- {"tipo": "vacio", "mensaje": "…"}
"""

import math

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import (
    Color,
    Ellipse,
    Line,
    RoundedRectangle,
)
from kivy.metrics import dp
from kivy.properties import BooleanProperty, DictProperty, NumericProperty, ObjectProperty, StringProperty
from kivy.uix.widget import Widget

from nucleo.musica import Altura

from .. import tema
from ..componentes import textura_degradado
from ..piano import GeometriaPiano, VENTANA_S
from . import dibujo
from .piano_roll import LienzoPiano

INCRUSTACIONES = {3, 5, 7, 9, 15, 17, 19, 21}

# Tonos de madera cálida y metales del diapasón (estilo practica_movil.jpg)
MADERA_OSCURA = (0.235, 0.137, 0.094, 1.0)
MADERA_CLARA = (0.376, 0.224, 0.145, 1.0)
MADERA_VETA = (0.165, 0.090, 0.058, 0.34)
CEJUELA = (0.955, 0.929, 0.855, 1.0)
CEJUELA_BORDE = (0.760, 0.710, 0.610, 1.0)
TRASTE_METAL = (0.780, 0.810, 0.840, 0.95)
TRASTE_BRILLO = (1.000, 1.000, 1.000, 0.52)
NACAR = (0.930, 0.955, 0.965, 0.88)
CUERDA_BRONCE = (0.780, 0.625, 0.435, 0.95)
CUERDA_ACERO = (0.880, 0.915, 0.945, 0.95)


def _nombre(midi: int, solfeo: bool, octava: bool = True) -> str:
    altura = Altura.desde_midi(int(midi))
    nombre = altura.nombre_solfeo if solfeo else altura.nombre
    if not octava:
        nombre = nombre.rstrip("0123456789")
    return nombre


class GuiaInstrumentoWidget(Widget):
    modelo = DictProperty({"tipo": "vacio", "mensaje": ""})
    solfeo = BooleanProperty(False)
    energia_cuerda = NumericProperty(0.0)
    destello_acierto = NumericProperty(0.0)
    tiempo_visual = NumericProperty(0.0)
    activa = BooleanProperty(False)
    estado_practica = StringProperty("lista")
    reloj_piano = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        self._evento_cascada = None
        self._pista_anterior = None
        self._modo_espera = None
        self._lienzo_piano = None
        self._clave_geometria = None
        self._repintar_piano = Clock.create_trigger(self._pintar_piano, -1)
        super().__init__(**kwargs)
        self.bind(
            pos=self.redibujar,
            size=self.redibujar,
            modelo=self._al_cambiar_modelo,
            solfeo=self.redibujar,
            energia_cuerda=self.redibujar,
            destello_acierto=self.redibujar,
            tiempo_visual=self.redibujar,
            parent=self._al_cambiar_visibilidad,
            activa=self._al_cambiar_visibilidad,
            estado_practica=self._al_cambiar_estado,
        )

    def _al_cambiar_modelo(self, *args):
        modelo = self.modelo or {}
        if modelo.get("tipo") == "piano":
            modo = bool(modelo.get("modo_espera"))
            pista = modelo.get("pista")
            if pista is not self._pista_anterior or modo != self._modo_espera:
                self._pista_anterior = pista
                self._modo_espera = modo
                self.tiempo_visual = self._objetivo_espera() if modo else 0.0
                self._leer_reloj_piano()
            elif modo and self.estado_practica == "lista":
                self.tiempo_visual = self._objetivo_espera()
            self._gestionar_cascada()
        else:
            self._pista_anterior = None
            self._modo_espera = None
            self._detener_cascada()
            self._soltar_lienzo()
        self.redibujar()

    def _objetivo_espera(self):
        return float(self.modelo.get("tiempo_objetivo_s", 0.0))

    def _leer_reloj_piano(self):
        if not self._modo_espera and self.reloj_piano is not None:
            tiempo = self.reloj_piano()
            if tiempo is not None:
                self.tiempo_visual = tiempo

    def _al_cambiar_estado(self, *args):
        if self.modelo.get("tipo") != "piano":
            return
        if self.estado_practica in ("lista", "calibrando"):
            self.tiempo_visual = self._objetivo_espera() if self._modo_espera else 0.0
        elif self.estado_practica in ("escuchando", "pausada", "terminada"):
            self._leer_reloj_piano()
            if self._modo_espera and self.estado_practica == "terminada":
                self.tiempo_visual = self._objetivo_espera()
        self._gestionar_cascada()

    def _al_cambiar_visibilidad(self, *args):
        if self.modelo.get("tipo") != "piano":
            return
        if not self.activa or self.parent is None:
            self._detener_cascada()
            self._soltar_lienzo()
            Animation.cancel_all(self, "energia_cuerda", "destello_acierto")
            self.energia_cuerda = self.destello_acierto = 0.0
        else:
            self._al_cambiar_estado()
            self.redibujar()

    def _gestionar_cascada(self):
        necesita_tick = (self.activa and self.parent is not None
                         and self.estado_practica == "escuchando"
                         and (not self._modo_espera
                              or self.tiempo_visual != self._objetivo_espera()))
        if necesita_tick:
            if self._evento_cascada is None:
                self._evento_cascada = Clock.schedule_interval(self._tick_cascada, 0)
        else:
            self._detener_cascada()

    def _detener_cascada(self):
        if self._evento_cascada is not None:
            self._evento_cascada.cancel()
            self._evento_cascada = None

    def _tick_cascada(self, dt):
        if not self._modo_espera:
            self._leer_reloj_piano()
            return True
        objetivo = self._objetivo_espera()
        diferencia = objetivo - self.tiempo_visual
        if abs(diferencia) <= 0.004 or abs(diferencia) > 2 * VENTANA_S:
            self.tiempo_visual = objetivo
            self._detener_cascada()
            return False
        self.tiempo_visual += diferencia * (1 - math.exp(-14 * dt))
        return True

    def _soltar_lienzo(self):
        self._repintar_piano.cancel()
        if self._lienzo_piano is not None:
            self.canvas.remove(self._lienzo_piano.canvas)
            self._lienzo_piano = None
            self._clave_geometria = None

    def _pintar_piano(self, _dt):
        if self.width < dp(60) or self.height < dp(40):
            self._soltar_lienzo()
            return
        rango = tuple(self.modelo.get("rango", (48, 71)))
        clave = self.width, self.height, rango, self.solfeo
        if clave != self._clave_geometria:
            self.canvas.clear()
            geometria = GeometriaPiano(self.width, self.height, rango, dp(1))
            self._lienzo_piano = LienzoPiano(geometria, self.width, self.height, self.solfeo)
            self.canvas.add(self._lienzo_piano.canvas)
            self._clave_geometria = clave
        self._lienzo_piano.posicion.x, self._lienzo_piano.posicion.y = self.pos
        self._lienzo_piano.actualizar(self.modelo, self.tiempo_visual, self.energia_cuerda,
                                      self.destello_acierto > 0.2)

    def pulsar_cuerda(self, es_acierto: bool = False):
        """Dispara vibración/destello en la cuerda activa o impacto luminoso en el teclado."""
        if self.modelo.get("tipo") == "piano" and not self.activa:
            return
        Animation.cancel_all(self, "energia_cuerda", "destello_acierto")
        self.energia_cuerda = 1.0
        Animation(energia_cuerda=0.0, d=0.38, t="out_cubic").start(self)
        if es_acierto:
            self.destello_acierto = 1.0
            Animation(destello_acierto=0.0, d=0.42, t="out_cubic").start(self)

    @staticmethod
    def _dibujar_orbe_turquesa(x: float, y: float, radio: float, energia: float = 0.0, acierto: float = 0.0):
        """Orbe turquesa brillante con aura luminosa y reflejo especular superior."""
        c_aura = tema.ESMERALDA if acierto > 0.2 else tema.PRIMARIO_TURQUESA
        c_nucleo = tema.ESMERALDA if acierto > 0.35 else tema.PRIMARIO_AQUA
        escala = 1.0 + 0.16 * energia
        r_ext = radio * 1.95 * escala
        Color(*tema.con_alfa(c_aura, 0.16 + 0.14 * energia))
        Ellipse(pos=(x - r_ext, y - r_ext), size=(2 * r_ext, 2 * r_ext))
        r_mid = radio * 1.42 * escala
        Color(*tema.con_alfa(c_aura, 0.34 + 0.18 * energia))
        Ellipse(pos=(x - r_mid, y - r_mid), size=(2 * r_mid, 2 * r_mid))
        # Esfera turquesa vibrante
        Color(*c_nucleo)
        Ellipse(pos=(x - radio, y - radio), size=(2 * radio, 2 * radio))
        # Núcleo interior más luminoso
        Color(*tema.con_alfa(tema.PRIMARIO_TURQUESA, 0.72))
        Ellipse(pos=(x - radio * 0.76, y - radio * 0.76), size=(1.52 * radio, 1.52 * radio))
        # Reflejo especular curvo superior izquierdo
        Color(1.0, 1.0, 1.0, 0.85)
        Ellipse(
            pos=(x - radio * 0.56, y + radio * 0.16),
            size=(radio * 0.92, radio * 0.52),
        )
        # Borde cristalino luminoso
        Color(1.0, 1.0, 1.0, 0.82)
        Line(circle=(x, y, radio), width=dp(1.2))

    @staticmethod
    def _dibujar_halo_punto(x: float, y: float, radio: float):
        """Resplandor cian (`HALO_ACTUAL`) en la posición activa del instrumento."""
        r_ext = radio * 1.62
        Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.14))
        Ellipse(pos=(x - r_ext, y - r_ext), size=(2 * r_ext, 2 * r_ext))
        Color(*tema.HALO_ACTUAL)
        Ellipse(pos=(x - radio * 1.28, y - radio * 1.28), size=(2.56 * radio, 2.56 * radio))
        Color(*tema.con_alfa(tema.PRIMARIO_AQUA, 0.55))
        Line(circle=(x, y, radio * 1.38), width=dp(1.0))

    def redibujar(self, *args):
        tipo = self.modelo.get("tipo", "vacio")
        if tipo == "piano":
            if self.activa and self.parent is not None:
                self._repintar_piano()
            return
        self.canvas.clear()
        if self.width < dp(60) or self.height < dp(40):
            return
        with self.canvas:
            # Contenedor «Aero Limpio»: fondo 0.96 sin brillos sobre la guía.
            Color(*tema.SUPERFICIE_LIMPIA)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            if tipo == "guitarra":
                self._diapason(self.modelo)
            elif tipo == "guitarra_acorde":
                self._acorde(self.modelo)
            else:
                dibujo.texto(self.modelo.get("mensaje", ""), self.center_x, self.center_y,
                             max(dp(11), min(dp(15), self.height * 0.1)), dibujo.TINTA_SUAVE)

    # ------------------------------------------------------------------------------------
    #  Guitarra (diapasón madera cálida + cejuela + trastes metálicos + haz luminoso)
    # ------------------------------------------------------------------------------------
    def _rejilla(self, primer_traste: int, n_trastes: int, afinacion, marcas_izquierda=None,
                 cuerda_resaltada: int | None = None):
        """Dibuja el diapasón de madera cálida, cejuela, trastes metálicos y cuerdas diferenciadas;
        devuelve (funcion_posicion, separacion, tam_fuente)."""
        separacion = min((self.height - dp(38)) / 5.0, dp(29))
        alto = 5 * separacion
        abajo = self.center_y - alto / 2 + dp(6)
        arriba = abajo + alto
        ancho_util = min(self.width - dp(44), dp(122) * n_trastes)
        izquierda = self.center_x - ancho_util / 2 + dp(18)
        derecha = izquierda + ancho_util - dp(16)
        ancho_traste = (derecha - izquierda) / n_trastes
        tam = max(dp(10), min(dp(14), separacion * 0.8))
        pad_y = max(dp(6), separacion * 0.36)
        y_madera = abajo - pad_y
        h_madera = alto + 2 * pad_y

        def y_cuerda(cuerda):
            return arriba - (cuerda - 1) * separacion

        # 1. Sombra suave bajo el mástil
        Color(0.06, 0.12, 0.14, 0.18)
        RoundedRectangle(
            pos=(izquierda - dp(4), y_madera - dp(2.5)),
            size=(derecha - izquierda + dp(8), h_madera),
            radius=[dp(7)],
        )

        # 2. Diapasón de madera cálida con degradado vertical y veta sutil
        tex_madera = textura_degradado(MADERA_CLARA, MADERA_OSCURA, "vertical")
        if tex_madera is not None:
            Color(1.0, 1.0, 1.0, 1.0)
            RoundedRectangle(
                pos=(izquierda - dp(2), y_madera),
                size=(derecha - izquierda + dp(4), h_madera),
                radius=[dp(6)],
                texture=tex_madera,
            )
        else:
            Color(*MADERA_CLARA)
            RoundedRectangle(
                pos=(izquierda - dp(2), y_madera),
                size=(derecha - izquierda + dp(4), h_madera),
                radius=[dp(6)],
            )
        # Vetas horizontales sutiles de la madera
        Color(*MADERA_VETA)
        for v in range(7):
            yv = y_madera + h_madera * (0.12 + 0.13 * v)
            Line(points=[izquierda, yv, derecha, yv], width=dp(0.9))
        # Ribete claro superior/inferior del mástil (binding)
        Color(0.92, 0.86, 0.78, 0.55)
        Line(points=[izquierda, y_madera + h_madera - dp(0.8), derecha, y_madera + h_madera - dp(0.8)], width=dp(1.1))
        Line(points=[izquierda, y_madera + dp(0.8), derecha, y_madera + dp(0.8)], width=dp(1.1))

        # 3. Incrustaciones de nácar y números de traste
        for indice in range(n_trastes):
            traste = primer_traste + indice
            x = izquierda + (indice + 0.5) * ancho_traste
            if traste in INCRUSTACIONES:
                Color(*NACAR)
                Ellipse(pos=(x - dp(3.8), abajo + alto / 2 - dp(3.8)), size=(dp(7.6), dp(7.6)))
                Color(1.0, 1.0, 1.0, 0.7)
                Ellipse(pos=(x - dp(2.0), abajo + alto / 2 - dp(0.5)), size=(dp(2.4), dp(2.0)))
            elif traste == 12:
                for frac in (0.30, 0.70):
                    Color(*NACAR)
                    Ellipse(pos=(x - dp(3.5), abajo + alto * frac - dp(3.5)), size=(dp(7.0), dp(7.0)))
            dibujo.texto(str(traste), x, y_madera - dp(10), tam * 0.84, dibujo.TINTA_SUAVE)

        # 4. Trastes metálicos y cejuela clara (traste 0)
        for indice in range(n_trastes + 1):
            x = izquierda + indice * ancho_traste
            if indice == 0 and primer_traste == 1:
                # Cejuela de hueso/marfil clara
                Color(*CEJUELA)
                RoundedRectangle(pos=(x - dp(3.2), y_madera + dp(0.5)), size=(dp(6.4), h_madera - dp(1.0)), radius=[dp(2)])
                Color(*CEJUELA_BORDE)
                Line(rounded_rectangle=(x - dp(3.2), y_madera + dp(0.5), dp(6.4), h_madera - dp(1.0), dp(2)), width=dp(0.8))
            else:
                # Traste metálico con brillo especular
                Color(0.10, 0.06, 0.04, 0.45)
                Line(points=[x + dp(1.1), y_madera + dp(1), x + dp(1.1), y_madera + h_madera - dp(1)], width=dp(1.4))
                Color(*TRASTE_METAL)
                Line(points=[x, y_madera + dp(1), x, y_madera + h_madera - dp(1)], width=dp(1.5))
                Color(*TRASTE_BRILLO)
                Line(points=[x - dp(0.5), y_madera + dp(2), x - dp(0.5), y_madera + h_madera - dp(2)], width=dp(0.7))

        # 5. Cuerdas diferenciadas + haz luminoso reactivo en la cuerda activa
        energia = max(0.0, min(1.0, float(self.energia_cuerda)))
        acierto = max(0.0, min(1.0, float(self.destello_acierto)))
        for cuerda in range(1, 7):
            y = y_cuerda(cuerda)
            grosor = dp(0.65 + 0.22 * cuerda)
            es_activa = cuerda_resaltada == cuerda
            # Sombra sutil bajo cada cuerda
            Color(0.08, 0.04, 0.02, 0.42)
            Line(points=[izquierda - dp(2), y - dp(1.0), derecha, y - dp(1.0)], width=grosor)
            if es_activa:
                c_haz = tema.ESMERALDA if acierto > 0.25 else tema.PRIMARIO_TURQUESA
                # Haz luminoso difuso a lo largo de toda la cuerda activa
                Color(*tema.con_alfa(c_haz, 0.24 + 0.24 * energia))
                Line(points=[izquierda - dp(2), y, derecha, y], width=dp(7.0 + 4.0 * energia))
                Color(*tema.con_alfa(c_haz, 0.52 + 0.30 * energia))
                Line(points=[izquierda - dp(2), y, derecha, y], width=dp(3.2 + 1.8 * energia))
                # Vibración luminosa cuando suena la nota
                if energia > 0.02:
                    pts = []
                    pasos = 18
                    amp_vib = dp(2.8) * energia
                    for idx_p in range(pasos + 1):
                        u = idx_p / pasos
                        px = izquierda + (derecha - izquierda) * u
                        py = y + math.sin(u * math.pi * 3.0 + energia * 14.0) * amp_vib * math.sin(u * math.pi)
                        pts.extend((px, py))
                    Color(1.0, 1.0, 1.0, 0.90)
                    Line(points=pts, width=max(dp(1.2), grosor))
                else:
                    Color(0.86, 0.99, 1.0, 0.96)
                    Line(points=[izquierda - dp(2), y, derecha, y], width=max(dp(1.2), grosor))
            else:
                color_cuerda = CUERDA_BRONCE if cuerda >= 4 else CUERDA_ACERO
                Color(*color_cuerda)
                Line(points=[izquierda - dp(2), y, derecha, y], width=grosor)

            nombre = _nombre(afinacion[cuerda - 1], self.solfeo, octava=False)
            color_txt = tema.PRIMARIO_AQUA if es_activa else dibujo.TINTA_SUAVE
            dibujo.texto(nombre, izquierda - dp(22), y, tam * 0.85, color_txt, negrita=es_activa)

        def posicion(cuerda, traste):
            if traste == 0:
                return izquierda, y_cuerda(cuerda)
            return izquierda + (traste - primer_traste + 0.5) * ancho_traste, y_cuerda(cuerda)

        return posicion, separacion, tam

    @staticmethod
    def _ventana(trastes):
        pisados = [t for t in trastes if t]
        if not pisados or max(pisados) <= 4:
            return 1, 5
        inicio = max(1, min(pisados) - 1)
        return inicio, max(5, max(pisados) - inicio + 2)

    def _diapason(self, modelo):
        afinacion = modelo.get("afinacion") or (64, 59, 55, 50, 45, 40)
        posicion = modelo.get("posicion")
        if not posicion:
            dibujo.texto(modelo.get("mensaje") or "Esta nota no está en la guitarra",
                         self.center_x, self.center_y, max(10, self.height * 0.12),
                         dibujo.INCORRECTO)
            return
        cuerda, traste, dedo = posicion
        alternativas = [tuple(a) for a in modelo.get("alternativas", [])]
        primer, n = self._ventana([traste])
        punto, separacion, tam = self._rejilla(primer, n, afinacion, cuerda_resaltada=cuerda)
        radio = max(dp(6.5), separacion * 0.44)
        for c, t in alternativas:
            if t == 0 or primer <= t < primer + n:
                x, y = punto(c, t)
                Color(1.0, 1.0, 1.0, 0.45)
                Line(circle=(x, y, radio * 0.72), width=dp(1.1))
        x, y = punto(cuerda, traste)
        energia = max(0.0, min(1.0, float(self.energia_cuerda)))
        acierto = max(0.0, min(1.0, float(self.destello_acierto)))
        self._dibujar_orbe_turquesa(x, y, radio, energia=energia, acierto=acierto)
        if traste > 0 and dedo:
            dibujo.texto(str(dedo), x, y, tam * 0.92, tema.SOBRE_PRIMARIO, negrita=True)

    def _acorde(self, modelo):
        afinacion = modelo.get("afinacion") or (64, 59, 55, 50, 45, 40)
        trastes = list(modelo.get("trastes") or [])  # 6.ª … 1.ª
        dedos = modelo.get("dedos")
        validado = bool(modelo.get("validado"))
        cejillas = [tuple(c) for c in (modelo.get("cejillas") or [])] if validado else []
        primer, n = self._ventana([t for t in trastes if t is not None])
        punto, separacion, tam = self._rejilla(primer, n, afinacion)
        radio = max(dp(6), separacion * 0.42)
        color = tema.PRIMARIO_AQUA if validado else dibujo.TINTA_SUAVE
        for traste_c, desde, hasta, dedo_c in cejillas:
            if not primer <= traste_c < primer + n:
                continue
            x, y_grave = punto(desde, traste_c)
            _, y_aguda = punto(hasta, traste_c)
            Color(*tema.HALO_ACTUAL)
            RoundedRectangle(
                pos=(x - radio * 1.1, y_grave - radio * 1.15),
                size=(2.2 * radio, y_aguda - y_grave + 2.3 * radio),
                radius=[radio * 1.1],
            )
            Color(*color)
            RoundedRectangle(pos=(x - radio * 0.8, y_grave - radio * 0.9), size=(1.6 * radio, y_aguda - y_grave + 1.8 * radio),
                             radius=[radio * 0.8])
            dibujo.texto(str(dedo_c), x, (y_grave + y_aguda) / 2, tam, tema.SOBRE_PRIMARIO, negrita=True)
        for i, traste in enumerate(trastes):
            cuerda = 6 - i
            if traste is None:
                x, y = punto(cuerda, 0)
                dibujo.texto("×", x, y, tam * 1.1, dibujo.TINTA_SUAVE)
                continue
            x, y = punto(cuerda, traste)
            if validado:
                self._dibujar_halo_punto(x, y, radio * 0.92)
            Color(*color)
            if traste == 0:
                Line(circle=(x, y, radio * 0.75), width=dp(1.6))
            elif any(c[0] == traste and c[2] <= cuerda <= c[1] for c in cejillas):
                continue  # la cubre la barra de la cejilla
            elif not validado:
                Line(circle=(x, y, radio * 0.85), width=dp(1.4))   # posición sin digitación verificada
            else:
                Ellipse(pos=(x - radio, y - radio), size=(2 * radio, 2 * radio))
                if dedos and dedos[i]:
                    dibujo.texto(str(dedos[i]), x, y, tam, tema.SOBRE_PRIMARIO, negrita=True)
