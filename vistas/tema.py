"""
Sistema visual de Wynik (Neo-Frutiger Aero): colores, tipografía, medidas y puntos de corte.

Un único sitio para los valores que comparten `wynik.kv`, los componentes (`componentes.py`)
y los dibujos (`widgets/`). No importa Kivy: las medidas están en dp y los tamaños de letra en
sp, y quien los usa los convierte.

Paleta Neo-Frutiger Aero: fondo cielo-hielo, tarjetas de vidrio esmerilado translúcido,
azul petróleo, aqua luminoso y esmeralda líquida, tinta profunda y ámbar luminoso como acento.
Los colores de evaluación (acierto, desafinada, error, sin evaluar) van siempre acompañados de
un símbolo: el color nunca es la única señal.
"""

import os as _os

# ------------------------------------------------------------------------------ assets glossy
_ASSETS_DIR = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "assets")


def _asset(nombre: str) -> str:
    ruta = _os.path.join(_ASSETS_DIR, nombre)
    return ruta if _os.path.isfile(ruta) else ""


FONDO_AERO_PATH = _asset("fondo_aero.jpg")
ILUSTRACION_PORTADA_PATH = _asset("ilustracion_portada.png")
ICONO_IMPORTAR_PATH = _asset("icon_importar.png")
ICONO_PARTITURAS_PATH = _asset("icon_partituras.png")
ICONO_PROGRESO_PATH = _asset("icon_progreso.png")
ICONO_AJUSTES_PATH = _asset("icon_ajustes.png")

# ------------------------------------------------------------------------------ colores (RGBA)
FONDO = (0.788, 0.933, 0.973, 1.0)               # #C9EEF8, cielo-aqua superior vibrante
FONDO_INFERIOR = (0.910, 0.980, 0.988, 1.0)      # #E8FAFC, cielo-hielo inferior
SUPERFICIE = (1.000, 1.000, 1.000, 0.58)         # #FFFFFF (58%), verdadero Liquid Glass
SUPERFICIE_2 = (0.918, 0.969, 0.984, 0.72)       # #EAF7FB (72%), superficies secundarias / campos
SUPERFICIE_LIMPIA = (0.984, 0.996, 1.000, 0.90)  # #FBFEFF (90%), pentagrama y guía («Aero Limpio»)
SUPERFICIE_CONTROL = (1.000, 1.000, 1.000, 0.66) # #FFFFFF (66%), vidrio translúcido de controles

BORDE = (0.745, 0.918, 0.957, 0.92)              # borde vítreo exterior luminoso
BORDE_CONTROL = (0.686, 0.851, 0.894, 0.92)      # borde limpio de botones secundarios
BORDE_FUERTE = BORDE_CONTROL                     # alias de compatibilidad con .kv y widgets
BORDE_BRILLO = (1.000, 1.000, 1.000, 0.85)       # borde interior especular blanco brillante (1.2 dp)

PRIMARIO = (0.043, 0.369, 0.420, 1.0)            # #0B5E6B, acento profundo / inicio hero
PRIMARIO_OSCURO = (0.027, 0.255, 0.298, 1.0)     # #07414C, contraste alto en títulos
PRIMARIO_AQUA = (0.000, 0.706, 0.847, 1.0)       # #00B4D8, cian vibrante (Instrumento / Vista / activos)
PRIMARIO_TURQUESA = (0.094, 0.796, 0.859, 1.0)   # #18CBDB, turquesa luminoso (fin hero y halos)
PRIMARIO_SUAVE = (0.816, 0.957, 0.984, 0.86)     # #D0F4FB, fondos suaves cian
SOBRE_PRIMARIO = (1.000, 1.000, 1.000, 1.0)      # #FFFFFF

ESMERALDA = (0.063, 0.788, 0.482, 1.0)           # #10C97B, esmeralda vibrante (Modo / Practicar / acierto)
ESMERALDA_SUAVE = (0.835, 0.976, 0.918, 0.88)    # #D5F9EA, fondo suave esmeralda
HOJA_ESMERALDA = (0.094, 0.745, 0.467, 1.0)      # vegetación Frutiger Aero
HOJA_LIMA = (0.486, 0.855, 0.278, 1.0)           # toque lima translúcido en hojas

ACENTO = (0.961, 0.620, 0.043, 1.0)              # #F59E0B, ámbar vibrante (Tempo / avisos)
ACENTO_SUAVE = (0.996, 0.953, 0.855, 0.90)       # #FEF3DA, fondo suave ámbar

TINTA = (0.047, 0.176, 0.212, 1.0)               # #0C2D36, títulos y texto principal de alto contraste
TINTA_SUAVE = (0.255, 0.396, 0.435, 1.0)         # #41656F, subtítulos, metadatos, fechas
TINTA_TENUE = (0.435, 0.557, 0.592, 1.0)         # #6F8E97, placeholders / texto inactivo

CORRECTO = (0.063, 0.725, 0.427, 1.0)            # #10B96D, nota afinada <= ±25 cents (✓)
CORRECTO_SUAVE = (0.843, 0.976, 0.910, 0.92)     # #D7F9E8
DESAFINADO = (0.878, 0.549, 0.047, 1.0)          # #E08C0C, nota desafinada ±25..50 cents (≈)
DESAFINADO_SUAVE = (0.996, 0.949, 0.847, 0.92)   # #FEF2D8
ERROR = (0.859, 0.235, 0.208, 1.0)               # #DB3C35, nota incorrecta > 50 cents (✗)
ERROR_SUAVE = (0.992, 0.894, 0.890, 0.92)        # #FDE4E3
NEUTRO = (0.365, 0.482, 0.518, 1.0)              # #5D7B84
NEUTRO_SUAVE = (0.890, 0.945, 0.961, 0.85)       # #E3F1F5

SOMBRA = (0.020, 0.320, 0.380, 0.13)             # sombra ambiental fría
VELO = (0.039, 0.145, 0.169, 0.45)               # fondo frío translúcido de los diálogos
BRILLO_ESPECULAR = (1.000, 1.000, 1.000, 0.30)   # reflejo superior curvo en botones gel y hero
HALO_ACTUAL = (0.000, 0.706, 0.847, 0.38)        # resplandor cian vibrante en la nota actual y guía

# Estado visual del resultado → (color, fondo suave, icono, etiqueta breve)
ESTADOS = {
    "correcta": (CORRECTO, CORRECTO_SUAVE, "check-circle", "Correcta"),
    "desafinada": (DESAFINADO, DESAFINADO_SUAVE, "approximately-equal", "Desafinada"),
    "error": (ERROR, ERROR_SUAVE, "close-circle", "Error"),
    "sin_evaluar": (NEUTRO, NEUTRO_SUAVE, "circle-outline", "Sin evaluar"),
    "omitida": (NEUTRO, NEUTRO_SUAVE, "minus-circle-outline", "Sin tocar"),
    "fuera_de_rango": (ERROR, ERROR_SUAVE, "alert-circle-outline", "Fuera de rango"),
    "cuenta": (ACENTO, ACENTO_SUAVE, "timer-sand", "Prepárate"),
    "escuchando": (PRIMARIO, PRIMARIO_SUAVE, "microphone", "Escuchando"),
    "terminada": (PRIMARIO, PRIMARIO_SUAVE, "flag-checkered", "Terminada"),
    "neutro": (NEUTRO, NEUTRO_SUAVE, "music-note-outline", "Pendiente"),
}

# ------------------------------------------------------------------------------ tipografía
# DejaVu Sans tiene ♭ ♯ ♮ ♩ ✓ ✗: se usa en todo lo que puede llevar nombres de notas o de
# partituras. Roboto (incluida en KivyMD) solo en rótulos fijos sin símbolos musicales.
FUENTE_TEXTO = "WynikTexto"      # DejaVu Sans
FUENTE_TITULO = "WynikTitulo"    # Roboto Bold
FUENTE_ROTULO = "WynikRotulo"    # Roboto Medium

# tamaños en sp
T_PANTALLA = 24     # título grande (nota esperada aparte)
T_TITULO = 20
T_SUBTITULO = 16
T_CUERPO = 15
T_SECUNDARIO = 13
T_ETIQUETA = 12
T_NOTA = 44         # nota esperada en la práctica

# ------------------------------------------------------------------------------ medidas (dp)
MARGEN = 16
HUECO = 12
RADIO_HERO = 24
RADIO = 18
RADIO_BOTON = 14
RADIO_PEQUENO = 12
ALTO_BARRA = 60
ALTO_BOTON = 48
ALTO_TOQUE = 44     # área mínima de pulsación
ALTO_NAV_MOVIL = 64
ANCHO_CONTENIDO = 760

# Puntos de corte (dp)
ANCHO_MEDIO = 600   # desde aquí, dos columnas en listas y opciones
ANCHO_AMPLIO = 900  # desde aquí, la práctica reparte partitura y guía en horizontal
ALTO_BAJO = 480     # por debajo, la práctica se reparte en dos columnas (apaisado)

# ------------------------------------------------------------------------------ animaciones (s)
DURACION_TRANSICION = 0.26
DURACION_ANIMACION = 0.18
DURACION_PULSACION_ENTRADA = 0.08
DURACION_PULSACION_SALIDA = 0.16
DURACION_FILTRO = 0.18
DURACION_ACIERTO = 0.24
DURACION_PROGRESO = 0.55
DURACION_LISTA = 0.20
DURACION_FLOTACION = 3.2


def modo_practica(ancho_dp: float, alto_dp: float) -> str:
    """Reparto de la pantalla de práctica según el espacio disponible (en dp):
    «apaisada» (baja y más ancha que alta), «amplia» (partitura arriba, guía a la derecha) o
    «vertical» (todo apilado)."""
    if alto_dp < ALTO_BAJO and ancho_dp > alto_dp:
        return "apaisada"
    if alto_dp >= ALTO_BAJO and (ancho_dp >= ANCHO_AMPLIO or (ancho_dp >= 720 and ancho_dp > alto_dp * 1.15)):
        return "amplia"
    return "vertical"


def con_alfa(color, alfa):
    return (color[0], color[1], color[2], alfa)
