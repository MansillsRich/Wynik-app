"""
Aplicación KivyMD (WynikApp): navegación, pantallas y conexión con la práctica.

La lógica no depende de Kivy y vive en los servicios y el núcleo:
- `servicios.practica_service.ControladorPractica`: micrófono, análisis en otro hilo,
  calibración, cuenta previa y sesión (`nucleo.sesion`).
- `nucleo.digitacion`: posiciones de guitarra y teclas de piano para la guía visual.
- `servicios.audio_service`: guía de audio desde los tiempos de la partitura.

Esta clase traduce el estado de la práctica a propiedades que muestra `wynik.kv`. La guía de
audio y la escucha nunca coinciden: empezar a escuchar detiene la guía y reproducir la guía
detiene la escucha (C10).

La interfaz (Bloque 3) se carga una sola vez en `build()`: `componentes.kv` y `wynik.kv`.
`load_kv` se anula a propósito: Kivy cargaba `wynik.kv` por el nombre de la clase y `build()`
lo volvía a cargar, con lo que cada regla se aplicaba dos veces (textos y botones duplicados y
superpuestos, avisos «[Factory] Ignored class … re-declaration»).
"""

import datetime
import os
from pathlib import Path
import struct
import threading
import time
import unicodedata

from kivy.clock import Clock
from kivy.core.audio import SoundLoader
for _cls in getattr(SoundLoader, "_classes", []):
    try:
        _cls.extensions()
    except Exception:
        pass
from kivy.lang import Builder
from kivy.properties import (BooleanProperty, DictProperty, ListProperty, NumericProperty,
                             ObjectProperty, StringProperty)

from kivymd.app import MDApp

# Servicios y núcleo (sin Kivy)
from servicios.reproductor_guia import ReproductorGuia
from servicios.analytics_service import generar_id as generar_id_analitica, registrar_evento
from servicios import (
    cargar_partitura_estructurada,
    ErrorPartitura,
    generar_guia,
    generar_audio_guia,
    formatear_tiempo,
    duracion_wav,
    cargar_historial,
    agregar_al_historial,
    detalle_de_entrada,
    nombre_para_mostrar,
    cargar_ajustes,
    guardar_ajustes,
    cargar_progreso,
    registrar_sesion,
    resumen_por_partitura,
    ErrorOMR,
    convertir_a_musicxml,
    es_archivo_omr,
    omr_disponible,
)

# Vistas y componentes UI
from .screens import (
    MenuScreen,
    ElegirPartituraScreen,
    AjustesInicioScreen,
    InterpreteScreen,
    AjustesScreen,
    ProgresoScreen,
    PartituraSimpleScreen,
)
from .widgets import PartituraWidget, GuiaInstrumentoWidget, PartituraSimpleWidget
from .dialogs import abrir_selector_de_archivo

_VISTAS_DIR = Path(__file__).resolve().parent
KV_PATH = str(_VISTAS_DIR / "wynik.kv")
KV_COMPONENTES = str(_VISTAS_DIR / "componentes.kv")
ASSETS_DIR = str(_VISTAS_DIR / "assets")
ICONO_APP_PATH = str(_VISTAS_DIR / "assets" / "wynik_isotipo.png")
LOGO_BLANCO_PATH = str(_VISTAS_DIR / "assets" / "wynik_logo_blanco.png")
# Profundidad de cada pantalla: decide el sentido de la transición (adelante / atrás).
PROFUNDIDAD = {"menu": 0, "elegir_partitura": 1, "progreso": 1, "ajustes": 2,
               "ajustes_inicio": 2, "interprete": 3, "partitura_simple": 3}
INTERVALO_TICK_S = 1.0 / 30.0
# Tiempo que se espera tras detener la guía de audio antes de abrir el micrófono: lo que tarda
# en apagarse el altavoz y la sala. El reproductor no informa cuándo termina de sonar (con SDL2
# no hay posición ni cola), así que es una guarda fija y no una medida. Propuesta inicial, sin
# validar con altavoces reales.
GUARDA_COLA_GUIA_S = 0.35
# Segunda pulsación de «Atrás» que confirma salir de la práctica o de la aplicación.
CONFIRMAR_ATRAS_S = 2.5
# Pantalla a la que lleva «Atrás» desde cada pantalla (ajustes y práctica se tratan aparte).
ATRAS = {"elegir_partitura": "menu", "progreso": "menu", "ajustes_inicio": "elegir_partitura"}

from . import tema  # noqa: E402

COLOR_NEUTRO = list(tema.NEUTRO)
COLOR_CORRECTO = list(tema.CORRECTO)
COLOR_DESAFINADO = list(tema.DESAFINADO)
COLOR_ERROR = list(tema.ERROR)


def _resolver_icono_ventana(ruta: str) -> str | None:
    """Devuelve una ruta segura para `self.icon` o `None` si el archivo no existe.

    En Linux/X11, `SDL_SetWindowIcon` envía los píxeles sin comprimir en `_NET_WM_ICON` y Xlib
    aborta con `BadLength` si el PNG supera el límite del protocolo (p. ej. 2048×2048 px).
    Cuando supera 512×512 px, se cachea una copia de 512×512 px en el directorio temporal.
    """
    if not os.path.isfile(ruta):
        return None
    try:
        with open(ruta, "rb") as archivo:
            cabecera = archivo.read(24)
    except OSError:
        return ruta
    if len(cabecera) == 24 and cabecera[:8] == b"\x89PNG\r\n\x1a\n":
        ancho, alto = struct.unpack(">II", cabecera[16:24])
        if ancho > 512 or alto > 512:
            try:
                import tempfile
                from PIL import Image

                destino = os.path.join(tempfile.gettempdir(), "wynik_isotipo_512.png")
                if (
                    not os.path.isfile(destino)
                    or os.path.getmtime(destino) < os.path.getmtime(ruta)
                ):
                    filtro = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
                    with Image.open(ruta) as img:
                        img.resize((512, 512), filtro).save(destino, "PNG")
                return destino
            except Exception:  # noqa: BLE001
                return ruta
    return ruta


class WynikApp(MDApp):
    """Aplicación KivyMD y controlador de vistas de Wynik."""

    # Ajustes de práctica (persistentes)
    instrumento = StringProperty("piano")
    afinacion_guitarra = StringProperty("estandar")
    la4 = NumericProperty(440.0)
    factor_tempo = NumericProperty(1.0)
    tolerancia_ms = NumericProperty(150)
    seguir_de_largo = BooleanProperty(True)          # True: seguir el tempo; False: esperar
    evaluar_acordes = BooleanProperty(False)         # False: solo melodía; True: acorde completo
    mostrar_bienvenida = BooleanProperty(True)       # mostrar aviso inicial al abrir la app
    mostrar_ayuda_importacion = BooleanProperty(True)  # mostrar guía de formatos al abrir archivos
    notacion_solfeo = BooleanProperty(False)
    calibrar_al_iniciar = BooleanProperty(True)
    sensibilidad_manual = BooleanProperty(False)
    sensibilidad_microfono = NumericProperty(50)
    texto_sensibilidad = StringProperty("Sensibilidad: 50 % (-50 dBFS)")
    pulsos_cuenta = NumericProperty(3)
    bpm = NumericProperty(120)                       # tempo de listas sin tiempos propios
    texto_dispositivo = StringProperty("Micrófono predeterminado del sistema")
    texto_calibracion = StringProperty("Sin medir: se usan niveles por defecto.")

    # Partitura
    notas_partitura = ListProperty([])
    estado_notas = ListProperty([])                  # True / False / None (compatibilidad)
    resultados_notas = ListProperty([])              # nucleo.sesion.EstadoNota (valores)
    disposicion_partitura = ObjectProperty(None, allownone=True)  # nucleo.notacion.Disposicion
    nombre_partitura = StringProperty("(Sin partitura)")
    resumen_partitura = StringProperty("")
    avisos_partitura = StringProperty("")
    historial_partituras = ListProperty([])
    ultima_partitura = StringProperty("")
    tempo_partitura = NumericProperty(120)
    texto_tempo = StringProperty("")
    texto_instrumento = StringProperty("")
    texto_afinacion = StringProperty("")             # afinación de guitarra activa (breve)
    nombre_instrumento = StringProperty("Piano")
    pantalla_anterior = StringProperty("menu")
    convencion_guitarra = StringProperty("auto")     # auto | sonora | escrita_octava_alta
    convencion_elegible = BooleanProperty(False)     # la guitarra ambigua deja elegir
    partitura_multiparte = BooleanProperty(False)
    parte_seleccionada_id = StringProperty("")
    partes_disponibles = ListProperty([])          # [{"id", "nombre", "notas", "perfil"}]
    usar_vista_simple = BooleanProperty(False)       # usar PartituraSimpleScreen en lugar de InterpreteScreen
    escala_fuente = NumericProperty(1.0)             # escala del tamaño de fuente (1.0 = normal, 1.15 = grande, 1.3 = muy grande)

    # Práctica
    estado_practica = StringProperty("lista")
    indice_actual = NumericProperty(0)
    texto_estado = StringProperty("")
    texto_esperada = StringProperty("")
    texto_esperada_detalle = StringProperty("")
    texto_detectada = StringProperty("Todavía no se ha oído ninguna nota.")
    texto_resultado = StringProperty("Pulsa «Empezar» cuando estés listo")
    icono_resultado = StringProperty("microphone-outline")
    color_resultado = ListProperty(COLOR_NEUTRO)
    texto_guia = StringProperty("")
    modelo_guia = DictProperty({"tipo": "vacio", "mensaje": ""})
    progreso = NumericProperty(0)
    texto_progreso = StringProperty("")
    texto_boton_principal = StringProperty("Empezar")
    icono_boton_principal = StringProperty("play")
    texto_resumen_progreso = StringProperty("")
    # Bloque 3: estado visual de la práctica
    clave_resultado = StringProperty("neutro")       # clave de vistas.tema.ESTADOS
    nota_detectada = StringProperty("")
    cents_detectados = ObjectProperty(None, allownone=True)
    texto_aviso = StringProperty("")                 # señal débil, ruido, fuera de tiempo…
    nivel_practica_dbfs = NumericProperty(-60.0)     # nivel de entrada para pulso del botón Pausar
    # Inicio, biblioteca y progreso
    texto_ultima = StringProperty("")
    texto_biblioteca = StringProperty("")
    texto_progreso_inicio = StringProperty("")
    texto_progreso_detalle = StringProperty("")
    progreso_media = NumericProperty(0)
    progreso_sesiones = NumericProperty(0)
    progreso_historial = ListProperty([])
    ruta_isotipo = StringProperty("")
    ruta_logo_blanco = StringProperty("")
    safe_top = NumericProperty(0.0)
    safe_bottom = NumericProperty(0.0)
    microfono_disponible = BooleanProperty(False)
    texto_pie_inicio = StringProperty("Micrófono listo · La4 = 440 Hz")
    busqueda_partituras = StringProperty("")
    filtro_instrumento_biblioteca = StringProperty("todas")
    orden_biblioteca = StringProperty("recientes")
    texto_orden_biblioteca = StringProperty("Ordenar: Recientes ▾")
    biblioteca_filtrada_vacia = BooleanProperty(False)
    texto_pie_biblioteca = StringProperty("0 partituras · Almacenamiento local")
    nivel_microfono_dbfs = NumericProperty(-60.0)
    umbral_microfono_dbfs = NumericProperty(-50.0)

    # Reproductor de la guía de audio
    reproduciendo_audio = BooleanProperty(False)
    volumen_audio = NumericProperty(0.8)
    posicion_audio_actual = NumericProperty(0)
    duracion_audio_total = NumericProperty(1)
    tiempo_actual_str = StringProperty("00:00")
    duracion_total_str = StringProperty("00:00")
    audio_busqueda = BooleanProperty(False)          # el reproductor admite posición y búsqueda
    audio_pausa = BooleanProperty(False)             # … y por tanto pausa real
    audio_pausado = BooleanProperty(False)
    texto_audio_info = StringProperty("")
    # Metrónomo y pista de referencia simultánea durante la práctica
    metronomo_activo = BooleanProperty(False)
    pulso_metronomo_visual = NumericProperty(0.0)
    pista_en_practica = BooleanProperty(False)
    volumen_pista = NumericProperty(0.55)

    # =========================================================================
    #  Arranque
    # =========================================================================

    def load_kv(self, filename=None):
        """No se carga nada por el nombre de la clase: `build()` carga los archivos KV una sola
        vez (antes, `wynik.kv` se aplicaba dos veces)."""
        return False

    def build(self):
        from .fuentes import registrar_fuentes
        from . import componentes  # noqa: F401 - registra los componentes en Factory
        from .widgets import ilustraciones  # noqa: F401
        icono_ventana = _resolver_icono_ventana(ICONO_APP_PATH)
        if icono_ventana:
            self.icon = icono_ventana
        self.ruta_isotipo = ICONO_APP_PATH if os.path.isfile(ICONO_APP_PATH) else ""
        self.ruta_logo_blanco = LOGO_BLANCO_PATH if os.path.isfile(LOGO_BLANCO_PATH) else ""
        self._actualizar_safe_areas_ios()
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "Teal"
        registrar_fuentes(self.theme_cls)
        self._configurar_directorio_datos()
        self._inicializar_estado()
        self._cargar_ajustes()
        self.historial_partituras = cargar_historial()
        self._actualizar_ultima()
        self._con_interfaz = True
        # Tras redimensionar, los textos que se parten en líneas cambian la altura de tarjetas
        # y filas de rejilla en cadena: se asienta en 21–40 pasadas del reloj (medido; no es un
        # bucle: en reposo no hay ninguna). Con el límite de 20 de Kivy quedaba para el
        # fotograma siguiente y avisaba «too much iteration».
        Clock.max_iteration = 40
        for ruta in (KV_COMPONENTES, KV_PATH):
            Builder.unload_file(ruta)        # por si build() se llama dos veces (pruebas)
        Builder.load_file(KV_COMPONENTES, encoding="utf-8")
        return Builder.load_file(KV_PATH, encoding="utf-8")

    def _configurar_directorio_datos(self):
        try:
            from kivy.utils import platform
            if platform in ("android", "ios"):
                from servicios.almacenamiento import configurar_directorio
                configurar_directorio(self.user_data_dir)
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] No se pudo preparar el directorio de datos: {error}")

    def _inicializar_estado(self):
        """Atributos de trabajo (también los usan las simulaciones, que no llaman a build)."""
        self.detector = None            # motor de escucha activo (o None)
        self.controlador = None         # ControladorPractica de la partitura actual
        self.partitura = None
        self.sonido_guia = None
        self.nota_esperada = None
        self.reloj = time.monotonic
        self.fabrica_captura = None     # None: micrófono del sistema (sounddevice)
        self.usar_hilo_analisis = True
        self.dispositivo_entrada = None
        self.ruido_calibrado = None
        self._siguiente_sesion = 1
        self._evento_tick = None
        self._evento_actualizar_progreso = None
        self._evento_calibracion = None
        self._motor_calibracion = None
        self._evento_sensibilidad = None
        self._motor_sensibilidad = None
        self._cola_sensibilidad = None
        self._sincronizando_sensibilidad = False
        self._evento_monitor_mic = None
        self._captura_monitor_mic = None
        self._cache_metadatos_partitura = {}
        self._dropdown_orden_biblioteca = None
        self._posicion_anterior = None
        self._guia_detenida_en = None   # instante en que se detuvo la guía (guarda de la cola)
        self._evento_espera_guia = None
        self._convenciones = {}         # ruta → convención de guitarra elegida en esta sesión
        self._partes_por_ruta = {}      # ruta → id de parte elegida en esta sesión
        self._atras_hasta = float("-inf")  # plazo de la segunda pulsación de «Atrás»
        self._ruta_actual = None
        self.reproductor = None         # servicios.reproductor_guia.ReproductorGuia
        self._con_interfaz = False      # True con la interfaz Kivy real (no en simulaciones)
        self._analytics_funnel_id = None
        self._analytics_practice_id = None
        self._analytics_practice_started_at = None
        self._analytics_practice_completed = False
        self._actualizar_textos_configuracion()

    def on_start(self):
        from kivy.core.window import Window
        Window.bind(on_keyboard=self._tecla)
        from kivy.utils import platform
        if platform == "android":
            self._solicitar_permisos_android()
        elif platform == "ios":
            self._configurar_ios()
            Window.bind(size=self._actualizar_safe_areas_ios)
            Clock.schedule_once(self._actualizar_safe_areas_ios, 0.1)
        self._refrescar_lista_partituras(animar=False)
        self._actualizar_textos_configuracion()
        self.refrescar_inicio()
        if self.mostrar_bienvenida:
            Clock.schedule_once(lambda _dt: self._mostrar_bienvenida_inicial(), 0.15)

    def _mostrar_bienvenida_inicial(self):
        from .dialogs import mostrar_bienvenida
        mostrar_bienvenida(self._al_cerrar_bienvenida)

    def _al_cerrar_bienvenida(self, no_volver_a_mostrar: bool):
        if no_volver_a_mostrar and self.mostrar_bienvenida:
            self.mostrar_bienvenida = False
            self._guardar_ajustes(inmediato=True)

    def _solicitar_permisos_android(self, callback=None):
        try:
            from android.permissions import Permission, request_permissions

            def _on_resultado(perms, results):
                if callback:
                    callback(perms, results)

            request_permissions([
                Permission.RECORD_AUDIO,
                Permission.READ_EXTERNAL_STORAGE,
                Permission.WRITE_EXTERNAL_STORAGE,
            ], _on_resultado if callback else None)
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] Solicitud de permisos Android: {error}")

    def _configurar_ios(self):
        """Configura AVAudioSession (PlayAndRecord + DefaultToSpeaker) y evita apagar la pantalla."""
        try:
            from audio.ios_audio import configurar_sesion_audio_ios
            configurar_sesion_audio_ios()
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] Configuración audio iOS: {error}")
        try:
            from pyobjus import autoclass
            UIApplication = autoclass("UIApplication")
            UIApplication.sharedApplication().setIdleTimerDisabled_(True)
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] idleTimerDisabled iOS: {error}")
        self._actualizar_safe_areas_ios()

    def _actualizar_safe_areas_ios(self, *_args):
        """Calcula `safe_top` y `safe_bottom` exactos en píxeles de Kivy desde UIKit `safeAreaInsets`."""
        try:
            from kivy.utils import platform
        except Exception:  # noqa: BLE001
            return
        if platform != "ios":
            self.safe_top = 0.0
            self.safe_bottom = 0.0
            return

        from kivy.core.window import Window
        from kivy.metrics import dp

        fallback_top = float(dp(32))
        fallback_bottom = float(dp(14))

        def _prop(obj, nombre):
            val = getattr(obj, nombre, None)
            return val() if callable(val) else val

        top_pts = 0.0
        bottom_pts = 0.0
        screen_height_pt = 0.0
        leido = False
        try:
            from pyobjus import autoclass
            UIApplication = autoclass("UIApplication")
            app_ios = UIApplication.sharedApplication()
            ventana = None

            # 1) Preferir UIWindowScene activa vía connectedScenes (iOS 13+)
            scenes = _prop(app_ios, "connectedScenes")
            if scenes is not None:
                all_objs = _prop(scenes, "allObjects")
                if all_objs is not None:
                    for i in range(int(all_objs.count())):
                        sc = all_objs.objectAtIndex_(i)
                        ws = _prop(sc, "windows")
                        if ws is not None:
                            for j in range(int(ws.count())):
                                w = ws.objectAtIndex_(j)
                                if bool(_prop(w, "isKeyWindow")):
                                    ventana = w
                                    break
                                if ventana is None:
                                    ventana = w
                        if ventana is not None and bool(_prop(ventana, "isKeyWindow")):
                            break

            # 2) Respaldo: keyWindow / windows directo en UIApplication
            if ventana is None:
                ventana = _prop(app_ios, "keyWindow")
            if ventana is None:
                ws = _prop(app_ios, "windows")
                if ws is not None and int(ws.count()) > 0:
                    ventana = ws.objectAtIndex_(0)

            if ventana is not None:
                bounds = _prop(ventana, "bounds")
                if bounds is not None and getattr(bounds, "size", None) is not None:
                    screen_height_pt = float(getattr(bounds.size, "height", 0.0) or 0.0)
                insets = _prop(ventana, "safeAreaInsets")
                if insets is not None:
                    top_pts = float(getattr(insets, "top", 0.0) or 0.0)
                    bottom_pts = float(getattr(insets, "bottom", 0.0) or 0.0)
                    leido = True

            if screen_height_pt <= 0.0:
                UIScreen = autoclass("UIScreen")
                main_screen = UIScreen.mainScreen()
                s_bounds = _prop(main_screen, "bounds")
                if s_bounds is not None and getattr(s_bounds, "size", None) is not None:
                    screen_height_pt = float(getattr(s_bounds.size, "height", 0.0) or 0.0)
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] safeAreaInsets iOS fallback: {error}")

        if leido and (top_pts > 0.0 or bottom_pts > 0.0) and screen_height_pt > 0.0 and Window.height > 0:
            escala = float(Window.height) / max(screen_height_pt, 1.0)
            top_pt = min(max(top_pts, 0.0), 54.0)
            top_pt_optico = max(0.0, top_pt - 8.0)
            bottom_pt = min(max(bottom_pts, 0.0), 22.0)
            self.safe_top = top_pt_optico * escala
            self.safe_bottom = bottom_pt * escala
        else:
            es_apaisado = Window.width > Window.height
            self.safe_top = float(dp(8)) if es_apaisado else fallback_top
            self.safe_bottom = float(dp(12)) if es_apaisado else fallback_bottom

    def _asegurar_permiso_microfono(self, al_conceder=None) -> bool:
        from kivy.utils import platform
        if platform != "android":
            return True
        try:
            from android.permissions import Permission, check_permission
            if check_permission(Permission.RECORD_AUDIO):
                return True
            self._mensaje("Se requiere permiso de micrófono para continuar.")

            def _on_resultado(perms, results):
                if any(results) and al_conceder:
                    Clock.schedule_once(lambda dt: al_conceder(), 0)

            self._solicitar_permisos_android(callback=_on_resultado)
            return False
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] Comprobación de permiso: {error}")
            return True

    def on_stop(self):
        self.detener_escucha()
        self._cancelar_calibracion()
        self.detener_monitor_microfono()
        self._guardar_ajustes(inmediato=True)

    def on_pause(self):
        self._guardar_ajustes(inmediato=True)
        return True

    def change_screen(self, screen_name: str):
        actual = self.root.current
        if screen_name == "ajustes" and actual != "ajustes":
            self.pantalla_anterior = actual
        transicion = getattr(self.root, "transition", None)
        if transicion is not None:
            if hasattr(transicion, "duration"):
                transicion.duration = tema.DURACION_TRANSICION
            if hasattr(transicion, "direction"):
                adelante = PROFUNDIDAD.get(screen_name, 0) >= PROFUNDIDAD.get(actual, 0)
                transicion.direction = "left" if adelante else "right"
        if screen_name != actual and self._con_interfaz:
            try:
                destino = self.root.get_screen(screen_name)
                from kivy.animation import Animation
                Animation.cancel_all(destino, "opacity")
                destino.opacity = 0.86
                Animation(opacity=1.0, d=0.22, t="out_cubic").start(destino)
            except Exception:
                pass
        self.root.current = screen_name

    def _mensaje(self, texto: str):
        """Mensaje breve en pantalla (y en la consola). Si el aviso no se puede mostrar, el
        motivo se escribe en la consola con su traza: nunca se pierde en silencio."""
        print(f"[Wynik] {texto}")
        try:
            self._mostrar_aviso(texto)
        except Exception:  # noqa: BLE001 - un aviso fallido no debe interrumpir la acción
            import traceback
            print(f"[Wynik] No se pudo mostrar el aviso en pantalla:\n{traceback.format_exc()}")

    def _mostrar_aviso(self, texto: str):
        from .avisos import mostrar_aviso
        mostrar_aviso(texto)

    def _dialogo(self, titulo: str, mensaje: str = "", **opciones):
        """Abre un diálogo (ver `vistas.dialogs.mostrar_dialogo`). Devuelve None si no hay
        interfaz o si falla (quien llama recurre entonces a `_mensaje`)."""
        if not self._con_interfaz:
            return None
        try:
            from .dialogs import mostrar_dialogo
            return mostrar_dialogo(titulo, mensaje, **opciones)
        except Exception:  # noqa: BLE001 - un diálogo fallido no debe interrumpir la acción
            import traceback
            print(f"[Wynik] No se pudo abrir el diálogo «{titulo}»:\n{traceback.format_exc()}")
            return None

    def _error(self, titulo: str, mensaje: str):
        """Error que el usuario tiene que leer: diálogo; si no se puede, aviso breve."""
        print(f"[Wynik] {titulo}: {mensaje}")
        if self._dialogo(titulo, mensaje, icono="alert-circle-outline", color_icono=tema.ERROR) is None:
            self._mensaje(mensaje)

    # =========================================================================
    #  Navegación: «Atrás» (tecla Esc en escritorio, botón o gesto en Android)
    # =========================================================================

    def _tecla(self, ventana, tecla, *args):
        """Esc / Atrás se gestionan aquí: devolver True evita que Kivy cierre la aplicación
        (en Android, que la mande a segundo plano)."""
        if tecla != 27:
            return False
        from .dialogs import cerrar_dialogo
        if self._con_interfaz and cerrar_dialogo():   # con un diálogo abierto, Atrás lo cierra
            self._atras_hasta = float("-inf")
            return True
        self.atras()
        return True

    def atras(self):
        """Vuelve a la pantalla anterior. En la práctica en curso y en Inicio hace falta una
        segunda pulsación en `CONFIRMAR_ATRAS_S` segundos: así un gesto accidental no pierde la
        sesión ni cierra la aplicación."""
        actual = self.root.current
        if actual == "menu":
            if self._confirmar_atras("Pulsa Atrás otra vez para salir de Wynik."):
                self.stop()
            return
        if actual in ("interprete", "partitura_simple"):
            if self.estado_practica in ("calibrando", "cuenta", "escuchando", "pausada"):
                dialogo = {"titulo": "¿Dejar la práctica?",
                           "mensaje": "Se perderá el avance de esta sesión.",
                           "icono": "exit-to-app",
                           "botones": (("Seguir practicando", "texto", None),
                                       ("Salir", "primario", self._salir_de_la_practica))}
                if not self._confirmar_atras("Pulsa Atrás otra vez para dejar la práctica; "
                                             "se perderá el avance de esta sesión.", dialogo):
                    return
            self._salir_de_la_practica()
            return
        if actual == "ajustes":
            self.change_screen(self.pantalla_anterior or "menu")
            return
        if actual == "ajustes_inicio":
            self.detener_audio()
        self.change_screen(ATRAS.get(actual, "menu"))

    def _salir_de_la_practica(self):
        self._atras_hasta = float("-inf")
        self.detener_escucha()
        self.detener_audio()
        self.change_screen("ajustes_inicio")

    def _confirmar_atras(self, aviso: str, dialogo: dict = None) -> bool:
        """True en la segunda pulsación dentro del plazo; si no, pide confirmación: con un
        diálogo (`dialogo`, argumentos de `_dialogo`) si se puede, o con el aviso breve."""
        ahora = self.reloj()
        if ahora <= self._atras_hasta:
            self._atras_hasta = float("-inf")
            return True
        self._atras_hasta = ahora + CONFIRMAR_ATRAS_S
        if dialogo is None or self._dialogo(**dialogo) is None:
            self._mensaje(aviso)
        return False

    # =========================================================================
    #  Ajustes persistentes
    # =========================================================================

    def _cargar_ajustes(self):
        ajustes = cargar_ajustes()
        self.instrumento = ajustes.instrumento
        self.afinacion_guitarra = ajustes.afinacion_guitarra
        self.la4 = ajustes.la4
        self.seguir_de_largo = ajustes.modo == "seguir_tempo"
        self.factor_tempo = ajustes.factor_tempo
        self.tolerancia_ms = ajustes.tolerancia_ms
        self.evaluar_acordes = getattr(ajustes, "evaluar_acordes", False)
        self.notacion_solfeo = ajustes.notacion_solfeo
        self.calibrar_al_iniciar = ajustes.calibrar_al_empezar
        self.sensibilidad_manual = getattr(ajustes, "sensibilidad_manual", False)
        self.sensibilidad_microfono = int(getattr(ajustes, "sensibilidad_microfono", 50))
        self._actualizar_texto_sensibilidad()
        self.pulsos_cuenta = ajustes.pulsos_cuenta
        self.dispositivo_entrada = ajustes.dispositivo
        self.volumen_audio = ajustes.volumen_guia
        self.usar_vista_simple = getattr(ajustes, "vista_simple", False)
        self.escala_fuente = float(getattr(ajustes, "escala_fuente", 1.0))
        self.mostrar_bienvenida = bool(getattr(ajustes, "mostrar_bienvenida", True))
        self.mostrar_ayuda_importacion = bool(getattr(ajustes, "mostrar_ayuda_importacion", True))
        from kivy.metrics import Metrics
        Metrics.fontscale = self.escala_fuente

        self._actualizar_textos_configuracion()

    def _guardar_ajustes(self, inmediato: bool = False):
        if inmediato:
            trigger = getattr(self, "_trigger_guardar_ajustes", None)
            if trigger is not None:
                trigger.cancel()
            self._guardar_ajustes_efectivo()
            return

        if getattr(self, "_trigger_guardar_ajustes", None) is None:
            self._trigger_guardar_ajustes = Clock.create_trigger(
                lambda _dt: self._guardar_ajustes_efectivo(), 0.4
            )
        self._trigger_guardar_ajustes()

    def _guardar_ajustes_efectivo(self):
        from servicios.ajustes_service import AjustesPractica
        guardar_ajustes(AjustesPractica(
            instrumento=self.instrumento, afinacion_guitarra=self.afinacion_guitarra,
            la4=float(self.la4), modo="seguir_tempo" if self.seguir_de_largo else "esperar_nota",
            factor_tempo=float(self.factor_tempo), tolerancia_ms=int(self.tolerancia_ms),
            notacion_solfeo=bool(self.notacion_solfeo),
            calibrar_al_empezar=bool(self.calibrar_al_iniciar),
            pulsos_cuenta=int(self.pulsos_cuenta), dispositivo=self.dispositivo_entrada,
            volumen_guia=float(self.volumen_audio),
            vista_simple=bool(self.usar_vista_simple),
            escala_fuente=float(self.escala_fuente),
            evaluar_acordes=bool(self.evaluar_acordes),
            sensibilidad_manual=bool(self.sensibilidad_manual),
            sensibilidad_microfono=int(self.sensibilidad_microfono),
            mostrar_bienvenida=bool(self.mostrar_bienvenida),
            mostrar_ayuda_importacion=bool(self.mostrar_ayuda_importacion)))

    def _perfil(self):
        from nucleo.instrumentos import PERFILES, perfil_de_guitarra
        if self.instrumento == "guitarra":
            return perfil_de_guitarra(self.afinacion_guitarra)
        return PERFILES.get(self.instrumento, PERFILES["piano"])

    def _actualizar_textos_configuracion(self):
        perfil = self._perfil()
        self.nombre_instrumento = perfil.nombre
        texto = f"{perfil.nombre}: notas de {perfil.rango_texto}, una cada vez."
        self.texto_afinacion = ""
        if perfil.clave == "guitarra":
            from nucleo.instrumentos import NOMBRES_AFINACION
            texto += f" Afinación: {NOMBRES_AFINACION[self.afinacion_guitarra]}."
            self.texto_afinacion = f"Afinación: {NOMBRES_AFINACION[self.afinacion_guitarra]} (se cambia en Ajustes)"
        texto += " Validación con instrumento real pendiente."
        self.texto_instrumento = texto
        tempo = self.tempo_partitura * self.factor_tempo
        self.texto_tempo = f"♩ = {tempo:.0f}  ({self.factor_tempo * 100:.0f} %)"

    def _ajuste_cambiado(self):
        self._actualizar_textos_configuracion()
        self._guardar_ajustes()
        if self.controlador is not None and self.estado_practica != "lista":
            self._mensaje("El cambio se aplicará al volver a empezar.")
        self.controlador = None
        if self.notas_partitura:
            self._mostrar_nota(int(self.indice_actual))
        # Generación perezosa (lazy) de la guía de audio:
        # En Android, invocar preparar_audio_guia() en cada cambio satura OpenSLES y CPU.
        # En su lugar, se descarga la guía existente; se generará a demanda cuando el
        # usuario pulse Play o al iniciar la práctica.
        if self.sonido_guia is not None or self.reproductor is not None:
            if self.reproductor is not None:
                self.reproductor.detener()
            if self.sonido_guia is not None:
                self.sonido_guia.stop()
                self.sonido_guia.unload()
            self.sonido_guia = None
            self.reproductor = None
            self._timbre_cargado = None
            self.reproduciendo_audio = False
            self.audio_pausado = False
        self._actualizar_info_audio()

    def cambiar_instrumento(self, clave: str):
        from nucleo.instrumentos import PERFILES
        perfil = PERFILES.get(clave)
        if perfil is None or perfil.experimental:
            self._mensaje(f"{perfil.nombre if perfil else clave}: todavía no disponible (experimental).")
            return
        self.instrumento = clave
        self._ajuste_cambiado()

    def cambiar_modo(self, seguir_tempo: bool):
        self.seguir_de_largo = bool(seguir_tempo)
        self._ajuste_cambiado()

    def cambiar_factor_tempo(self, delta: float):
        from servicios.ajustes_service import FACTOR_TEMPO_MAX, FACTOR_TEMPO_MIN
        self.factor_tempo = round(min(max(self.factor_tempo + delta, FACTOR_TEMPO_MIN),
                                      FACTOR_TEMPO_MAX), 2)
        self._ajuste_cambiado()

    def cambiar_bpm(self, delta: int):
        """Compatibilidad: cambia el tempo en pasos de 5 negras por minuto."""
        self.cambiar_factor_tempo(delta / max(self.tempo_partitura, 1.0))

    def cambiar_notacion(self, solfeo: bool):
        self.notacion_solfeo = bool(solfeo)
        self._ajuste_cambiado()

    def cambiar_la4(self, delta: float):
        from servicios.ajustes_service import LA4_MAX, LA4_MIN
        self.la4 = min(max(self.la4 + delta, LA4_MIN), LA4_MAX)
        self._ajuste_cambiado()
        self._actualizar_pie_inicio()

    def cambiar_afinacion(self, clave: str):
        self.afinacion_guitarra = clave
        self._posicion_anterior = None
        self._ajuste_cambiado()

    def cambiar_tolerancia(self, milisegundos: int):
        self.tolerancia_ms = int(milisegundos)
        self._ajuste_cambiado()

    def cambiar_pulsos(self, pulsos: int):
        self.pulsos_cuenta = int(pulsos)
        self._ajuste_cambiado()

    def cambiar_calibracion(self, al_empezar: bool):
        self.calibrar_al_iniciar = bool(al_empezar)
        self._ajuste_cambiado()

    def _actualizar_umbral_microfono_ui(self):
        if self.sensibilidad_manual:
            from servicios.ajustes_service import perfil_ruido_manual
            self.umbral_microfono_dbfs = float(
                perfil_ruido_manual(int(self.sensibilidad_microfono)).umbral_minimo_dbfs
            )
        elif self.ruido_calibrado is not None:
            self.umbral_microfono_dbfs = float(self.ruido_calibrado.umbral_minimo_dbfs)
        else:
            self.umbral_microfono_dbfs = -50.0

    def _actualizar_texto_sensibilidad(self):
        from servicios.ajustes_service import perfil_ruido_manual
        umbral = perfil_ruido_manual(int(self.sensibilidad_microfono)).umbral_minimo_dbfs
        self.texto_sensibilidad = f"Sensibilidad: {int(self.sensibilidad_microfono)} % ({umbral:.0f} dBFS)"
        self._actualizar_umbral_microfono_ui()

    def cambiar_sensibilidad_manual(self, activar: bool):
        self.sensibilidad_manual = bool(activar)
        self._actualizar_umbral_microfono_ui()
        self._guardar_ajustes()

    def ajustar_sensibilidad_microfono(self, valor):
        from servicios.ajustes_service import SENSIBILIDAD_MAX, SENSIBILIDAD_MIN, perfil_ruido_manual
        try:
            numero = int(round(float(valor)))
        except (TypeError, ValueError):
            return
        numero = max(SENSIBILIDAD_MIN, min(SENSIBILIDAD_MAX, numero))
        if numero != int(self.sensibilidad_microfono):
            self.sensibilidad_microfono = numero
        self._actualizar_texto_sensibilidad()
        self._guardar_ajustes()
        motor = getattr(self, "_motor_sensibilidad", None)
        if motor is not None:
            motor.analizador.configurar_ruido(perfil_ruido_manual(numero))

    def cambiar_vista_simple(self, simple: bool):
        """Alterna entre la vista estándar de pentagrama y la vista simplificada."""
        self.usar_vista_simple = bool(simple)
        self._guardar_ajustes()

    def alternar_vista_practica(self):
        """Cambia entre la vista de pentagrama y la vista simplificada durante la práctica."""
        self.cambiar_vista_simple(not self.usar_vista_simple)
        if self.root and self.root.current in ("interprete", "partitura_simple"):
            self.root.current = "partitura_simple" if self.usar_vista_simple else "interprete"

    def cambiar_escala_fuente(self, escala: float):
        """Cambia la escala del tamaño de fuente en toda la aplicación."""
        self.escala_fuente = float(escala)
        from kivy.metrics import Metrics
        Metrics.fontscale = self.escala_fuente
        from .widgets import dibujo
        dibujo._texturas.clear()
        self._guardar_ajustes()

    # =========================================================================
    #  Micrófono y calibración
    # =========================================================================

    def refrescar_dispositivo(self):
        from audio.captura import dispositivos_de_entrada
        try:
            dispositivos = dispositivos_de_entrada()
        except Exception:  # noqa: BLE001
            dispositivos = []
        self.microfono_disponible = bool(dispositivos)
        self._actualizar_pie_inicio(dispositivos=dispositivos)
        if not dispositivos:
            self.texto_dispositivo = "No se encontró ningún micrófono."
            return
        if self.dispositivo_entrada is None:
            nombre = next((d["nombre"] for d in dispositivos if d["predeterminado"]),
                          "predeterminado del sistema")
            self.texto_dispositivo = f"Micrófono predeterminado ({nombre})"
        else:
            datos = next((d for d in dispositivos if d["indice"] == self.dispositivo_entrada), None)
            self.texto_dispositivo = (f"{datos['nombre']} · {datos['frecuencia']:.0f} Hz" if datos
                                      else "El micrófono elegido ya no está conectado")

    def siguiente_dispositivo(self):
        from audio.captura import dispositivos_de_entrada
        tenia_monitor = self._captura_monitor_mic is not None
        if tenia_monitor:
            self.detener_monitor_microfono()
        indices = [None] + [d["indice"] for d in dispositivos_de_entrada()]
        posicion = indices.index(self.dispositivo_entrada) if self.dispositivo_entrada in indices else 0
        self.dispositivo_entrada = indices[(posicion + 1) % len(indices)]
        self.ruido_calibrado = None
        self.texto_calibracion = "Micrófono cambiado: vuelve a medir el ruido de fondo."
        self._actualizar_umbral_microfono_ui()
        self.refrescar_dispositivo()
        self._ajuste_cambiado()
        if tenia_monitor or (self.root is not None and self.root.current == "ajustes"):
            self.iniciar_monitor_microfono()

    def _crear_captura(self):
        if self.fabrica_captura is not None:
            return self.fabrica_captura()
        from kivy.utils import platform
        if platform == "android":
            from audio.captura import CapturaAndroid
            return CapturaAndroid(reloj=self.reloj)
        if platform == "ios":
            from audio.captura import CapturaIOS
            return CapturaIOS(reloj=self.reloj)
        from audio.captura import CapturaSounddevice
        return CapturaSounddevice(dispositivo=self.dispositivo_entrada, reloj=self.reloj)

    def iniciar_monitor_microfono(self):
        """Abre una lectura ligera de nivel `dBFS` mientras la pantalla Ajustes está visible."""
        self._actualizar_umbral_microfono_ui()
        if self._captura_monitor_mic is not None:
            return
        if self.controlador is not None and self.controlador.escuchando:
            return
        if self._motor_calibracion is not None or self._motor_sensibilidad is not None:
            return
        from kivy.utils import platform
        if platform == "android":
            try:
                from android.permissions import Permission, check_permission
                if not check_permission(Permission.RECORD_AUDIO):
                    return
            except Exception:  # noqa: BLE001
                pass
        try:
            captura = self._crear_captura()
            captura.cola.vaciar()
            captura.abrir()
        except Exception:  # noqa: BLE001 - sin micrófono físico el medidor queda en -60 dBFS
            self.nivel_microfono_dbfs = -60.0
            return
        self._captura_monitor_mic = captura
        self._evento_monitor_mic = Clock.schedule_interval(self._tick_monitor_microfono, 0.06)

    def detener_monitor_microfono(self):
        """Detiene inmediatamente la lectura `dBFS` al salir de Ajustes o al iniciar otra captura."""
        if getattr(self, "_evento_monitor_mic", None) is not None:
            self._evento_monitor_mic.cancel()
            self._evento_monitor_mic = None
        captura = getattr(self, "_captura_monitor_mic", None)
        self._captura_monitor_mic = None
        if captura is not None:
            try:
                captura.cerrar()
                captura.cola.vaciar()
            except Exception:  # noqa: BLE001
                pass
        self.nivel_microfono_dbfs = -60.0

    def _tick_monitor_microfono(self, _dt):
        captura = self._captura_monitor_mic
        if captura is None:
            return False
        if self.root is not None and self.root.current != "ajustes":
            self.detener_monitor_microfono()
            return False
        bloques = captura.cola.sacar_todos()
        if not bloques:
            self.nivel_microfono_dbfs = max(-60.0, self.nivel_microfono_dbfs * 0.85 + (-60.0) * 0.15)
            return True
        from audio.senal import nivel_dbfs
        medido = max(float(nivel_dbfs(b.muestras)) for b in bloques[-3:])
        medido = max(-60.0, min(0.0, medido))
        alfa = 0.50 if medido > self.nivel_microfono_dbfs else 0.22
        self.nivel_microfono_dbfs = self.nivel_microfono_dbfs + (medido - self.nivel_microfono_dbfs) * alfa
        return True

    def calibrar_ahora(self):
        if self.sensibilidad_manual:
            self._mensaje("Desactiva la sensibilidad manual para medir el ruido de fondo.")
            return
        if not self._asegurar_permiso_microfono(al_conceder=self.calibrar_ahora):
            return
        from audio.captura import MicrofonoNoDisponibleError
        from audio.escucha import MotorDeEscucha
        if self.controlador is not None and self.controlador.escuchando:
            self._mensaje("Detén la práctica para medir el ruido de fondo.")
            return
        if not self._guia_en_silencio(self.calibrar_ahora):  # el ruido de fondo no incluye la guía
            return
        self.detener_monitor_microfono()
        self._cancelar_calibracion()
        motor = MotorDeEscucha(self._perfil(), self.la4, captura=self._crear_captura(),
                               usar_hilo=self.usar_hilo_analisis)
        try:
            motor.iniciar()
        except MicrofonoNoDisponibleError as error:
            self.texto_calibracion = "No se pudo abrir el micrófono."
            self._mensaje(str(error))
            return
        motor.calibrar(1.0)
        self._motor_calibracion = motor
        self.texto_calibracion = "Midiendo… guarda silencio durante 1 s."
        self._evento_calibracion = Clock.schedule_interval(self._comprobar_calibracion, 0.1)

    def _comprobar_calibracion(self, dt):
        motor = self._motor_calibracion
        if motor is None:
            return False
        if motor.calibrando:
            return True
        self.ruido_calibrado = motor.ruido
        self._cancelar_calibracion()
        self._actualizar_umbral_microfono_ui()
        self.texto_calibracion = self._describir_ruido(self.ruido_calibrado)
        if self.root is not None and self.root.current == "ajustes":
            self.iniciar_monitor_microfono()
        return False

    def _cancelar_calibracion(self):
        if self._evento_calibracion is not None:
            self._evento_calibracion.cancel()
            self._evento_calibracion = None
        if self._motor_calibracion is not None:
            self._motor_calibracion.detener()
            self._motor_calibracion = None

    def _cerrar_prueba_sensibilidad(self):
        if self._evento_sensibilidad is not None:
            self._evento_sensibilidad.cancel()
            self._evento_sensibilidad = None
        if self._motor_sensibilidad is not None:
            self._motor_sensibilidad.detener()
            self._motor_sensibilidad = None
        self._cola_sensibilidad = None
        if self.root is not None and self.root.current == "ajustes":
            self.iniciar_monitor_microfono()

    def abrir_ajuste_sensibilidad(self):
        """Abre la ventana para ajustar sensibilidad (slider + campo numérico + prueba en vivo)."""
        if not self.sensibilidad_manual:
            self._mensaje("Activa primero la casilla de sensibilidad manual.")
            return
        if not self._asegurar_permiso_microfono(al_conceder=self.abrir_ajuste_sensibilidad):
            return
        if self.controlador is not None and self.controlador.escuchando:
            self._mensaje("Detén la práctica para ajustar la sensibilidad.")
            return
        if not self._guia_en_silencio(self.abrir_ajuste_sensibilidad):
            return
        import queue
        from audio.captura import MicrofonoNoDisponibleError
        from audio.escucha import MotorDeEscucha
        from servicios.ajustes_service import perfil_ruido_manual

        self.detener_monitor_microfono()
        self._cerrar_prueba_sensibilidad()
        self.detener_monitor_microfono()
        cola = queue.SimpleQueue()
        motor = MotorDeEscucha(
            self._perfil(), self.la4, perfil_ruido_manual(int(self.sensibilidad_microfono)),
            captura=self._crear_captura(), al_evento=cola.put,
            usar_hilo=self.usar_hilo_analisis,
        )
        try:
            motor.iniciar()
        except MicrofonoNoDisponibleError as error:
            self._mensaje(str(error))
            return
        self._motor_sensibilidad = motor
        self._cola_sensibilidad = cola

        from kivy.metrics import dp, sp
        from kivy.uix.boxlayout import BoxLayout
        from kivy.uix.slider import Slider
        from kivy.uix.textinput import TextInput
        from .componentes import Etiqueta, Superficie

        contenido = BoxLayout(orientation="vertical", spacing=dp(12), size_hint_y=None)
        contenido.bind(minimum_height=contenido.setter("height"))

        tarjeta_vivo = Superficie(
            orientation="vertical", padding=[dp(14), dp(12)], spacing=dp(4),
            size_hint_y=None, height=dp(82), fondo=tema.PRIMARIO_SUAVE, radio=dp(14),
        )
        lbl_nota = Etiqueta(
            text="Toca una nota para probar…", font_size=sp(tema.T_TITULO + 2),
            bold=True, color=tema.PRIMARIO_OSCURO,
        )
        lbl_detalle = Etiqueta(
            text=self.texto_sensibilidad,
            font_size=sp(tema.T_SECUNDARIO),
            color=tema.TINTA_SUAVE,
        )
        tarjeta_vivo.add_widget(lbl_nota)
        tarjeta_vivo.add_widget(lbl_detalle)
        contenido.add_widget(tarjeta_vivo)

        fila_controles = BoxLayout(spacing=dp(12), size_hint_y=None, height=dp(44))
        slider = Slider(
            min=0, max=100, step=1, value=int(self.sensibilidad_microfono),
            size_hint_x=0.72, cursor_size=(dp(22), dp(22)),
        )
        campo = TextInput(
            text=str(int(self.sensibilidad_microfono)),
            input_filter="int", multiline=False, halign="center",
            font_size=sp(tema.T_CUERPO + 2), size_hint_x=0.28,
            padding=[dp(8), dp(10), dp(8), dp(10)],
        )

        def al_slider(_inst, val):
            if self._sincronizando_sensibilidad:
                return
            self._sincronizando_sensibilidad = True
            try:
                entero = int(round(val))
                campo.text = str(entero)
                self.ajustar_sensibilidad_microfono(entero)
                lbl_detalle.text = self.texto_sensibilidad
            finally:
                self._sincronizando_sensibilidad = False

        def al_campo(_inst, texto):
            if self._sincronizando_sensibilidad or not texto:
                return
            self._sincronizando_sensibilidad = True
            try:
                self.ajustar_sensibilidad_microfono(texto)
                slider.value = int(self.sensibilidad_microfono)
                if campo.text != str(int(self.sensibilidad_microfono)):
                    campo.text = str(int(self.sensibilidad_microfono))
                lbl_detalle.text = self.texto_sensibilidad
            finally:
                self._sincronizando_sensibilidad = False

        slider.bind(value=al_slider)
        campo.bind(text=al_campo)
        fila_controles.add_widget(slider)
        fila_controles.add_widget(campo)
        contenido.add_widget(fila_controles)
        contenido.add_widget(
            Etiqueta(
                text="0 %: solo notas fuertes · 100 %: notas muy suaves",
                font_size=sp(tema.T_SECUNDARIO),
                color=tema.TINTA_SUAVE,
            )
        )

        def actualizar_vivo(_dt):
            if self._cola_sensibilidad is None:
                return False
            from nucleo.eventos import TipoEvento
            from servicios.notacion_service import nombre_para_mostrar
            ultimo = None
            while not self._cola_sensibilidad.empty():
                ultimo = self._cola_sensibilidad.get()
            if ultimo is None:
                return True
            if ultimo.tipo is TipoEvento.FIN:
                lbl_nota.text = "En silencio (toca una nota…)"
                lbl_nota.color = tema.TINTA_SUAVE
            elif ultimo.tipo is TipoEvento.SENAL_DEBIL:
                lbl_nota.text = f"Señal débil ({ultimo.nivel_dbfs:.0f} dBFS): por debajo del umbral"
                lbl_nota.color = tema.DESAFINADO
            elif ultimo.nombre:
                nombre = nombre_para_mostrar(ultimo.nombre, self.notacion_solfeo)
                lbl_nota.text = f"Nota detectada: {nombre} ({ultimo.nivel_dbfs:.0f} dBFS)"
                lbl_nota.color = tema.CORRECTO if ultimo.tipo is TipoEvento.NOTA else tema.DESAFINADO
            elif ultimo.tipo in (TipoEvento.BAJA_CONFIANZA, TipoEvento.INESTABLE):
                lbl_nota.text = f"Sonido sin nota clara ({ultimo.nivel_dbfs:.0f} dBFS)"
                lbl_nota.color = tema.TINTA_SUAVE
            return True

        self._evento_sensibilidad = Clock.schedule_interval(actualizar_vivo, 0.08)
        self._dialogo(
            "Ajustar sensibilidad",
            icono="tune-vertical",
            contenido=contenido,
            botones=(("Listo", "primario", None),),
            al_cerrar=self._cerrar_prueba_sensibilidad,
        )

    @staticmethod
    def _describir_ruido(ruido) -> str:
        if ruido is None:
            return "Sin medir: se usan niveles por defecto."
        texto = (f"Fondo: {ruido.nivel_fondo_dbfs:.0f} dBFS · nivel mínimo de una nota: "
                 f"{ruido.umbral_minimo_dbfs:.0f} dBFS")
        if ruido.tonos_estacionarios:
            tonos = ", ".join(f"{t.frecuencia_hz:.0f} Hz" for t in ruido.tonos_estacionarios)
            texto += f" · zumbido detectado: {tonos} (se ignora)"
        if ruido.nivel_fondo_dbfs > -40:
            texto += " · Hay mucho ruido: la detección puede fallar."
        return texto

    # =========================================================================
    #  Partituras
    # =========================================================================

    def subir_partitura(self):
        if self.mostrar_ayuda_importacion:
            from .dialogs import mostrar_ayuda_importacion
            mostrar_ayuda_importacion(self._al_confirmar_ayuda_importacion)
            return
        abrir_selector_de_archivo(self._partitura_seleccionada)

    def _al_confirmar_ayuda_importacion(self, no_volver_a_mostrar: bool):
        if no_volver_a_mostrar and self.mostrar_ayuda_importacion:
            self.mostrar_ayuda_importacion = False
            self._guardar_ajustes(inmediato=True)
        abrir_selector_de_archivo(self._partitura_seleccionada)

    def _partitura_seleccionada(self, ruta):
        if not ruta:
            return
        if omr_disponible() and es_archivo_omr(ruta):
            self._importar_con_omr(ruta)
            return
        if self._cargar_partitura(ruta, agregar=True):
            self.change_screen("ajustes_inicio")

    def _importar_con_omr(self, ruta: str) -> None:
        nombre_archivo = os.path.basename(ruta)
        dialogo_espera = self._dialogo(
            "Convirtiendo partitura",
            f"Procesando «{nombre_archivo}» con Audiveris...\nEsto puede tardar unos segundos.",
            icono="file-music-outline",
            botones=(("Segundo plano", "texto", None),),
        )

        def tarea():
            ruta_mxl = None
            error_msg = None
            try:
                ruta_mxl = convertir_a_musicxml(ruta)
            except ErrorOMR as error:
                error_msg = str(error)
            except Exception as error:  # noqa: BLE001 - un fallo de OMR no debe cerrar la app
                error_msg = f"Error inesperado al convertir la partitura: {error}"
            Clock.schedule_once(
                lambda _dt: self._finalizar_importacion_omr(ruta, dialogo_espera, ruta_mxl, error_msg),
                0,
            )

        threading.Thread(target=tarea, daemon=True).start()

    def _finalizar_importacion_omr(self, ruta_original: str, dialogo_espera, ruta_mxl, error_msg) -> None:
        if dialogo_espera is not None:
            try:
                dialogo_espera.dismiss()
            except Exception:  # noqa: BLE001
                pass
        if error_msg:
            self._error("No se pudo convertir el PDF/imagen", error_msg)
            return
        nombre_base = os.path.splitext(os.path.basename(ruta_original))[0]
        if self._cargar_partitura(ruta_mxl, nombre=nombre_base, agregar=True):
            self.change_screen("ajustes_inicio")

    def _mostrar_datos_partitura(self):
        """Datos de la partitura como chips en «Preparar la práctica»."""
        try:
            contenedor = self.root.get_screen("ajustes_inicio").ids.datos_partitura
        except Exception:  # noqa: BLE001 - sin interfaz (simulaciones)
            return
        from .componentes import Chip
        contenedor.clear_widgets()
        for icono, texto in getattr(self, "_datos_partitura", []):
            contenedor.add_widget(Chip(icono=icono, texto=texto))

    def _mostrar_selector_parte(self):
        """Opciones para elegir la parte activa en «Preparar la práctica»."""
        try:
            contenedor = self.root.get_screen("ajustes_inicio").ids.selector_parte
        except Exception:  # noqa: BLE001 - sin interfaz (simulaciones)
            return
        from .componentes import Opcion
        contenedor.clear_widgets()
        if not self.partitura_multiparte:
            return
        conteo_nombres: dict[str, int] = {}
        for item in self.partes_disponibles:
            nombre = item["nombre"]
            conteo_nombres[nombre] = conteo_nombres.get(nombre, 0) + 1
        vistos: dict[str, int] = {}
        for item in self.partes_disponibles:
            nombre = item["nombre"]
            if conteo_nombres[nombre] > 1:
                vistos[nombre] = vistos.get(nombre, 0) + 1
                etiqueta = f"{nombre} {vistos[nombre]}"
            else:
                etiqueta = nombre
            parte_id = item["id"]
            opcion = Opcion(
                texto=etiqueta,
                detalle=f"{item['notas']} notas",
                activa=(parte_id == self.parte_seleccionada_id),
            )
            opcion.bind(on_release=lambda _btn, pid=parte_id: self.seleccionar_parte(pid))
            contenedor.add_widget(opcion)

    def _cargar_partitura(self, ruta: str, nombre: str = None, agregar: bool = False,
                          registrar_analitica: bool = True) -> bool:
        from servicios.partitura_service import ataque_a_nota
        convencion = self._convenciones.get(ruta, "auto")
        try:
            partitura = cargar_partitura_estructurada(ruta, convencion_guitarra=convencion)
        except FileNotFoundError:
            self._error("Archivo no encontrado", f"No se encuentra el archivo: {ruta}")
            return False
        except ErrorPartitura as error:
            print(f"[Wynik] Error al leer {ruta}: {error}")
            self._error("No se pudo abrir la partitura", str(error))
            return False
        except Exception as error:  # noqa: BLE001 - un archivo no debe cerrar la app
            print(f"[Wynik] Error al leer {ruta}: {type(error).__name__}: {error}")
            self._error("No se pudo abrir la partitura",
                        "No se pudo abrir la partitura. Comprueba que es un archivo MusicXML válido.")
            return False
        partes_info = []
        for idx, p in enumerate(partitura.partes):
            linea_p = partitura.linea_de_practica(p.id)
            if linea_p:
                partes_info.append({
                    "id": p.id,
                    "nombre": p.nombre or f"Parte {idx + 1}",
                    "notas": len(linea_p),
                    "perfil": p.perfil or "",
                })
        if not partes_info:
            self._error("Partitura sin notas", "La partitura no contiene notas que practicar.")
            return False
        self.partitura = partitura
        self.partes_disponibles = partes_info
        self.partitura_multiparte = len(partes_info) > 1
        parte_preferida = self._partes_por_ruta.get(ruta)
        ids_validos = {item["id"] for item in partes_info}
        parte_inicial = parte_preferida if parte_preferida in ids_validos else partes_info[0]["id"]
        self.nombre_partitura = nombre or os.path.splitext(os.path.basename(ruta))[0]
        self.tempo_partitura = partitura.tempo.negras_por_minuto_en(0.0)
        self.avisos_partitura = "\n".join(partitura.avisos)
        if not self._aplicar_parte(parte_inicial, convencion=convencion):
            self._error("Partitura sin notas", "La partitura no contiene notas que practicar.")
            return False
        if agregar:
            self.historial_partituras = agregar_al_historial(
                self.historial_partituras, self.nombre_partitura, ruta)
        self._ruta_actual = ruta
        self._actualizar_ultima(ruta)
        self._refrescar_lista_partituras()
        if registrar_analitica:
            parte = partitura.parte(self.parte_seleccionada_id)
            linea = partitura.linea_de_practica(self.parte_seleccionada_id)
            compases = max((e.compas or 0) for e in parte.eventos) if parte.eventos else 0
            acordes = sum(1 for a in linea if a.es_acorde)
            self._analytics_funnel_id = generar_id_analitica("fnl")
            self._analytics_practice_id = None
            self._analytics_practice_started_at = None
            self._analytics_practice_completed = False
            formato = os.path.splitext(ruta)[1].lstrip(".").lower() or "desconocido"
            duracion_s = getattr(partitura, "duracion_s", None)
            registrar_evento(
                "partitura_cargada",
                {
                    "formato": formato,
                    "cantidad_notas": len(linea),
                    "cantidad_acordes": acordes,
                    "compases": compases,
                    "tempo_bpm": round(float(self.tempo_partitura), 2),
                    "duracion_partitura_s": round(float(duracion_s), 2) if duracion_s is not None else None,
                    "instrumento_detectado": parte.perfil,
                    "instrumento_activo": self.instrumento,
                    "origen": "archivo_nuevo" if agregar else "historial",
                },
                self._analytics_funnel_id,
            )
        return True

    def _aplicar_parte(self, parte_id: str, convencion: str = "auto") -> bool:
        """Activa una parte de `self.partitura` para práctica y guía de audio."""
        if self.partitura is None:
            return False
        try:
            parte = self.partitura.parte(parte_id)
        except KeyError:
            return False
        linea = self.partitura.linea_de_practica(parte_id)
        if not linea:
            return False
        from servicios.partitura_service import ataque_a_nota
        self.detener_escucha()
        self.detener_audio()
        if self.sonido_guia:
            try:
                self.sonido_guia.stop()
                self.sonido_guia.unload()
            except Exception:  # noqa: BLE001
                pass
        self.sonido_guia = None
        self.reproductor = None
        self._timbre_cargado = None
        self.posicion_audio_actual = 0
        self.tiempo_actual_str = "00:00"
        self.parte_seleccionada_id = parte.id
        self.notas_partitura = [ataque_a_nota(a) for a in linea]
        try:
            from nucleo.notacion import disponer
            self.disposicion_partitura = disponer(parte)
        except Exception as error:  # noqa: BLE001 - sin dibujo la práctica sigue funcionando
            import traceback
            print(f"[Wynik] No se pudo maquetar la partitura: {error}\n{traceback.format_exc()}")
            self.disposicion_partitura = None
        compases = max((e.compas or 0) for e in parte.eventos) if parte.eventos else 0
        acordes = sum(1 for a in linea if a.es_acorde)
        resumen = f"{len(linea)} notas · {compases} compases · ♩ = {self.tempo_partitura:.0f} · parte «{parte.nombre}»"
        if acordes:
            resumen += f" · {acordes} acordes"
        self.resumen_partitura = resumen
        datos = [("music-note-outline", f"{len(linea)} notas"), ("view-week-outline", f"{compases} compases"),
                 ("metronome", f"♩ = {self.tempo_partitura:.0f}"), ("account-music-outline", parte.nombre or "Parte 1")]
        if acordes:
            datos.append(("music-note-outline", f"{acordes} acordes"))
        self._datos_partitura = datos
        self._mostrar_datos_partitura()
        self._mostrar_selector_parte()
        from nucleo.musica import OrigenTransposicion
        self.convencion_guitarra = convencion
        self.convencion_elegible = (parte.perfil == "guitarra" and parte.transposicion.origen in
                                    (OrigenTransposicion.INDETERMINADA, OrigenTransposicion.CONFIGURADA))
        from nucleo.instrumentos import PERFILES
        perfil_parte = PERFILES.get(parte.perfil) if parte.perfil else None
        if perfil_parte is not None and not perfil_parte.experimental:
            self.instrumento = perfil_parte.clave
        self.controlador = None
        self._reiniciar_resultados()
        self._aplicar_estado("lista")
        self._actualizar_textos_configuracion()
        self._actualizar_info_audio()
        self._mostrar_nota(0)
        return True

    def seleccionar_parte(self, parte_id: str) -> bool:
        """Cambia la parte activa de la partitura actual y reinicia la guía de audio."""
        if self.partitura is None or not parte_id or parte_id == self.parte_seleccionada_id:
            return False
        if not self._aplicar_parte(parte_id, convencion=self.convencion_guitarra):
            return False
        ruta = getattr(self, "_ruta_actual", None)
        if ruta:
            self._partes_por_ruta[ruta] = parte_id
        return True

    def cambiar_convencion_guitarra(self, convencion: str):
        """Elección del usuario para una guitarra sin <transpose> ni clave de octava: «sonora»
        (las notas suenan como están escritas) o «escrita_octava_alta» (suenan una octava más
        grave, lo habitual). Se vuelve a leer la partitura con esa convención. Solo se recuerda
        mientras la aplicación está abierta."""
        ruta = getattr(self, "_ruta_actual", None)
        if not ruta or convencion not in ("sonora", "escrita_octava_alta"):
            return
        self._convenciones[ruta] = convencion
        self._cargar_partitura(ruta, nombre=self.nombre_partitura, registrar_analitica=False)

    def _actualizar_ultima(self, ruta: str = None):
        if ruta is None and self.historial_partituras:
            ruta = self.historial_partituras[-1].get("ruta")
        if ruta:
            nombre = next((e["nombre"] for e in self.historial_partituras if e.get("ruta") == ruta),
                          os.path.splitext(os.path.basename(ruta))[0])
            self.ultima_partitura = nombre
            self._ultima_ruta = ruta
        self._actualizar_textos_inicio()

    def _actualizar_pie_inicio(self, dispositivos=None):
        if dispositivos is None:
            try:
                from audio.captura import dispositivos_de_entrada
                dispositivos = dispositivos_de_entrada()
            except Exception:  # noqa: BLE001
                dispositivos = []
        self.microfono_disponible = bool(dispositivos)
        estado_mic = "Micrófono listo" if self.microfono_disponible else "Sin micrófono detectado"
        self.texto_pie_inicio = f"{estado_mic} · La4 {self.la4:g} Hz"

    def _actualizar_textos_inicio(self):
        n = len(self.historial_partituras)
        self.texto_biblioteca = ("Ninguna todavía" if n == 0 else
                                 "1 partitura" if n == 1 else f"{n} partituras")
        palabra = "partitura" if n == 1 else "partituras"
        self.texto_pie_biblioteca = f"{n} {palabra} · Almacenamiento local"
        try:
            grupos = {g["partitura"]: g for g in resumen_por_partitura(cargar_progreso())}
        except Exception:  # noqa: BLE001 - el progreso es informativo
            grupos = {}
        ultima = grupos.get(self.ultima_partitura)
        partes = [self.nombre_instrumento]
        if ultima:
            partes.append(f"mejor {round(100 * ultima['mejor'])} %")
            partes.append("1 sesión" if ultima["sesiones"] == 1 else f"{ultima['sesiones']} sesiones")
        else:
            partes.append("sin practicar todavía")
        self.texto_ultima = " · ".join(partes)

    def refrescar_inicio(self):
        """Textos del inicio (al entrar en él)."""
        self._actualizar_textos_inicio()
        self._actualizar_pie_inicio()
        try:
            sesiones = cargar_progreso()
        except Exception:  # noqa: BLE001
            sesiones = []
        if sesiones:
            media = sum(s.get("precision", 0) for s in sesiones) / len(sesiones)
            n_ses = len(sesiones)
            palabra_ses = "sesión" if n_ses == 1 else "sesiones"
            self.texto_progreso_inicio = f"Media {media * 100:.0f} % · {n_ses} {palabra_ses}"
        else:
            self.texto_progreso_inicio = "Sin sesiones todavía"

    def practicar_ultima(self):
        ruta = getattr(self, "_ultima_ruta", None)
        if ruta:
            self._elegir_partitura_del_historial(ruta, self.ultima_partitura)

    def filtrar_partituras_texto(self, texto: str):
        nuevo = texto or ""
        if nuevo == self.busqueda_partituras:
            return
        self.busqueda_partituras = nuevo
        self._refrescar_lista_partituras(animar=False)

    def limpiar_busqueda_partituras(self):
        self.busqueda_partituras = ""
        try:
            campo = self.root.get_screen("elegir_partitura").ids.get("campo_busqueda_partituras")
            if campo is not None and campo.text:
                campo.text = ""
        except Exception:  # noqa: BLE001
            pass
        self._refrescar_lista_partituras(animar=False)

    def cambiar_filtro_biblioteca(self, filtro: str):
        if filtro not in ("todas", "guitarra", "piano") or filtro == self.filtro_instrumento_biblioteca:
            return
        self.filtro_instrumento_biblioteca = filtro
        self._refrescar_lista_partituras(animar=True)

    def cambiar_orden_biblioteca(self, orden: str):
        etiquetas = {
            "recientes": "Ordenar: Recientes ▾",
            "precision": "Ordenar: Precisión ▾",
            "nombre": "Ordenar: Nombre ▾",
        }
        if orden not in etiquetas:
            return
        self.orden_biblioteca = orden
        self.texto_orden_biblioteca = etiquetas[orden]
        self._refrescar_lista_partituras(animar=True)

    def abrir_menu_orden_biblioteca(self, boton=None):
        opciones = (
            ("recientes", "Recientes"),
            ("precision", "Precisión"),
            ("nombre", "Nombre"),
        )
        if boton is None:
            orden_actual = self.orden_biblioteca
            claves = [c for c, _ in opciones]
            siguiente = claves[(claves.index(orden_actual) + 1) % len(claves)]
            self.cambiar_orden_biblioteca(siguiente)
            return

        from kivy.metrics import dp
        from kivy.uix.dropdown import DropDown
        from .componentes import Boton, Superficie

        if self._dropdown_orden_biblioteca is not None:
            try:
                self._dropdown_orden_biblioteca.dismiss()
            except Exception:  # noqa: BLE001
                pass
        desplegable = DropDown(auto_width=False, width=max(dp(176), boton.width))
        panel = Superficie(
            orientation="vertical",
            padding=dp(6),
            spacing=dp(4),
            size_hint_y=None,
            radio=dp(16),
            sombra=True,
        )
        panel.bind(minimum_height=panel.setter("height"))
        for clave, rotulo in opciones:
            es_activo = clave == self.orden_biblioteca
            item = Boton(
                texto=f"✓  {rotulo}" if es_activo else rotulo,
                variante="primario" if es_activo else "secundario",
                font_name=tema.FUENTE_TEXTO,
                bold=es_activo,
                radio=dp(12),
            )
            item.height = dp(40)
            item.bind(
                on_release=lambda _btn, c=clave: (
                    desplegable.dismiss(),
                    self.cambiar_orden_biblioteca(c),
                )
            )
            panel.add_widget(item)
        desplegable.add_widget(panel)
        self._dropdown_orden_biblioteca = desplegable
        desplegable.open(boton)

    @staticmethod
    def _formatear_ultima_practica(fecha_iso: str) -> str:
        if not fecha_iso:
            return "Sin practicar"
        try:
            dt = datetime.datetime.fromisoformat(fecha_iso)
            fecha_sesion = dt.astimezone().date() if dt.tzinfo else dt.date()
            hoy = datetime.datetime.now().astimezone().date()
            dias = (hoy - fecha_sesion).days
        except ValueError:
            return "Sin practicar"
        if dias <= 0:
            return "Última práctica: hoy"
        if dias == 1:
            return "Última práctica: ayer"
        return f"Última práctica: hace {dias} días"

    def _metadatos_biblioteca(self, ruta: str, inst_sesion: str | None = None) -> dict:
        inst_respaldo = inst_sesion if inst_sesion in ("guitarra", "piano") else "partitura"
        if not ruta or not os.path.exists(ruta):
            return {
                "existe": False,
                "instrumento": inst_respaldo,
                "metadatos": "Archivo no encontrado",
                "notas": 0,
            }
        cache = getattr(self, "_cache_metadatos_partitura", None)
        if cache is None:
            cache = {}
            self._cache_metadatos_partitura = cache
        try:
            mtime = os.path.getmtime(ruta)
        except OSError:
            mtime = 0.0
        clave = (ruta, mtime)
        datos_archivo = cache.get(clave)
        if datos_archivo is None:
            try:
                partitura = cargar_partitura_estructurada(ruta)
                parte_elegida = None
                linea_elegida = []
                preferida = self._partes_por_ruta.get(ruta)
                for p in partitura.partes:
                    linea = partitura.linea_de_practica(p.id)
                    if linea and (parte_elegida is None or p.id == preferida):
                        parte_elegida = p
                        linea_elegida = linea
                        if p.id == preferida:
                            break
                if parte_elegida is not None:
                    compas = (
                        f"{parte_elegida.compases[0].numerador}/{parte_elegida.compases[0].denominador}"
                        if parte_elegida.compases
                        else "4/4"
                    )
                    bpm = max(1, int(round(float(partitura.tempo.negras_por_minuto_en(0.0)))))
                    perfil = parte_elegida.perfil if parte_elegida.perfil in ("guitarra", "piano") else ""
                    datos_archivo = {
                        "ok": True,
                        "perfil": perfil,
                        "compas": compas,
                        "bpm": bpm,
                        "notas": len(linea_elegida),
                    }
                else:
                    datos_archivo = {"ok": False, "notas": 0}
            except Exception:  # noqa: BLE001
                datos_archivo = {"ok": False, "notas": 0}
            cache[clave] = datos_archivo

        if not datos_archivo.get("ok"):
            return {
                "existe": True,
                "instrumento": inst_respaldo,
                "metadatos": detalle_de_entrada(ruta, None),
                "notas": 0,
            }
        inst = datos_archivo["perfil"] or inst_respaldo
        etiqueta_inst = {"guitarra": "Guitarra", "piano": "Piano"}.get(inst, "Partitura")
        n_notas = int(datos_archivo["notas"])
        palabra_notas = "nota" if n_notas == 1 else "notas"
        metadatos = (
            f"{etiqueta_inst} · {datos_archivo['compas']} · "
            f"{datos_archivo['bpm']} BPM · {n_notas} {palabra_notas}"
        )
        return {
            "existe": True,
            "instrumento": inst,
            "metadatos": metadatos,
            "notas": n_notas,
        }

    def _refrescar_lista_partituras(self, animar: bool = True):
        try:
            lista_widget = self.root.get_screen("elegir_partitura").ids.song_list
        except Exception:  # noqa: BLE001 - sin interfaz (simulaciones)
            return
        from kivy.animation import Animation
        from kivy.factory import Factory
        lista_widget.clear_widgets()
        self._actualizar_textos_inicio()
        if not self.historial_partituras:
            self.biblioteca_filtrada_vacia = False
            return   # el estado vacío lo muestra wynik.kv
        try:
            sesiones = cargar_progreso()
            progreso = {g["partitura"]: g for g in resumen_por_partitura(sesiones)}
            instrumentos = {s.get("partitura"): s.get("instrumento") for s in sesiones}
        except Exception:  # noqa: BLE001 - el progreso es informativo
            progreso, instrumentos = {}, {}

        termino = unicodedata.normalize("NFKD", self.busqueda_partituras.strip()).casefold()
        filtro_inst = self.filtro_instrumento_biblioteca

        elementos = []
        total_hist = len(self.historial_partituras)
        for idx_hist, entrada in enumerate(self.historial_partituras):
            nombre = entrada["nombre"]
            ruta = entrada["ruta"]
            info_prog = progreso.get(nombre)
            meta = self._metadatos_biblioteca(ruta, instrumentos.get(nombre))
            if filtro_inst in ("guitarra", "piano") and meta["instrumento"] != filtro_inst:
                continue
            if termino:
                texto_buscable = unicodedata.normalize(
                    "NFKD", f"{nombre} {meta['metadatos']}"
                ).casefold()
                if termino not in texto_buscable:
                    continue
            tiene_prog = bool(info_prog and info_prog.get("sesiones"))
            mejor_prec = float(info_prog.get("mejor", 0.0)) if tiene_prog else 0.0
            fecha_iso = str(info_prog.get("fecha", "")) if tiene_prog else ""
            elementos.append({
                "orden_reciente": idx_hist,
                "fecha_iso": fecha_iso,
                "nombre": nombre,
                "ruta": ruta,
                "meta": meta,
                "tiene_progreso": tiene_prog,
                "precision": mejor_prec,
                "texto_ultima": self._formatear_ultima_practica(fecha_iso) if tiene_prog else "Sin practicar",
            })

        if self.orden_biblioteca == "precision":
            elementos.sort(
                key=lambda e: (
                    1 if e["tiene_progreso"] else 0,
                    e["precision"],
                    e["orden_reciente"],
                ),
                reverse=True,
            )
        elif self.orden_biblioteca == "nombre":
            elementos.sort(
                key=lambda e: unicodedata.normalize("NFKD", e["nombre"]).casefold()
            )
        else:
            # Recientes: prioriza la última práctica más reciente y, a igualdad o sin practicar,
            # conserva arriba las partituras recién importadas.
            elementos.sort(
                key=lambda e: (
                    1 if e["fecha_iso"] else 0,
                    e["fecha_iso"],
                    e["orden_reciente"] / max(1, total_hist),
                ),
                reverse=True,
            )

        self.biblioteca_filtrada_vacia = len(elementos) == 0
        clase_tarjeta = (
            Factory.TarjetaPartituraAero
            if hasattr(Factory, "TarjetaPartituraAero")
            else Factory.FilaPartitura
        )
        for idx, item in enumerate(elementos):
            meta = item["meta"]
            kwargs = {
                "titulo": item["nombre"],
                "existe": meta["existe"],
                "detalle": meta["metadatos"],
                "instrumento": meta["instrumento"],
            }
            if clase_tarjeta is not Factory.FilaPartitura:
                kwargs.update({
                    "tiene_progreso": item["tiene_progreso"],
                    "precision": item["precision"],
                    "texto_ultima_practica": item["texto_ultima"],
                    "al_borrar": lambda ruta=item["ruta"], nombre=item["nombre"]: (
                        self.confirmar_eliminar_partitura(ruta, nombre)
                    ),
                })
            fila = clase_tarjeta(**kwargs)
            fila.bind(
                on_release=lambda _fila, ruta=item["ruta"], nombre=item["nombre"]: (
                    self._elegir_partitura_del_historial(ruta, nombre)
                )
            )
            if clase_tarjeta is Factory.FilaPartitura:
                fila.bind(
                    on_borrar=lambda _fila, ruta=item["ruta"], nombre=item["nombre"]: (
                        self.confirmar_eliminar_partitura(ruta, nombre)
                    )
                )
            if animar and idx < 8:
                fila.opacity = 0.0
                Clock.schedule_once(
                    lambda _dt, w=fila: Animation(
                        opacity=1.0, d=tema.DURACION_LISTA, t="out_cubic"
                    ).start(w),
                    0.05 * idx,
                )
            lista_widget.add_widget(fila)

    def confirmar_eliminar_partitura(self, ruta: str, nombre: str):
        from servicios.historial_service import eliminar_del_historial
        from vistas.dialogs import mostrar_dialogo

        nombre_mostrar = nombre or os.path.splitext(os.path.basename(ruta))[0]
        mensaje = f"¿Deseas eliminar «{nombre_mostrar}» de tu lista de partituras?"

        def accion_eliminar():
            self.historial_partituras = eliminar_del_historial(
                self.historial_partituras, ruta, borrar_archivo_fisico=True
            )
            if getattr(self, "_ruta_actual", None) == ruta:
                self._ruta_actual = None
            if getattr(self, "_ultima_ruta", None) == ruta:
                self._ultima_ruta = None
                self.ultima_partitura = ""
            self._refrescar_lista_partituras()

        mostrar_dialogo(
            titulo="Eliminar partitura",
            mensaje=mensaje,
            icono="trash-can-outline",
            color_icono=tema.ERROR,
            botones=(
                ("Cancelar", "texto", None),
                ("Eliminar", "primario", accion_eliminar),
            ),
        )

    def _elegir_partitura_del_historial(self, ruta: str, nombre: str):
        if not os.path.exists(ruta):
            self._error("Archivo no encontrado", f"El archivo ya no está en esta ubicación: {ruta}")
            return
        if self._cargar_partitura(ruta, nombre=nombre):
            self.change_screen("ajustes_inicio")

    # =========================================================================
    #  Guía de audio (nunca suena mientras se escucha)
    # =========================================================================

    def _ruta_guia(self) -> str:
        from servicios.almacenamiento import ruta_cache
        return ruta_cache("temp_guia.wav")

    def _timbre_guia(self) -> str:
        return self.instrumento if self.instrumento in ("piano", "guitarra") else "seno"

    def preparar_audio_guia(self):
        """Sintetiza la referencia (con el timbre del instrumento elegido) y la carga."""
        if self.reproduciendo_audio:
            self._guia_detenida_en = self.reloj()
        if self.reproductor is not None:
            self.reproductor.detener()
        if self.sonido_guia:
            self.sonido_guia.stop()
            self.sonido_guia.unload()
        self.sonido_guia = None
        self.reproductor = None
        self._cancelar_progreso_audio()
        self.reproduciendo_audio = False
        self.audio_pausado = False
        self.posicion_audio_actual = 0
        self.tiempo_actual_str = "00:00"
        if not self.notas_partitura:
            self._actualizar_info_audio()
            return
        timbre = self._timbre_guia()
        if all(n.get("inicio_s") is not None for n in self.notas_partitura):
            total = self.partitura.duracion_s if self.partitura is not None else None
            ruta_wav = generar_guia(self.notas_partitura, self._ruta_guia(),
                                    factor_tempo=self.factor_tempo, duracion_total_s=total,
                                    timbre=timbre, saltar_silencio_inicial=True)
        else:
            ruta_wav = generar_audio_guia(self.notas_partitura, self.bpm * self.factor_tempo,
                                          self._ruta_guia(), timbre=timbre,
                                          saltar_silencio_inicial=True)
        self._timbre_cargado = timbre
        if ruta_wav and os.path.exists(ruta_wav):
            self.sonido_guia = SoundLoader.load(ruta_wav)
            if self.sonido_guia:
                self.sonido_guia.volume = self.volumen_audio
                self.reproductor = ReproductorGuia(self.sonido_guia, duracion_wav(ruta_wav),
                                                   reloj=self.reloj, al_terminar=self._guia_terminada)
                self.duracion_audio_total = self.reproductor.duracion_s
                self.duracion_total_str = formatear_tiempo(self.duracion_audio_total)
            else:
                self.duracion_audio_total = 0
                self.duracion_total_str = "--:--"
                print("[Wynik] La guía de audio no se pudo cargar (¿hay salida de audio?).")
        self.audio_busqueda = bool(self.reproductor and self.reproductor.admite_busqueda)
        self.audio_pausa = bool(self.reproductor and self.reproductor.admite_pausa)
        self._actualizar_info_audio()

    def _actualizar_info_audio(self):
        """Texto del reproductor: timbre y duración (la del audio cargado o, antes de
        generarlo, la de la partitura al tempo elegido)."""
        nombres = {"piano": "Sonido de piano", "guitarra": "Sonido de guitarra"}
        texto = nombres.get(self._timbre_guia(), "Tono puro")
        if self.reproductor is None and self.notas_partitura and not self.reproduciendo_audio:
            inicio_min = min((n.get("inicio_s") or 0) for n in self.notas_partitura)
            fin = max((n.get("inicio_s") or 0) + (n.get("duracion_s") or 0) for n in self.notas_partitura)
            total = self.partitura.duracion_s if self.partitura is not None else fin
            duracion_neta = max(0.0, max(total, fin) - inicio_min)
            self.duracion_audio_total = duracion_neta / max(self.factor_tempo, 0.01)
            self.duracion_total_str = formatear_tiempo(self.duracion_audio_total)
        if self.notas_partitura:
            texto += f" · {self.duracion_total_str}"
        if self.reproductor is None and getattr(self, "_timbre_cargado", None) is not None:
            texto += " · no se pudo cargar el audio"
        self.texto_audio_info = texto

    def _cancelar_espera_guia(self):
        if self._evento_espera_guia is not None:
            self._evento_espera_guia.cancel()
            self._evento_espera_guia = None
            self._aplicar_estado(self.estado_practica)

    def _guia_en_silencio(self, reintentar) -> bool:
        """Regla única entre la guía de audio y el micrófono (C10): no se abre el micrófono, ni
        se calibra el ruido, mientras la guía suene ni durante `GUARDA_COLA_GUIA_S` después de
        detenerla. True: se puede abrir ya. False: no todavía; si es solo cuestión de esperar,
        `reintentar()` se llama sola cuando pase la guarda; si la guía no se detuvo, se avisa y
        no se reintenta (no se arriesgan falsos aciertos)."""
        self._cancelar_espera_guia()
        ahora = self.reloj()
        if self.reproduciendo_audio:
            self.detener_audio()
            sonido = self.sonido_guia
            if sonido is not None and getattr(sonido, "state", "stop") == "play":
                self._mensaje("No se pudo detener la guía de audio, así que no se empieza a escuchar. "
                              "Vuelve a intentarlo.")
                return False
        if self._guia_detenida_en is None:
            return True
        restante = GUARDA_COLA_GUIA_S - (ahora - self._guia_detenida_en)
        if restante > 0:
            self.texto_estado = "Esperando a que termine el sonido de la guía…"
            self._evento_espera_guia = Clock.schedule_once(lambda dt: self._reintentar_tras_guia(reintentar),
                                                           restante)
            return False
        self._guia_detenida_en = None
        return True

    def _reintentar_tras_guia(self, reintentar):
        self._evento_espera_guia = None
        reintentar()

    def toggle_reproduccion_audio(self):
        """Reproduce la referencia; si ya suena, la pausa (si el reproductor lo admite de
        verdad) o la detiene."""
        self._cancelar_espera_guia()  # si había un inicio esperando, la guía tiene preferencia
        if self.controlador is not None and self.estado_practica in ("calibrando", "cuenta", "escuchando"):
            # Requisito: la guía no suena mientras Wynik escucha. Reproducirla detiene la escucha.
            self.detener_escucha()
            self.texto_estado = "Escucha detenida para reproducir la guía."
        if not self.sonido_guia or getattr(self, "_timbre_cargado", None) != self._timbre_guia():
            self.preparar_audio_guia()
        if self.reproductor is None:
            self._error("No se puede reproducir la referencia",
                        "No se pudo preparar el audio de referencia (¿hay salida de audio?). "
                        "La práctica funciona igual sin él.")
            return
        if self.reproduciendo_audio:
            self._guia_detenida_en = self.reloj()  # la cola del altavoz y la sala sigue un rato
            self.reproductor.pausar()
            self._sincronizar_audio()
            if not self.audio_pausado:
                self._reiniciar_posicion_audio()
            self._cancelar_progreso_audio()
        else:
            self.reproductor.reproducir()
            self._sincronizar_audio()
            if self._evento_actualizar_progreso is None:
                self._evento_actualizar_progreso = Clock.schedule_interval(self._actualizar_progreso_ui, 0.2)

    def _sincronizar_audio(self):
        """Propiedades de la interfaz a partir del estado real del reproductor."""
        reproductor = self.reproductor
        self.reproduciendo_audio = bool(reproductor and reproductor.sonando)
        self.audio_pausado = bool(reproductor and reproductor.estado == "pausado")
        if reproductor is not None:
            self.posicion_audio_actual = reproductor.posicion()
            self.tiempo_actual_str = formatear_tiempo(self.posicion_audio_actual)

    def _reiniciar_posicion_audio(self):
        self.posicion_audio_actual = 0
        self.tiempo_actual_str = "00:00"

    def _cancelar_progreso_audio(self):
        if self._evento_actualizar_progreso:
            self._evento_actualizar_progreso.cancel()
            self._evento_actualizar_progreso = None

    def _guia_terminada(self):
        """El audio de referencia llegó al final solo."""
        self._guia_detenida_en = self.reloj()
        self.reproduciendo_audio = False
        self.audio_pausado = False
        self._reiniciar_posicion_audio()
        self._cancelar_progreso_audio()

    def detener_audio(self):
        if self.reproduciendo_audio:
            self._guia_detenida_en = self.reloj()  # la cola del altavoz y la sala sigue un rato
        self._detener_pista_simultanea()
        if self.reproductor is not None:
            self.reproductor.detener()
        elif self.sonido_guia:
            self.sonido_guia.stop()
        self.reproduciendo_audio = False
        self.audio_pausado = False
        self._reiniciar_posicion_audio()
        self._cancelar_progreso_audio()

    def adelantar_retroceder_audio(self, segundos: float):
        if self.reproductor is not None and self.reproductor.admite_busqueda:
            self.cambiar_posicion_audio(self.reproductor.posicion() + segundos)

    def cambiar_posicion_audio(self, nuevo_tiempo: float):
        """Solo con un reproductor que busca de verdad; si no, no hace nada (y la barra de la
        interfaz no se puede arrastrar)."""
        if self.reproductor is not None and self.reproductor.buscar(nuevo_tiempo):
            self._sincronizar_audio()

    def ajustar_volumen(self, valor: float):
        self.volumen_audio = max(0.0, min(1.0, float(valor)))
        if self.sonido_guia:
            self.sonido_guia.volume = self.volumen_audio
        self._guardar_ajustes()

    def _actualizar_progreso_ui(self, dt):
        reproductor = self.reproductor
        if reproductor is None:
            self._cancelar_progreso_audio()
            return
        if reproductor.actualizar():      # terminó solo: _guia_terminada ya lo reflejó
            return
        if reproductor.sonando:
            self._sincronizar_audio()

    # =========================================================================
    #  Práctica
    # =========================================================================

    def preparar_practica(self):
        """Botón «Ir a practicar» de la pantalla de preparación.

        La pantalla de práctica a usar depende del ajuste `vista_simple` en
        `ajustes_wynik.json`:
        - `true` → PartituraSimpleScreen (vista alternativa simplificada)
        - `false` (o ausente) → InterpreteScreen (vista por defecto con pentagrama completo)
        """
        if not self.notas_partitura:
            self._mensaje("Primero elige una partitura.")
            return
        self.iniciar_interpretacion()
        if self.usar_vista_simple:
            self.root.current = "partitura_simple"
        else:
            self.root.current = "interprete"

    def iniciar_interpretacion(self):
        """Deja la práctica preparada (sin escuchar todavía) y genera la guía de audio."""
        self.detener_escucha()
        self.controlador = None
        self._reiniciar_resultados()
        self.preparar_audio_guia()
        self._mostrar_nota(0)
        self._aplicar_estado("lista")

    def _opciones(self):
        from nucleo.sesion import ModoPractica
        from servicios.practica_service import OpcionesPractica
        modo = ModoPractica.SEGUIR_TEMPO if self.seguir_de_largo else ModoPractica.ESPERAR_NOTA
        tempo = self.tempo_partitura * self.factor_tempo
        return OpcionesPractica(
            perfil=self._perfil(), la4=float(self.la4), modo=modo,
            factor_tempo=float(self.factor_tempo), tolerancia_s=self.tolerancia_ms / 1000.0,
            bpm_por_defecto=float(self.bpm), calibrar=bool(self.calibrar_al_iniciar),
            pulsos_cuenta=int(self.pulsos_cuenta),
            segundos_por_pulso=min(max(60.0 / max(tempo, 1.0), 0.3), 1.2),
            dispositivo=self.dispositivo_entrada,
            evaluar_acordes=bool(self.evaluar_acordes),
            sensibilidad_manual=bool(self.sensibilidad_manual),
            sensibilidad_microfono=int(self.sensibilidad_microfono))

    def cambiar_evaluar_acordes(self, activar: bool):
        self.evaluar_acordes = bool(activar)
        self._guardar_ajustes()
        if self.notas_partitura:
            self._mostrar_nota(self.indice_actual)

    # ------------------------------------------------------------------ metrónomo y pista (sounddevice)
    def _obtener_mezclador(self):
        mezclador = getattr(self, "_mezclador_salida", None)
        if mezclador is None:
            from audio.salida import MezcladorSalida
            mezclador = MezcladorSalida()
            self._mezclador_salida = mezclador
        return mezclador

    def _cargar_pista_en_mezclador(self) -> bool:
        """Sintetiza la guía en memoria (`numpy` de `audio.guia`) y la carga en `MezcladorSalida`."""
        if not self.notas_partitura:
            return False
        timbre = self._timbre_guia()
        clave = (
            getattr(self, "nombre_partitura", ""),
            len(self.notas_partitura),
            round(float(self.factor_tempo or 1.0), 3),
            timbre,
            getattr(self, "convencion_guitarra", "auto"),
        )
        mezclador = self._obtener_mezclador()
        if getattr(self, "_clave_pista_mezclador", None) == clave and mezclador.duracion_pista_s > 0:
            return True
        try:
            from audio.guia import FRECUENCIA_GUIA, sintetizar, sonidos_de_notas
            factor = max(0.25, float(self.factor_tempo or 1.0))
            guia = sintetizar(
                sonidos_de_notas(self.notas_partitura, factor_tempo=factor),
                FRECUENCIA_GUIA,
                timbre=timbre,
                saltar_silencio_inicial=False,
            )
            if len(guia.muestras) == 0:
                return False
            mezclador.cargar_pista(guia.muestras, guia.frecuencia_muestreo)
            self._clave_pista_mezclador = clave
            return True
        except Exception:
            return False

    def toggle_metronomo(self):
        self.metronomo_activo = not self.metronomo_activo
        if self.metronomo_activo and self.estado_practica == "escuchando":
            self._iniciar_metronomo()
        else:
            self._detener_metronomo()

    def toggle_pista_en_practica(self):
        self.pista_en_practica = not self.pista_en_practica
        if self.estado_practica == "escuchando":
            if self.pista_en_practica and self.volumen_pista > 0.01:
                self._iniciar_pista_simultanea()
            else:
                self._detener_pista_simultanea()

    def cambiar_volumen_pista(self, valor: float):
        v = max(0.0, min(1.0, float(valor)))
        self.volumen_pista = round(v, 2)
        self.volumen_audio = self.volumen_pista
        mezclador = getattr(self, "_mezclador_salida", None)
        if mezclador is not None:
            mezclador.establecer_volumen_pista(self.volumen_pista)
            if self.volumen_pista <= 0.01 and mezclador.pista_sonando and self.estado_practica == "escuchando":
                mezclador.pausar_pista()
            elif (
                self.volumen_pista > 0.01
                and self.pista_en_practica
                and self.estado_practica == "escuchando"
                and not mezclador.pista_sonando
            ):
                self._iniciar_pista_simultanea()
        reproductor = getattr(self, "reproductor", None)
        if reproductor is not None:
            reproductor.establecer_volumen(self.volumen_pista)

    def _iniciar_pista_simultanea(self):
        if not self.pista_en_practica or self.volumen_pista <= 0.01:
            return
        if not self._cargar_pista_en_mezclador():
            return
        mezclador = self._obtener_mezclador()
        desde_s = self._tiempo_actual_cascada()
        mezclador.reproducir_pista(desde_s=desde_s, volumen=self.volumen_pista)

    def _detener_pista_simultanea(self):
        mezclador = getattr(self, "_mezclador_salida", None)
        if mezclador is not None:
            mezclador.detener_pista()

    def _pulsos_por_compas(self) -> int:
        compas = str(getattr(self, "compas_partitura", "") or "4/4")
        try:
            num = int(compas.split("/")[0].strip())
            return max(1, min(12, num))
        except Exception:
            return 4

    def _iniciar_metronomo(self):
        self._detener_metronomo()
        if not self.metronomo_activo:
            return
        bpm_base = float(getattr(self, "tempo_partitura", 0) or 100.0)
        bpm_ef = max(30.0, min(240.0, bpm_base * float(self.factor_tempo or 1.0)))
        mezclador = self._obtener_mezclador()
        self._metro_visual_seq = 0
        mezclador.iniciar_metronomo(bpm_ef, pulsos_compas=self._pulsos_por_compas(), volumen=0.88)
        self._evento_metronomo = Clock.schedule_interval(self._poll_pulso_metronomo, 1.0 / 25.0)

    def _detener_metronomo(self):
        ev = getattr(self, "_evento_metronomo", None)
        if ev is not None:
            ev.cancel()
            self._evento_metronomo = None
        mezclador = getattr(self, "_mezclador_salida", None)
        if mezclador is not None:
            mezclador.detener_metronomo()
        self.pulso_metronomo_visual = 0.0

    def _poll_pulso_metronomo(self, _dt):
        if not self.metronomo_activo or self.estado_practica != "escuchando":
            self._detener_metronomo()
            return False
        mezclador = getattr(self, "_mezclador_salida", None)
        if mezclador is None:
            return False
        seq, es_fuerte = mezclador.consumir_pulso_visual(getattr(self, "_metro_visual_seq", 0))
        if seq != getattr(self, "_metro_visual_seq", 0):
            self._metro_visual_seq = seq
            from kivy.animation import Animation
            Animation.cancel_all(self, "pulso_metronomo_visual")
            self.pulso_metronomo_visual = 1.0 if es_fuerte else 0.65
            Animation(pulso_metronomo_visual=0.0, d=0.18, t="out_cubic").start(self)
        return True

    def iniciar_escucha(self):
        """Empieza a escuchar: abre el micrófono, arranca la secuencia y opcionalmente metrónomo/pista."""
        if not self._asegurar_permiso_microfono(al_conceder=self.iniciar_escucha):
            return
        from servicios.practica_service import ControladorPractica, MicrofonoNoDisponibleError
        if not self.notas_partitura:
            self.texto_estado = "No hay partitura cargada."
            return
        usar_pista = bool(self.pista_en_practica and self.volumen_pista > 0.01)
        if not usar_pista:
            if not self._guia_en_silencio(self.iniciar_escucha):  # C10: nunca juntas salvo pista activada
                return
        self._cancelar_calibracion()
        self.detener_escucha()
        controlador = ControladorPractica(
            self.notas_partitura, self._opciones(), fabrica_captura=self._crear_captura,
            reloj=self.reloj, usar_hilo=self.usar_hilo_analisis,
            ruido=None if self.calibrar_al_iniciar else self.ruido_calibrado,
            primera_sesion=self._siguiente_sesion)
        try:
            controlador.iniciar()
        except MicrofonoNoDisponibleError as error:
            self.controlador = None
            self.detector = None
            self.texto_estado = "No se pudo abrir el micrófono"
            self.texto_resultado = "No se pudo abrir el micrófono"
            self.icono_resultado = "microphone-off"
            self.color_resultado = COLOR_ERROR
            self.clave_resultado = "error"
            print(f"[Wynik] {error}")
            self._error("No se pudo abrir el micrófono",
                        "Revisa el permiso del micrófono y el dispositivo elegido en Ajustes.")
            return
        self.controlador = controlador
        self.detector = controlador.motor
        self._siguiente_sesion = controlador.numero_sesion + 1
        self._reiniciar_resultados()
        self._mostrar_nota(0)
        self._aplicar_estado(controlador.estado)
        self._programar_tick()
        if controlador.estado == "escuchando":
            if self.metronomo_activo:
                self._iniciar_metronomo()
            if usar_pista:
                self._iniciar_pista_simultanea()
        if not getattr(self, "_analytics_funnel_id", None):
            self._analytics_funnel_id = generar_id_analitica("fnl")
        self._analytics_practice_id = generar_id_analitica("prc")
        self._analytics_practice_started_at = self.reloj()
        self._analytics_practice_completed = False
        registrar_evento(
            "practica_iniciada",
            {
                "instrumento": self.instrumento,
                "modalidad": "seguir_tempo" if self.seguir_de_largo else "esperar_nota",
                "factor_tempo": round(float(self.factor_tempo), 2),
                "tolerancia_ms": int(self.tolerancia_ms),
                "calibrar_al_iniciar": bool(self.calibrar_al_iniciar),
                "pulsos_cuenta": int(self.pulsos_cuenta),
                "vista_simple": bool(self.usar_vista_simple),
                "cantidad_notas": len(self.notas_partitura),
                "estado_inicial": controlador.estado,
                "numero_sesion_controlador": int(controlador.numero_sesion),
            },
            self._analytics_funnel_id,
            practice_id=self._analytics_practice_id,
        )

    def _programar_tick(self):
        if self._evento_tick is None:
            self._evento_tick = Clock.schedule_interval(self._tick, INTERVALO_TICK_S)

    def _cancelar_tick(self):
        if self._evento_tick is not None:
            self._evento_tick.cancel()
            self._evento_tick = None

    def detener_escucha(self):
        self._detener_metronomo()
        self._detener_pista_simultanea()
        if self.pista_en_practica and self.reproduciendo_audio:
            self.detener_audio()
        self._cancelar_espera_guia()
        self._cancelar_tick()
        controlador = self.controlador
        if controlador is not None:
            controlador.detener()
        self.detector = None
        if controlador is not None and self.estado_practica != "terminada":
            self._aplicar_estado("lista")

    def boton_principal(self):
        estado = self.estado_practica
        if estado in ("lista", "terminada"):
            self.iniciar_escucha()
        elif estado == "escuchando":
            self._detener_metronomo()
            self._detener_pista_simultanea()
            if self.pista_en_practica and self.reproduciendo_audio:
                self.detener_audio()
            self.controlador.pausar()
            self.detector = None
            self._aplicar_estado("pausada")
        elif estado == "pausada":
            from servicios.practica_service import MicrofonoNoDisponibleError
            usar_pista = bool(self.pista_en_practica and self.volumen_pista > 0.01)
            if not usar_pista:
                if not self._guia_en_silencio(self.boton_principal):  # la guía pudo sonar en la pausa
                    return
            try:
                self.controlador.reanudar()
            except MicrofonoNoDisponibleError as error:
                self._mensaje(str(error))
                return
            self.detector = self.controlador.motor
            self._aplicar_estado(self.controlador.estado)
            self._programar_tick()
            if self.controlador.estado == "escuchando":
                if self.metronomo_activo:
                    self._iniciar_metronomo()
                if usar_pista:
                    self._iniciar_pista_simultanea()
        else:  # calibrando o cuenta: cancelar
            self.detener_escucha()

    def reiniciar_practica(self):
        self.detener_escucha()
        self.controlador = None
        self._reiniciar_resultados()
        self._mostrar_nota(0)
        self._aplicar_estado("lista")

    def _reiniciar_resultados(self):
        n = len(self.notas_partitura)
        self.estado_notas = [None] * n
        self.resultados_notas = ["pendiente"] * n
        self.indice_actual = 0
        self._posicion_anterior = None
        self.progreso = 0
        self.texto_detectada = "Todavía no se ha oído ninguna nota."
        self.texto_resultado = "Pulsa «Empezar» cuando estés listo"
        self.icono_resultado = "microphone-outline"
        self.color_resultado = COLOR_NEUTRO
        self.clave_resultado = "neutro"
        self.nota_detectada = ""
        self.cents_detectados = None
        self.texto_aviso = ""
        self._actualizar_progreso_texto()

    # ------------------------------------------------------------------ bucle de la interfaz
    def _tick(self, dt):
        controlador = self.controlador
        if controlador is None:
            return
        estado_previo = self.estado_practica
        actualizacion = controlador.actualizar()
        if not actualizacion.eventos and self.estado_practica == "escuchando":
            self.nivel_practica_dbfs = max(-60.0, self.nivel_practica_dbfs * 0.88 + (-60.0) * 0.12)
        for procesado in actualizacion.eventos:
            self._procesar_evento(procesado)
        for cambio in actualizacion.cambios:
            self._aplicar_cambio(cambio)
        if actualizacion.indice_cambiado:
            self._avanzar_a(actualizacion.indice_actual)
        if actualizacion.estado_cambiado or actualizacion.estado == "cuenta":
            self._aplicar_estado(actualizacion.estado, actualizacion.cuenta_restante)
            if estado_previo != "escuchando" and actualizacion.estado == "escuchando":
                if self.metronomo_activo:
                    self._iniciar_metronomo()
                if self.pista_en_practica and self.volumen_pista > 0.01:
                    self._iniciar_pista_simultanea()
        # Actualizar caída continua de la cascada de piano en modo seguir_tempo
        if (
            self.instrumento == "piano"
            and self.seguir_de_largo
            and self.estado_practica == "escuchando"
            and self.modelo_guia.get("tipo") == "piano"
        ):
            self._actualizar_cascada_piano_en_vivo()
        self.detector = controlador.motor
        if actualizacion.terminada:
            self._detener_metronomo()
            if self.pista_en_practica and self.reproduciendo_audio:
                self.detener_audio()
            self._terminar()

    def _procesar_evento(self, procesado):
        """Muestra lo que se oyó (cada evento de la sesión vigente)."""
        from nucleo.eventos import TipoEvento
        evento = procesado.evento
        if getattr(evento, "nivel_dbfs", None) is not None:
            self.nivel_practica_dbfs = max(-60.0, min(0.0, float(evento.nivel_dbfs)))
        if evento.tipo is TipoEvento.FIN:
            return
        if evento.tipo is TipoEvento.NOTA:
            nombre = nombre_para_mostrar(evento.nombre, self.notacion_solfeo)
            self.texto_detectada = (f"Oído: {nombre} · {evento.cents:+.0f} cents · "
                                    f"confianza {evento.confianza * 100:.0f} %")
            self.nota_detectada = nombre
            self.cents_detectados = float(evento.cents)
            self.texto_aviso = ""
            if not procesado.cambios:
                self.texto_detectada += " (fuera de tiempo: no cuenta)"
                self.texto_aviso = f"{nombre} fuera de tiempo: no cuenta."
            if self.instrumento == "piano":
                self._marcar_detectada_en_teclado(evento.midi_entero)
        elif evento.tipo is TipoEvento.FUERA_DE_RANGO:
            nombre = nombre_para_mostrar(evento.nombre, self.notacion_solfeo)
            self.texto_detectada = (f"Oído: {nombre}, fuera del rango del {self._perfil().nombre.lower()} "
                                    f"({self._perfil().rango_texto})")
            self.nota_detectada = nombre
            self.cents_detectados = None
            self.texto_aviso = f"{nombre} está fuera del rango del {self._perfil().nombre.lower()}."
        elif evento.tipo is TipoEvento.SENAL_DEBIL:
            self.texto_detectada = "Señal muy débil: toca más fuerte o acércate al micrófono."
            self.texto_aviso = self.texto_detectada
        else:
            self.texto_detectada = "Sonido sin altura clara (ruido o golpe): no se evalúa."
            self.texto_aviso = "Sonido sin altura clara: no se evalúa."

    def _aplicar_cambio(self, cambio):
        from nucleo.sesion import EstadoNota, describir_estado
        indice, resultado = cambio.indice, cambio.resultado
        if indice >= len(self.resultados_notas):
            return
        resultados = list(self.resultados_notas)
        resultados[indice] = resultado.estado.value
        self.resultados_notas = resultados
        booleanos = list(self.estado_notas)
        neutro = resultado.estado in (EstadoNota.PENDIENTE, EstadoNota.SIN_EVALUAR)
        booleanos[indice] = None if neutro else resultado.es_acierto
        self.estado_notas = booleanos
        esperada = self._texto_esperada_nota(indice)
        estado = resultado.estado
        if estado is EstadoNota.CORRECTA:
            texto, icono, color = f"✓ {esperada}: correcta", "check-circle", COLOR_CORRECTO
            clave = "correcta"
        elif estado is EstadoNota.DESAFINADA:
            texto = f"≈ {esperada}: correcta pero desafinada ({resultado.cents:+.0f} cents)"
            icono, color, clave = "check-circle-outline", COLOR_DESAFINADO, "desafinada"
        elif estado in (EstadoNota.NOTA_INCORRECTA, EstadoNota.OCTAVA_INCORRECTA):
            nota_actual = self.notas_partitura[indice]
            alturas_esp = nota_actual.get("alturas_midi") or ()
            es_poli = (self.evaluar_acordes and nota_actual.get("es_acorde")
                       and len({round(m) % 12 for m in alturas_esp}) > 1)
            if resultado.evento and resultado.evento.alturas_detectadas and es_poli:
                from nucleo.musica import Altura
                tocada = " ".join(
                    nombre_para_mostrar(Altura.desde_midi(m).nombre, self.notacion_solfeo)
                    for m in resultado.evento.alturas_detectadas
                )
            else:
                tocada = nombre_para_mostrar(resultado.evento.nombre, self.notacion_solfeo) if resultado.evento else "?"
            motivo = "octava incorrecta" if estado is EstadoNota.OCTAVA_INCORRECTA else "nota equivocada"
            texto, icono, color = f"✗ {motivo}: tocaste {tocada}, se esperaba {esperada}", "close-circle", COLOR_ERROR
            clave = "error"
        elif estado is EstadoNota.SIN_EVALUAR:
            texto, icono, color = "Acorde: solo referencia, no se evalúa", "music-note", COLOR_NEUTRO
            clave = "sin_evaluar"
        else:
            texto = f"{describir_estado(estado)}: {esperada}"
            icono = "help-circle-outline" if estado is not EstadoNota.OMITIDA else "minus-circle-outline"
            color = COLOR_ERROR if estado is EstadoNota.FUERA_DE_RANGO else COLOR_NEUTRO
            clave = "fuera_de_rango" if estado is EstadoNota.FUERA_DE_RANGO else "omitida"
        self.texto_resultado, self.icono_resultado, self.color_resultado = texto, icono, color
        self.clave_resultado = clave
        self._actualizar_progreso_texto()
        self._reaccionar_practica(es_acierto=(estado is EstadoNota.CORRECTA))

    def _reaccionar_practica(self, es_acierto: bool = False):
        """Dispara reactividad visual breve en el pentagrama y la cuerda activa al evaluar una nota."""
        if not self._con_interfaz or self.root is None:
            return
        try:
            scr = self.root.get_screen("interprete")
        except Exception:
            return
        partitura = scr.ids.get("partitura_widget")
        if partitura is not None:
            if es_acierto and hasattr(partitura, "destellar_acierto"):
                partitura.destellar_acierto()
            elif hasattr(partitura, "pulsar_actual"):
                partitura.pulsar_actual()
        guia = scr.ids.get("guia_widget")
        if guia is not None and hasattr(guia, "pulsar_cuerda"):
            guia.pulsar_cuerda(es_acierto=es_acierto)

    def _avanzar_a(self, indice: int):
        self.indice_actual = indice
        self._mostrar_nota(indice)

    def _aplicar_estado(self, estado: str, cuenta: int = 0):
        self.estado_practica = estado
        if estado != "escuchando":
            self.nivel_practica_dbfs = -60.0
        modo = "sigue el tempo" if self.seguir_de_largo else "la partitura espera cada nota"
        textos = {
            "lista": ("Lista", "Empezar", "play"),
            "calibrando": ("Silencio, por favor: midiendo el ruido de fondo…", "Cancelar", "close"),
            "cuenta": (f"Prepárate… {cuenta}", "Cancelar", "close"),
            "escuchando": (f"Escuchando · {modo}", "Pausa", "pause"),
            "pausada": ("En pausa", "Reanudar", "play"),
            "terminada": ("Terminado", "Repetir", "restart"),
        }
        texto, boton, icono = textos.get(estado, ("", "Empezar", "play"))
        self.texto_estado = texto
        self.texto_boton_principal, self.icono_boton_principal = boton, icono
        if estado == "cuenta":
            self.texto_resultado = f"Empieza en {cuenta}…"
            self.icono_resultado = "timer-sand"
            self.color_resultado = COLOR_NEUTRO
            self.clave_resultado = "cuenta"
        elif estado == "escuchando" and self.texto_resultado.startswith("Empieza en"):
            self.texto_resultado = "¡Ahora!"
            self.icono_resultado = "microphone"
            self.clave_resultado = "escuchando"
        elif estado == "calibrando":
            self.texto_resultado = "Midiendo el ruido de fondo (1 s)"
            self.icono_resultado = "waveform"
            self.clave_resultado = "cuenta"

    def _terminar(self):
        self._cancelar_tick()
        self.detector = None
        resumen = self.controlador.resumen() if self.controlador else {}
        if self.controlador is not None and self.controlador.ruido is not None:
            self.ruido_calibrado = self.controlador.ruido
            self.texto_calibracion = self._describir_ruido(self.ruido_calibrado)
        total = resumen.get("evaluables", resumen.get("total", 0)) or 1
        aciertos = resumen.get("aciertos", 0)
        estados = resumen.get("estados", {})
        errores = estados.get("nota_incorrecta", 0) + estados.get("octava_incorrecta", 0)
        omitidas = (estados.get("omitida", 0) + estados.get("senal_insuficiente", 0)
                    + estados.get("baja_confianza", 0) + estados.get("fuera_de_rango", 0))
        self.texto_resultado = f"Terminado: {aciertos} de {total} ({100 * aciertos / total:.0f} %)"
        self.texto_detectada = f"Errores de nota u octava: {errores} · sin tocar o sin señal: {omitidas}"
        self.icono_resultado = "flag-checkered"
        self.color_resultado = COLOR_CORRECTO if aciertos == total else COLOR_NEUTRO
        self.clave_resultado = "terminada"
        self._aplicar_estado("terminada")
        self._mostrar_resumen_final(aciertos, total, errores, omitidas, estados.get("sin_evaluar", 0))
        try:
            registrar_sesion(self.nombre_partitura, self.instrumento,
                             "seguir_tempo" if self.seguir_de_largo else "esperar_nota",
                             float(self.factor_tempo), resumen)
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] No se pudo guardar el progreso: {error}")
        if not getattr(self, "_analytics_practice_completed", False):
            self._analytics_practice_completed = True
            funnel_id = getattr(self, "_analytics_funnel_id", None) or generar_id_analitica("fnl")
            practice_id = getattr(self, "_analytics_practice_id", None)
            inicio_s = getattr(self, "_analytics_practice_started_at", None)
            duracion_s = (
                round(max(0.0, float(self.reloj() - inicio_s)), 2)
                if inicio_s is not None
                else None
            )
            evaluables = resumen.get("evaluables")
            evaluadas = resumen.get("evaluadas")
            aciertos_real = resumen.get("aciertos")
            precision_real = resumen.get("precision")
            registrar_evento(
                "sesion_finalizada",
                {
                    "duracion_s": duracion_s,
                    "notas_acertadas": int(aciertos_real) if aciertos_real is not None else None,
                    "total_notas_evaluadas": int(evaluadas) if evaluadas is not None else (
                        int(evaluables) if evaluables is not None else None
                    ),
                    "total_notas_evaluables": int(evaluables) if evaluables is not None else None,
                    "precision_porcentaje": (
                        round(float(precision_real) * 100.0, 2)
                        if precision_real is not None
                        else None
                    ),
                    "errores_altura": int(errores) if estados else None,
                    "notas_omitidas_o_sin_senal": int(omitidas) if estados else None,
                    "instrumento": self.instrumento,
                    "modalidad": "seguir_tempo" if self.seguir_de_largo else "esperar_nota",
                    "factor_tempo": round(float(self.factor_tempo), 2),
                },
                funnel_id,
                practice_id=practice_id,
            )

    def _mostrar_resumen_final(self, aciertos, total, errores, omitidas, sin_evaluar):
        """Diálogo al terminar: porcentaje, desglose y qué hacer ahora."""
        if not self._con_interfaz:
            return
        try:
            from kivy.metrics import dp, sp
            from kivy.uix.boxlayout import BoxLayout
            from .componentes import AnilloProgreso, Etiqueta
            fraccion = aciertos / total if total else 0
            caja = BoxLayout(size_hint_y=None, height=dp(120), spacing=dp(18))
            caja.add_widget(AnilloProgreso(valor=fraccion, size_hint=(None, None), size=(dp(112), dp(112)),
                                           color=tema.CORRECTO if fraccion >= 0.8 else tema.PRIMARIO,
                                           pos_hint={"center_y": 0.5}))
            lineas = [f"[b]{aciertos}[/b] de {total} notas correctas",
                      f"[color=#C43A2D]✗[/color] errores de nota u octava: {errores}",
                      f"– sin tocar o sin señal: {omitidas}"]
            if sin_evaluar:
                lineas.append(f"○ acordes (solo referencia): {sin_evaluar}")
            caja.add_widget(Etiqueta(text="\n".join(lineas), markup=True, font_size=sp(tema.T_SECUNDARIO + 1),
                                     line_height=1.25, pos_hint={"center_y": 0.5}))
        except Exception:  # noqa: BLE001
            caja = None
        self._dialogo("Práctica terminada", icono="flag-checkered", contenido=caja,
                      botones=(("Ver progreso", "texto", lambda: self.change_screen("progreso")),
                               ("Repetir", "primario", self.boton_principal)))

    def mostrar_leyenda(self):
        """Qué significa cada marca de la partitura (no se muestra de forma permanente)."""
        filas = (("✓", tema.CORRECTO, "Correcta"), ("≈", tema.DESAFINADO, "Correcta pero desafinada"),
                 ("✗", tema.ERROR, "Nota u octava equivocada"), ("!", tema.ERROR, "Fuera del rango del instrumento"),
                 ("–", tema.NEUTRO, "Sin tocar"), ("?", tema.NEUTRO, "Señal insuficiente o dudosa"),
                 ("○", tema.NEUTRO, "Acorde: solo referencia, no se evalúa"),
                 ("▲", tema.ACENTO, "Posición actual"))
        try:
            from kivy.metrics import dp, sp
            from kivy.uix.gridlayout import GridLayout
            from kivy.uix.label import Label
            from .componentes import Etiqueta
            rejilla = GridLayout(cols=2, size_hint_y=None, spacing=(dp(12), dp(6)))
            rejilla.bind(minimum_height=rejilla.setter("height"))
            for simbolo, color, texto in filas:
                rejilla.add_widget(Label(text=simbolo, color=color, bold=True, font_name=tema.FUENTE_TEXTO,
                                         font_size=sp(18), size_hint=(None, None), size=(dp(24), dp(26))))
                rejilla.add_widget(Etiqueta(text=texto, font_size=sp(tema.T_SECUNDARIO + 1)))
        except Exception:  # noqa: BLE001
            rejilla = None
        if self._dialogo("Marcas de la partitura", icono="help-circle-outline", contenido=rejilla) is None:
            self._mensaje(" · ".join(f"{s} {t}" for s, _c, t in filas))

    def _actualizar_progreso_texto(self):
        total = len(self.notas_partitura)
        evaluadas = sum(1 for r in self.resultados_notas if r != "pendiente")
        aciertos = sum(1 for e in self.estado_notas if e is True)
        self.progreso = evaluadas / total if total else 0
        if total:
            self.texto_progreso = f"Nota {min(int(self.indice_actual) + 1, total)} de {total} · {aciertos} ✓"
        else:
            self.texto_progreso = ""

    # ------------------------------------------------------------------ nota esperada y guía
    def _nombre_nota(self, indice: int, nombre: str = None) -> str:
        if nombre is None:
            if not 0 <= indice < len(self.notas_partitura):
                return ""
            nombre = self.notas_partitura[indice]["nombre"]
        return nombre_para_mostrar(nombre, self.notacion_solfeo)

    def _texto_esperada_nota(self, indice: int) -> str:
        """Devuelve todas las notas para acordes polifónicos (si se evalúan) o la principal."""
        if not 0 <= indice < len(self.notas_partitura):
            return ""
        nota = self.notas_partitura[indice]
        alturas = nota.get("alturas_midi") or ()
        if (self.evaluar_acordes and nota.get("es_acorde")
                and len({round(m) % 12 for m in alturas}) > 1 and nota.get("nombres")):
            return " ".join(self._nombre_nota(indice, n) for n in nota["nombres"])
        return self._nombre_nota(indice)

    def _mostrar_nota(self, indice: int):
        if not self.notas_partitura or indice >= len(self.notas_partitura):
            self.nota_esperada = None
            self.texto_esperada = "—"
            self.texto_esperada_detalle = ""
            self.modelo_guia = {"tipo": "vacio", "mensaje": ""}
            self.texto_guia = ""
            return
        nota = self.notas_partitura[indice]
        self.nota_esperada = nota["nombre"]
        self.texto_esperada = self._texto_esperada_nota(indice)
        detalle = []
        escrita = nota.get("nombre_escrito")
        if escrita and escrita != nota["nombre"]:
            detalle.append(f"Suena {self._nombre_nota(indice)}; se escribe {self._nombre_nota(indice, escrita)}")
        if nota.get("es_acorde"):
            nombres = " ".join(self._nombre_nota(indice, n) for n in nota.get("nombres", []))
            alturas = nota.get("alturas_midi") or ()
            if len({round(m) % 12 for m in alturas}) == 1:
                detalle.append(f"Octava {nombres}: se evalúa la nota más alta ({self._nombre_nota(indice)})")
            elif self.evaluar_acordes:
                detalle.append(f"Acorde: {nombres}")
            else:
                detalle.append(f"Acorde {nombres}: se evalúa la melodía ({self._nombre_nota(indice)})")
        self.texto_esperada_detalle = "\n".join(detalle)
        self._actualizar_guia(nota)
        self._actualizar_progreso_texto()

    def _actualizar_guia(self, nota: dict):
        from nucleo import digitacion
        from nucleo.instrumentos import AFINACIONES_GUITARRA
        from nucleo.musica import ErrorAltura, a_midi
        try:
            principal = int(round(nota["midi"] if nota.get("midi") is not None else a_midi(nota["nombre"])))
        except (ErrorAltura, KeyError, TypeError):
            self.modelo_guia = {"tipo": "vacio", "mensaje": "Nota sin altura reconocible"}
            self.texto_guia = ""
            return
        alturas = [int(round(m)) for m in (nota.get("alturas_midi") or [principal])]
        if self.instrumento == "guitarra":
            afinacion = AFINACIONES_GUITARRA[self.afinacion_guitarra]
            if len(alturas) > 1:
                diagrama = digitacion.acorde_guitarra(alturas, afinacion)
                if diagrama is None:
                    self.modelo_guia = {"tipo": "vacio",
                                        "mensaje": "Sin propuesta de digitación validada"}
                    self.texto_guia = "No hay una digitación de guitarra fiable para este acorde."
                    return
                self.modelo_guia = {"tipo": "guitarra_acorde", "afinacion": afinacion,
                                    "trastes": diagrama.trastes, "dedos": diagrama.dedos,
                                    "validado": diagrama.validado, "nombre": diagrama.nombre,
                                    "traste_base": diagrama.traste_base,
                                    "cejillas": [(c.traste, c.cuerda_desde, c.cuerda_hasta, c.dedo)
                                                 for c in diagrama.cejillas]}
                sufijo = " (acorde completo)" if self.evaluar_acordes else " (se evalúa la melodía)"
                if diagrama.cejillas:
                    texto = f"{diagrama.nombre}: dedo 1 en cejilla{sufijo}."
                elif diagrama.validado:
                    texto = f"{diagrama.nombre}: forma y digitación habituales{sufijo}."
                else:
                    texto = f"Posiciones calculadas, sin digitación verificada{sufijo}."
                self.texto_guia = texto
                return
            posicion = digitacion.posicion_sugerida(principal, afinacion, anterior=self._posicion_anterior)
            if posicion is None:
                self.modelo_guia = {"tipo": "guitarra", "afinacion": afinacion, "posicion": None,
                                    "mensaje": "Esta nota no está en la guitarra con esta afinación"}
                self.texto_guia = "Nota fuera del rango de la guitarra."
                return
            self._posicion_anterior = posicion
            alternativas = digitacion.alternativas_guitarra(principal, afinacion, elegida=posicion)
            self.modelo_guia = {"tipo": "guitarra", "afinacion": afinacion,
                                "posicion": (posicion.cuerda, posicion.traste, posicion.dedo),
                                "alternativas": [(p.cuerda, p.traste) for p in alternativas]}
            texto = posicion.descripcion()
            if alternativas:
                otras = ", ".join(f"c{p.cuerda} t{p.traste}" for p in alternativas[:3])
                texto += f" · también: {otras}"
            self.texto_guia = texto
            return
        mano = "derecha" if principal >= 60 else "izquierda"
        dedos = digitacion.digitacion_piano(alturas, mano) if len(alturas) > 1 else None
        mapa_dedos = dict(zip(sorted(set(alturas)), dedos)) if dedos else {}
        cascada, tiempo_obj = self._construir_cascada_piano()
        todos_midis = list(alturas)
        for item in cascada[:6]:
            todos_midis.extend(item.get("midis", ()))
        self.modelo_guia = {
            "tipo": "piano",
            "rango": digitacion.rango_teclado(todos_midis or alturas),
            "teclas": alturas,
            "principal": principal,
            "dedos": mapa_dedos,
            "detectada": None,
            "acierto": None,
            "cascada": cascada,
            "tiempo_objetivo_s": tiempo_obj,
            "ventana_s": 2.5,
            "escuchando": self.estado_practica == "escuchando",
            "modo_espera": not bool(self.seguir_de_largo),
        }
        if len(alturas) > 1:
            base_guia = (f"Tríada en posición fundamental: dedos {'-'.join(map(str, dedos))} (mano {mano})"
                         if dedos else "Acorde: teclas marcadas; sin digitación propuesta.")
        else:
            base_guia = f"Tecla {self._nombre_nota(0, nota['nombre'])} (resaltada)"
        self._texto_guia_base = base_guia
        self.texto_guia = base_guia

    def _tiempo_actual_cascada(self) -> float:
        factor = max(0.25, float(self.factor_tempo or 1.0))
        ctrl = getattr(self, "controlador", None)
        if ctrl is not None and getattr(ctrl, "sesion", None) is not None:
            t_ref = getattr(ctrl, "_tiempo_inicio_escucha", None)
            if t_ref is not None:
                return max(0.0, self.reloj() - t_ref)
        if self.notas_partitura and 0 <= self.indice_actual < len(self.notas_partitura):
            return float(self.notas_partitura[self.indice_actual].get("inicio_s", 0.0)) / factor
        return 0.0

    def _construir_cascada_piano(self) -> tuple[list[dict], float]:
        """Devuelve `(items_cascada, tiempo_objetivo_s)` para la cascada continua a 45 FPS."""
        notas = self.notas_partitura
        if not notas:
            return [], 0.0
        idx = max(0, min(int(self.indice_actual), len(notas) - 1))
        items: list[dict] = []
        if not self.seguir_de_largo:
            # Modo esperar_nota: línea de tiempo uniforme (0.55 s por nota) para deslizamiento suave
            paso_s = 0.55
            tiempo_obj = idx * paso_s
            for k in range(max(0, idx - 1), min(len(notas), idx + 8)):
                n = notas[k]
                midis = [int(round(m)) for m in (n.get("alturas_midi") or ([n["midi"]] if n.get("midi") is not None else []))]
                if not midis:
                    continue
                items.append({
                    "midis": midis,
                    "inicio_s": k * paso_s,
                    "duracion_s": 0.42,
                    "es_actual": k == idx,
                })
            return items, tiempo_obj

        # Modo seguir_tempo: tiempos reales escalados por factor_tempo (ventana 2.5 s)
        factor = max(0.25, float(self.factor_tempo or 1.0))
        t_act = self._tiempo_actual_cascada()
        for k in range(max(0, idx - 2), min(len(notas), idx + 20)):
            n = notas[k]
            ini = float(n.get("inicio_s", 0.0)) / factor
            dur = max(0.20, float(n.get("duracion_s", 0.45)) / factor)
            if ini - t_act > 3.2:
                break
            if (ini + dur) < t_act - 0.5:
                continue
            midis = [int(round(m)) for m in (n.get("alturas_midi") or ([n["midi"]] if n.get("midi") is not None else []))]
            if not midis:
                continue
            items.append({
                "midis": midis,
                "inicio_s": ini,
                "duracion_s": dur,
                "es_actual": k == idx,
            })
        return items, t_act

    def _actualizar_cascada_piano_en_vivo(self):
        cascada, tiempo_obj = self._construir_cascada_piano()
        modelo = dict(self.modelo_guia)
        modelo["cascada"] = cascada
        modelo["tiempo_objetivo_s"] = tiempo_obj
        modelo["ventana_s"] = 2.5
        modelo["escuchando"] = self.estado_practica == "escuchando"
        modelo["modo_espera"] = not bool(self.seguir_de_largo)
        self.modelo_guia = modelo

    def _marcar_detectada_en_teclado(self, midi):
        if self.modelo_guia.get("tipo") != "piano" or midi is None:
            return
        m_int = int(midi)
        modelo = dict(self.modelo_guia)
        modelo["detectada"] = m_int
        modelo["acierto"] = m_int == modelo.get("principal")
        self.modelo_guia = modelo
        # Si la nota oída está fuera del tramo visible, mostrarla en el pie debajo del teclado
        rango = modelo.get("rango", (48, 71))
        base = getattr(self, "_texto_guia_base", "") or self.texto_guia.split(" · Oído:")[0]
        if m_int < int(rango[0]) or m_int > int(rango[1]):
            from nucleo.musica import Altura
            alt = Altura.desde_midi(m_int)
            nom = alt.nombre_solfeo if self.notacion_solfeo else alt.nombre
            self.texto_guia = f"{base} · Oído: {nom} (fuera de este tramo)"
        else:
            self.texto_guia = base

    # =========================================================================
    #  Progreso
    # =========================================================================

    def refrescar_progreso(self):
        sesiones = cargar_progreso()
        grupos = resumen_por_partitura(sesiones) if sesiones else []
        self.progreso_sesiones = len(sesiones)
        self.progreso_historial = [float(s.get("precision", 0)) for s in sesiones[-12:]]
        if sesiones:
            media = sum(s.get("precision", 0) for s in sesiones) / len(sesiones)
            self.progreso_media = media
            cuantas = "1 sesión registrada" if len(sesiones) == 1 else f"{len(sesiones)} sesiones registradas"
            self.texto_resumen_progreso = f"{cuantas} · precisión media {media * 100:.0f} %"
            mejor = max(grupos, key=lambda g: g["mejor"]) if grupos else None
            detalle = f"{len(grupos)} {'partitura' if len(grupos) == 1 else 'partituras'} practicadas"
            if mejor is not None:
                detalle += f" · mejor resultado {round(100 * mejor['mejor'])} % en «{mejor['partitura']}»"
            self.texto_progreso_detalle = detalle
        else:
            self.progreso_media = 0
            self.texto_resumen_progreso = "Todavía no has terminado ninguna práctica."
            self.texto_progreso_detalle = "Al terminar una práctica, su resultado aparece aquí."
        try:
            pantalla = self.root.get_screen("progreso")
            lista = pantalla.ids.lista_progreso
            lista_partituras = pantalla.ids.lista_partituras_progreso
        except Exception:  # noqa: BLE001
            return
        from kivy.factory import Factory
        from .componentes import BarraProgreso
        lista.clear_widgets()
        lista_partituras.clear_widgets()
        for idx, grupo in enumerate(grupos[:12]):
            n = grupo["sesiones"]
            fila_p = Factory.FilaPartituraProgreso(
                titulo=grupo["partitura"], mejor=float(grupo["mejor"]),
                detalle=(f"mejor {round(100 * grupo['mejor'])} % · última {round(100 * grupo['ultima'])} % · "
                         f"{n} {'sesión' if n == 1 else 'sesiones'}"))
            lista_partituras.add_widget(fila_p)
            for hijo in fila_p.walk():
                if isinstance(hijo, BarraProgreso):
                    hijo.animar_desde_cero(retraso=0.05 * min(idx, 8))
        anillo = pantalla.ids.get("anillo_progreso")
        if anillo is not None and hasattr(anillo, "animar_desde_cero"):
            anillo.valor = float(self.progreso_media)
            anillo.animar_desde_cero()
        grafico = pantalla.ids.get("grafico_sesiones")
        if grafico is not None and hasattr(grafico, "animar_desde_cero"):
            grafico.animar_desde_cero()
        for sesion in reversed(sesiones[-40:]):
            iso = sesion.get("fecha", "")
            # «16/10 16:12»: la línea tiene que caber en una pantalla de teléfono.
            fecha = f"{iso[8:10]}/{iso[5:7]} {iso[11:16]}" if len(iso) >= 16 else iso
            modo = "sigue el tempo" if sesion.get("modo") == "seguir_tempo" else "espera cada nota"
            lista.add_widget(Factory.FilaSesion(
                titulo=str(sesion.get("partitura", "?")), porcentaje=float(sesion.get("precision", 0)),
                detalle=(f"{fecha} · {sesion.get('instrumento', '')} · {sesion.get('aciertos', 0)}/"
                         f"{sesion.get('total', 0)} · {modo} al {sesion.get('factor_tempo', 1) * 100:.0f} %")))
