"""
Widget de partitura simplificada para la práctica musical.

Muestra las notas musicales en una cinta o línea de tiempo interactiva centrada
en la nota actual, con retroalimentación visual inmediata por estado (correcta,
desafinada, equivocada, omitida) y avance continuo.
"""

import math

from kivy.graphics import (
    Color, Line, Rectangle, RoundedRectangle,
    StencilPop, StencilPush, StencilUnUse, StencilUse
)
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty
from kivy.uix.widget import Widget

from servicios import nombre_para_mostrar
from .. import tema
from . import dibujo


class PartituraSimpleWidget(Widget):
    """
    Widget de visualización simplificada de partitura.

    Presenta:
    - Cinta deslizante de notas musicales centrada en la nota actual a tocar.
    - Notación configurable (Do Re Mi Fa... o C D E F...).
    - Distinción visual con colores y símbolos estándar de Wynik para notas pasadas.
    - Vista anticipada de notas próximas.
    - Mini barra de progreso superior.
    """

    notas = ListProperty([])          # Lista de diccionarios de notas de la partitura
    estados = ListProperty([])        # Lista de estados de evaluación de cada nota
    indice = NumericProperty(0)       # Índice de la nota actual
    solfeo = BooleanProperty(False)   # Notación en solfeo (Do Re Mi) o cifrado (C D E)
    escala_fuente = NumericProperty(1.0) # Escala de tamaño de fuente

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Notas ordenadas de aguda (arriba) a grave (abajo), máximo 3 filas.
        self.bind(
            pos=self._redibujar,
            size=self._redibujar,
            notas=self._redibujar,
            estados=self._redibujar,
            indice=self._redibujar,
            solfeo=self._redibujar,
            escala_fuente=self._redibujar,
        )

    def _redibujar(self, *args):
        """Redibuja el widget con la cinta de notas y el progreso actual."""
        self.canvas.clear()
        if self.width < 40 or self.height < 40:
            return

        with self.canvas:
            # Fondo de tarjeta redondeada con borde suave
            Color(*tema.SUPERFICIE)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            Color(*tema.BORDE)
            Line(rounded_rectangle=[self.x, self.y, self.width, self.height, dp(14)], width=1.0)

            total = len(self.notas)
            if total == 0:
                dibujo.texto("Elige una partitura para practicar", self.center_x, self.center_y, dp(13), dibujo.TINTA_SUAVE)
                return

            actual = min(max(int(self.indice), 0), total - 1)

            # ------------------------------------------------------------------
            # Barra y datos de progreso superior
            # ------------------------------------------------------------------
            y_cabecera = self.top - dp(18)
            texto_avance = f"Nota {actual + 1} de {total}"
            dibujo.texto(texto_avance, self.x + dp(16), y_cabecera, dp(11), dibujo.TINTA_SUAVE, ancla="izquierda", negrita=True)

            porcentaje = int(round((actual / max(total - 1, 1)) * 100)) if total > 1 else 0
            dibujo.texto(f"{porcentaje} %", self.right - dp(16), y_cabecera, dp(11), dibujo.TINTA_SUAVE, ancla="derecha")

            x_barra = self.x + dp(16)
            w_barra = max(self.width - dp(32), 10)
            y_barra = self.top - dp(26)
            h_barra = dp(4)

            Color(*tema.SUPERFICIE_2)
            RoundedRectangle(pos=(x_barra, y_barra), size=(w_barra, h_barra), radius=[dp(2)])

            fraccion = min(actual / max(total - 1, 1), 1.0) if total > 1 else (1.0 if actual > 0 else 0.0)
            if fraccion > 0:
                Color(*tema.PRIMARIO)
                RoundedRectangle(pos=(x_barra, y_barra), size=(max(w_barra * fraccion, dp(4)), h_barra), radius=[dp(2)])

            # ------------------------------------------------------------------
            # Cinta deslizante de notas
            # ------------------------------------------------------------------
            StencilPush()
            Rectangle(pos=(self.x + dp(2), self.y + dp(2)), size=(self.width - dp(4), self.height - dp(4)))
            StencilUse()

            cx = self.center_x
            cy = self.y + (self.height - dp(30)) / 2
            factor = max(0.8, min(float(self.escala_fuente), 1.5))
            espacio = dp(66) * factor
            max_filas = min(
                3,
                max(
                    (
                        len(n.get("nombres") or ())
                        if isinstance(n, dict) and n.get("es_acorde")
                        else 1
                        for n in self.notas
                    ),
                    default=1,
                ),
            )
            ancho_act = dp(58) * factor
            ancho_nor = dp(48) * factor
            gap_y = dp(4) * factor
            disp_h = max(self.height - dp(54), dp(60))
            altos_carta_act = {
                1: min(dp(60) * factor, disp_h),
                2: min(dp(38) * factor, (disp_h - gap_y) / 2.0),
                3: min(dp(28) * factor, (disp_h - 2.0 * gap_y) / 3.0),
            }
            altos_carta_nor = {
                1: min(dp(50) * factor, disp_h),
                2: min(dp(34) * factor, (disp_h - gap_y) / 2.0),
                3: min(dp(25) * factor, (disp_h - 2.0 * gap_y) / 3.0),
            }

            # Guía horizontal central
            Color(*tema.BORDE)
            Line(points=[self.x + dp(6), cy, self.right - dp(6), cy], width=1.0)

            # Rango de notas visibles
            alcance = int(math.ceil((self.width / 2.0) / espacio)) + 1
            i_min = max(0, actual - alcance)
            i_max = min(total, actual + alcance + 1)

            def _notas_columna(info):
                if isinstance(info, dict) and info.get("es_acorde") and info.get("nombres"):
                    # Aguda arriba, grave abajo, hasta 3 filas máximo
                    crudos = list(reversed(info["nombres"]))[:3]
                    return [nombre_para_mostrar(n, self.solfeo) for n in crudos]
                crudo = info.get("nombre", "") if isinstance(info, dict) else str(info)
                return [nombre_para_mostrar(crudo, self.solfeo)]

            def _centros_filas(n_filas, y_centro, h_carta):
                paso = h_carta + gap_y
                y_ini = y_centro + ((n_filas - 1) / 2.0) * paso
                return [y_ini - idx_n * paso for idx_n in range(n_filas)]

            for i in range(i_min, i_max):
                pos_x = cx + (i - actual) * espacio
                nota_info = self.notas[i]
                nombres_col = _notas_columna(nota_info)
                n_col = len(nombres_col)
                estado = self.estados[i] if i < len(self.estados) else "pendiente"

                if i == actual:
                    h_carta = altos_carta_act[n_col]
                    y_centro_col = cy + (dp(4) * factor if n_col > 1 else 0.0)
                    centros = _centros_filas(n_col, y_centro_col, h_carta)
                    top_col = centros[0] + h_carta / 2
                    bot_col = centros[-1] - h_carta / 2
                    radio = dp(12) if n_col == 1 else dp(8)
                    tam_txt = (dp(19) if n_col == 1 else (dp(16) if n_col == 2 else dp(14))) * factor

                    for idx_n, txt in enumerate(nombres_col):
                        cy_c = centros[idx_n]
                        Color(*tema.PRIMARIO_SUAVE)
                        RoundedRectangle(
                            pos=(pos_x - ancho_act / 2, cy_c - h_carta / 2),
                            size=(ancho_act, h_carta),
                            radius=[radio],
                        )
                        Color(*tema.PRIMARIO)
                        Line(
                            rounded_rectangle=[pos_x - ancho_act / 2, cy_c - h_carta / 2, ancho_act, h_carta, radio],
                            width=1.8,
                        )
                        y_txt = cy_c + dp(5) * factor if n_col == 1 else cy_c
                        dibujo.texto(txt, pos_x, y_txt, tam_txt, dibujo.ACTUAL, ancla="centro", negrita=True)

                    # Flecha / indicador triangular sobre la tarjeta superior (con margen)
                    Color(*tema.PRIMARIO)
                    Line(
                        points=[
                            pos_x - dp(6) * factor, top_col + dp(12) * factor,
                            pos_x, top_col + dp(6) * factor,
                            pos_x + dp(6) * factor, top_col + dp(12) * factor
                        ],
                        width=1.8,
                    )
                    y_toca = (centros[0] - dp(16) * factor) if n_col == 1 else (bot_col - dp(9) * factor)
                    dibujo.texto("TOCA", pos_x, y_toca, dp(8) * factor, dibujo.ACTUAL, ancla="centro", negrita=True)

                elif i < actual:
                    color_estado, simbolo = dibujo.ESTILO_ESTADO.get(estado, (tema.NEUTRO, "–"))
                    if estado == "correcta":
                        bg_color = tema.CORRECTO_SUAVE
                    elif estado == "desafinada":
                        bg_color = tema.DESAFINADO_SUAVE
                    elif estado in ("nota_incorrecta", "octava_incorrecta", "fuera_de_rango"):
                        bg_color = tema.ERROR_SUAVE
                    else:
                        bg_color = tema.NEUTRO_SUAVE

                    h_carta = altos_carta_nor[n_col]
                    centros = _centros_filas(n_col, cy, h_carta)
                    radio = dp(10) if n_col == 1 else dp(7)
                    tam_txt = (dp(14) if n_col == 1 else (dp(12.5) if n_col == 2 else dp(11.5))) * factor

                    for idx_n, txt in enumerate(nombres_col):
                        cy_c = centros[idx_n]
                        Color(*bg_color)
                        RoundedRectangle(
                            pos=(pos_x - ancho_nor / 2, cy_c - h_carta / 2),
                            size=(ancho_nor, h_carta),
                            radius=[radio],
                        )
                        Color(*color_estado)
                        Line(
                            rounded_rectangle=[pos_x - ancho_nor / 2, cy_c - h_carta / 2, ancho_nor, h_carta, radio],
                            width=1.0,
                        )
                        y_txt = cy_c - dp(9) * factor if n_col == 1 else cy_c
                        dibujo.texto(txt, pos_x, y_txt, tam_txt, color_estado, ancla="centro")

                    y_simb = (centros[0] + dp(10) * factor) if n_col == 1 else (centros[0] + h_carta / 2 + dp(8) * factor)
                    dibujo.texto(simbolo, pos_x, y_simb, dp(12) * factor, color_estado, ancla="centro", negrita=True)

                else:
                    h_carta = altos_carta_nor[n_col]
                    centros = _centros_filas(n_col, cy, h_carta)
                    radio = dp(10) if n_col == 1 else dp(7)
                    tam_fut = (dp(16) if n_col == 1 else (dp(14) if n_col == 2 else dp(12.5))) * factor
                    es_proxima = (i == actual + 1)
                    bg = tema.SUPERFICIE if es_proxima else tema.SUPERFICIE_2
                    borde = tema.BORDE_FUERTE if es_proxima else tema.BORDE
                    grosor = 1.2 if es_proxima else 0.8
                    color_txt = dibujo.TINTA if es_proxima else dibujo.TINTA_SUAVE

                    for idx_n, txt in enumerate(nombres_col):
                        cy_c = centros[idx_n]
                        Color(*bg)
                        RoundedRectangle(
                            pos=(pos_x - ancho_nor / 2, cy_c - h_carta / 2),
                            size=(ancho_nor, h_carta),
                            radius=[radio],
                        )
                        Color(*borde)
                        Line(
                            rounded_rectangle=[pos_x - ancho_nor / 2, cy_c - h_carta / 2, ancho_nor, h_carta, radio],
                            width=grosor,
                        )
                        dibujo.texto(txt, pos_x, cy_c, tam_fut, color_txt, ancla="centro", negrita=es_proxima)

            StencilUnUse()
            Rectangle(pos=(self.x + dp(2), self.y + dp(2)), size=(self.width - dp(4), self.height - dp(4)))
            StencilPop()