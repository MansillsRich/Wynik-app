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

# ------------------------------------------------------------------------------ colores (RGBA)
FONDO = (0.922, 0.969, 0.980, 1.0)               # #EBF7FA, fondo superior cielo-hielo
FONDO_INFERIOR = (0.961, 0.984, 0.992, 1.0)      # #F5FBFD, fondo inferior del degradado base
SUPERFICIE = (1.000, 1.000, 1.000, 0.82)         # #FFFFFF (82%), tarjetas de vidrio esmerilado
SUPERFICIE_2 = (0.918, 0.961, 0.973, 0.88)       # #EAF5F8 (88%), superficies secundarias / campos
SUPERFICIE_LIMPIA = (0.980, 0.996, 1.000, 0.96)  # #FAFEFF (96%), pentagrama y guía («Aero Limpio»)
SUPERFICIE_CONTROL = (1.000, 1.000, 1.000, 0.78) # #FFFFFF (78%), vidrio plano de controles secundarios

BORDE = (0.796, 0.910, 0.937, 1.0)               # #CBE8EF, borde fino de tarjetas (1 dp)
BORDE_CONTROL = (0.722, 0.839, 0.871, 1.0)       # #B8D6DE, borde limpio de botones secundarios
BORDE_FUERTE = BORDE_CONTROL                     # alias de compatibilidad con .kv y widgets

PRIMARIO = (0.055, 0.353, 0.384, 1.0)            # #0E5A62, inicio degradado hero / acento profundo
PRIMARIO_OSCURO = (0.035, 0.255, 0.282, 1.0)     # #094148, contraste sobre primario
PRIMARIO_AQUA = (0.098, 0.655, 0.722, 1.0)       # #19A7B8, activos, filtros, fin degradado hero
PRIMARIO_SUAVE = (0.843, 0.945, 0.961, 1.0)      # #D7F1F5, fondos suaves de píldoras activas
SOBRE_PRIMARIO = (1.000, 1.000, 1.000, 1.0)      # #FFFFFF

ESMERALDA = (0.176, 0.745, 0.498, 1.0)           # #2DBE7F, barras líquidas, modo activo, CTA Practicar
ESMERALDA_SUAVE = (0.855, 0.969, 0.918, 1.0)     # #DAF7EA, fondo suave esmeralda

ACENTO = (0.949, 0.624, 0.239, 1.0)              # #F29F3D, acento ámbar (gota del logo / avisos)
ACENTO_SUAVE = (0.996, 0.945, 0.875, 1.0)        # #FEF1DF, fondo suave de avisos

TINTA = (0.063, 0.196, 0.227, 1.0)               # #10323A, títulos y texto principal
TINTA_SUAVE = (0.290, 0.420, 0.451, 1.0)         # #4A6B73, subtítulos, metadatos, fechas
TINTA_TENUE = (0.455, 0.569, 0.600, 1.0)         # #749199, placeholders / texto inactivo

CORRECTO = (0.122, 0.639, 0.357, 1.0)            # #1FA35B, nota afinada <= ±25 cents (✓)
CORRECTO_SUAVE = (0.859, 0.965, 0.902, 1.0)      # #DBF6E6
DESAFINADO = (0.831, 0.533, 0.090, 1.0)          # #D48817, nota desafinada ±25..50 cents (≈)
DESAFINADO_SUAVE = (0.992, 0.945, 0.851, 1.0)    # #FDF1D9
ERROR = (0.851, 0.243, 0.212, 1.0)               # #D93E36, nota incorrecta > 50 cents (✗)
ERROR_SUAVE = (0.988, 0.894, 0.890, 1.0)         # #FCE4E3
NEUTRO = (0.380, 0.494, 0.525, 1.0)              # #617E86
NEUTRO_SUAVE = (0.894, 0.941, 0.953, 1.0)        # #E4F0F3

SOMBRA = (0.055, 0.353, 0.384, 0.10)             # #0E5A62 (10%), sombra ambiental fría
VELO = (0.039, 0.145, 0.169, 0.45)               # fondo frío translúcido de los diálogos
BRILLO_ESPECULAR = (1.000, 1.000, 1.000, 0.24)   # #FFFFFF (24%), reflejo superior en botones gel y hero
HALO_ACTUAL = (0.098, 0.655, 0.722, 0.32)        # #19A7B8 (32%), resplandor en la nota actual y guía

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
DURACION_TRANSICION = 0.24
DURACION_ANIMACION = 0.18
DURACION_PULSACION_ENTRADA = 0.08
DURACION_PULSACION_SALIDA = 0.12
DURACION_FILTRO = 0.18
DURACION_ACIERTO = 0.22
DURACION_PROGRESO = 0.55
DURACION_LISTA = 0.20
DURACION_FLOTACION = 3.4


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
