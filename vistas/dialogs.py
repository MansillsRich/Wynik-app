"""
Diálogos de Wynik: confirmaciones, errores, resumen de la práctica y selector de archivos.

Todos comparten el mismo aspecto (`mostrar_dialogo`): tarjeta centrada sobre un velo, título
con icono, mensaje y botones. Atrás (Esc) los cierra como «cancelar»; ver `WynikApp._tecla`.

Las importaciones de Kivy están dentro de las funciones: este módulo se importa también en
las simulaciones sin interfaz, que nunca abren un diálogo.
"""

import os
from typing import Callable, Optional, Sequence, Tuple

from . import tema

_abiertos = []


def dialogo_abierto():
    """El diálogo visible más reciente (o None)."""
    return _abiertos[-1] if _abiertos else None


def cerrar_dialogo() -> bool:
    vista = dialogo_abierto()
    if vista is None:
        return False
    vista.dismiss()
    return True


def mostrar_dialogo(titulo: str, mensaje: str = "", icono: str = "", color_icono=None,
                    botones: Sequence[Tuple[str, str, Optional[Callable[[], None]]]] = (("Entendido", "primario", None),),
                    contenido=None, ancho_max_dp: float = 460, al_cerrar: Optional[Callable[[], None]] = None):
    """Abre un diálogo modal. `botones`: (texto, variante de `Boton`, acción o None); cada
    botón ejecuta su acción y cierra el diálogo. Devuelve la ModalView."""
    from kivy.core.window import Window
    from kivy.metrics import dp, sp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.modalview import ModalView

    from .componentes import Boton, Etiqueta, Icono, Superficie

    vista = ModalView(size_hint=(None, None), auto_dismiss=True, background="",
                      background_color=(0, 0, 0, 0), overlay_color=tema.VELO)
    tarjeta = Superficie(orientation="vertical", padding=[dp(22), dp(20), dp(22), dp(16)],
                         spacing=dp(14), size_hint=(None, None), sombra=True, radio=dp(22),
                         fondo=[0.985, 0.996, 1.0, 0.95])

    cabecera = BoxLayout(spacing=dp(12), size_hint_y=None)
    if icono:
        cabecera.add_widget(Icono(icono=icono, font_size=sp(26), size_hint=(None, None),
                                  size=(dp(32), dp(32)), pos_hint={"center_y": 0.5},
                                  color=color_icono or tema.PRIMARIO))
    rotulo = Etiqueta(text=titulo, font_name=tema.FUENTE_TEXTO, bold=True, font_size=sp(tema.T_TITULO),
                      pos_hint={"center_y": 0.5})
    cabecera.add_widget(rotulo)
    rotulo.bind(height=lambda *_: setattr(cabecera, "height", max(dp(32), rotulo.height)))
    tarjeta.add_widget(cabecera)
    if mensaje:
        tarjeta.add_widget(Etiqueta(text=mensaje, color=tema.TINTA_SUAVE, font_size=sp(tema.T_CUERPO)))
    if contenido is not None:
        tarjeta.add_widget(contenido)

    fila = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(tema.ALTO_BOTON))
    apilar = len(botones) > 2
    if apilar:
        fila.orientation = "vertical"
        fila.height = len(botones) * dp(tema.ALTO_BOTON) + (len(botones) - 1) * dp(8)
        fila.spacing = dp(8)

    def accion(funcion):
        def pulsar(*_):
            try:
                if funcion is not None:
                    funcion()
            finally:
                vista.dismiss()
        return pulsar

    for texto, variante, funcion in botones:
        fila.add_widget(Boton(texto=texto, variante=variante, on_release=accion(funcion)))
    tarjeta.add_widget(fila)

    def medir(*_):
        ancho = min(Window.width - dp(32), dp(ancho_max_dp))
        tarjeta.width = ancho
        vista.size = (ancho, min(tarjeta.minimum_height, Window.height - dp(24)))
        tarjeta.height = vista.height
    tarjeta.bind(minimum_height=medir)
    Window.bind(size=medir)
    vista.add_widget(tarjeta)
    medir()

    def cerrada(*_):
        Window.unbind(size=medir)
        if vista in _abiertos:
            _abiertos.remove(vista)
        if al_cerrar is not None:
            al_cerrar()
    vista.bind(on_dismiss=cerrada)
    _abiertos.append(vista)
    vista.open()
    return vista


def _abrir_selector_android(callback_ruta_seleccionada: Callable[[Optional[str]], None]) -> bool:
    """Abre el selector nativo de documentos de Android (SAF) mediante PyJNIus."""
    try:
        from android import activity
        from jnius import autoclass
        from kivy.clock import Clock
        from kivymd.app import MDApp

        Intent = autoclass("android.content.Intent")
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Activity = autoclass("android.app.Activity")
        FileOutputStream = autoclass("java.io.FileOutputStream")

        CODIGO_SOLICITUD = 7042

        def responder(ruta_resultado: Optional[str]) -> None:
            """Despacha la respuesta al bucle principal de Kivy de forma segura."""
            Clock.schedule_once(lambda _dt: callback_ruta_seleccionada(ruta_resultado), 0)

        def al_recibir_resultado(request_code, result_code, intent_datos):
            if request_code != CODIGO_SOLICITUD:
                return
            activity.unbind(on_activity_result=al_recibir_resultado)
            if result_code == Activity.RESULT_OK and intent_datos is not None:
                uri = intent_datos.getData()
                if uri is not None:
                    try:
                        actividad = PythonActivity.mActivity
                        resolver = actividad.getContentResolver()
                        stream_entrada = resolver.openInputStream(uri)
                        if stream_entrada is None:
                            print(f"[Wynik] No se pudo abrir InputStream para URI: {uri}")
                            responder(None)
                            return

                        nombre_archivo = "partitura_importada.mxl"
                        try:
                            cursor = resolver.query(uri, None, None, None, None)
                            if cursor is not None:
                                if cursor.moveToFirst():
                                    col = cursor.getColumnIndex("_display_name")
                                    if col >= 0:
                                        val = cursor.getString(col)
                                        if val:
                                            nombre_archivo = val
                                cursor.close()
                        except Exception as e_cursor:  # noqa: BLE001
                            print(f"[Wynik] Error obteniendo nombre del archivo: {e_cursor}")

                        # Asegurar extension admitida (.musicxml, .xml o .mxl)
                        extensiones_validas = (".musicxml", ".xml", ".mxl")
                        if not any(nombre_archivo.lower().endswith(ext) for ext in extensiones_validas):
                            nombre_archivo = f"{nombre_archivo}.mxl"

                        app = MDApp.get_running_app()
                        directorio_destino = app.user_data_dir if app else "/data/data/org.wynik.wynik/files"
                        os.makedirs(directorio_destino, exist_ok=True)
                        ruta_destino = os.path.join(directorio_destino, nombre_archivo)

                        stream_salida = None
                        try:
                            stream_salida = FileOutputStream(ruta_destino)
                            copiado = False

                            # Metodo 1: android.os.FileUtils.copy (API 29+, Samsung S24 / Android 14)
                            try:
                                FileUtils = autoclass("android.os.FileUtils")
                                FileUtils.copy(stream_entrada, stream_salida)
                                copiado = True
                            except Exception as e_fu:
                                print(f"[Wynik] FileUtils.copy no disponible o falló: {e_fu}")

                            # Metodo 2: java.nio.file.Files.copy (API 26+)
                            if not copiado:
                                try:
                                    stream_salida.flush()
                                    stream_salida.close()
                                    stream_salida = None
                                    Paths = autoclass("java.nio.file.Paths")
                                    Files = autoclass("java.nio.file.Files")
                                    StandardCopyOption = autoclass("java.nio.file.StandardCopyOption")
                                    Files.copy(stream_entrada, Paths.get(ruta_destino), StandardCopyOption.REPLACE_EXISTING)
                                    copiado = True
                                except Exception as e_nio:
                                    print(f"[Wynik] Files.copy falló: {e_nio}")

                            # Metodo 3: Fallback lectura byte a byte
                            if not copiado:
                                if stream_salida is None:
                                    stream_salida = FileOutputStream(ruta_destino)
                                b = stream_entrada.read()
                                while b != -1:
                                    stream_salida.write(b)
                                    b = stream_entrada.read()

                            if stream_salida is not None:
                                stream_salida.flush()

                            tamano = os.path.getsize(ruta_destino) if os.path.isfile(ruta_destino) else 0
                            print(f"[Wynik] Partitura copiada exitosamente: {ruta_destino} ({tamano} bytes)")
                            if tamano > 0:
                                responder(ruta_destino)
                                return
                            print("[Wynik] Advertencia: Archivo copiado con 0 bytes")
                        finally:
                            if stream_salida is not None:
                                try:
                                    stream_salida.close()
                                except Exception:
                                    pass
                            try:
                                stream_entrada.close()
                            except Exception:
                                pass
                    except Exception as err:  # noqa: BLE001
                        print(f"[Wynik] Error importando archivo desde URI: {err}")

            responder(None)

        activity.bind(on_activity_result=al_recibir_resultado)
        intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        intent.setType("*/*")
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        PythonActivity.mActivity.startActivityForResult(intent, CODIGO_SOLICITUD)
        return True
    except Exception as error:  # noqa: BLE001
        print(f"[Wynik] No se pudo lanzar el selector nativo Android: {error}")
        return False


def _abrir_selector_ios(callback_ruta_seleccionada: Callable[[Optional[str]], None]) -> bool:
    """Abre el selector nativo de archivos de iOS (UIDocumentPickerViewController) vía pyobjus."""
    try:
        import shutil
        from kivy.clock import Clock
        from kivymd.app import MDApp
        from pyobjus import autoclass, objc_str, protocol

        UIApplication = autoclass("UIApplication")
        UIDocumentPickerViewController = autoclass("UIDocumentPickerViewController")
        NSArray = autoclass("NSArray")

        def _prop(obj, nombre):
            val = getattr(obj, nombre)
            return val() if callable(val) else val

        def responder(ruta_resultado: Optional[str]) -> None:
            Clock.schedule_once(lambda _dt: callback_ruta_seleccionada(ruta_resultado), 0)

        _estado = {}

        class _DelegadoPicker:
            @protocol("UIDocumentPickerDelegate")
            def documentPicker_didPickDocumentsAtURLs_(self, controller, urls):
                try:
                    if urls is None or urls.count() == 0:
                        responder(None)
                        return
                    url = urls.objectAtIndex_(0)
                    accedido = False
                    try:
                        accedido = bool(url.startAccessingSecurityScopedResource())
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        ns_path = _prop(url, "path")
                        raw_path = ns_path.UTF8String()
                        ruta_origen = raw_path.decode("utf-8") if isinstance(raw_path, bytes) else str(raw_path)
                        nombre = os.path.basename(ruta_origen) or "partitura_importada.mxl"
                        app = MDApp.get_running_app()
                        destino_dir = app.user_data_dir if app else os.path.expanduser("~/Documents")
                        os.makedirs(destino_dir, exist_ok=True)
                        ruta_destino = os.path.join(destino_dir, nombre)
                        if os.path.abspath(ruta_origen) != os.path.abspath(ruta_destino):
                            shutil.copy2(ruta_origen, ruta_destino)
                        responder(ruta_destino)
                    finally:
                        if accedido:
                            try:
                                url.stopAccessingSecurityScopedResource()
                            except Exception:  # noqa: BLE001
                                pass
                except Exception as err:  # noqa: BLE001
                    print(f"[Wynik] Error importando partitura en iOS: {err}")
                    responder(None)
                finally:
                    _estado.clear()

            @protocol("UIDocumentPickerDelegate")
            def documentPickerWasCancelled_(self, controller):
                _estado.clear()
                responder(None)

        tipos = NSArray.arrayWithObject_(objc_str("public.item"))
        picker = UIDocumentPickerViewController.alloc().initWithDocumentTypes_inMode_(tipos, 0)
        delegado = _DelegadoPicker()
        _estado["delegado"] = delegado
        _estado["picker"] = picker
        picker.delegate = delegado

        app_ios = UIApplication.sharedApplication()
        ventana = _prop(app_ios, "keyWindow")
        if ventana is None:
            ventanas = _prop(app_ios, "windows")
            if ventanas is not None and ventanas.count() > 0:
                ventana = ventanas.objectAtIndex_(0)
        root_vc = _prop(ventana, "rootViewController")
        while _prop(root_vc, "presentedViewController") is not None:
            root_vc = _prop(root_vc, "presentedViewController")
        root_vc.presentViewController_animated_completion_(picker, True, None)
        return True
    except Exception as error:  # noqa: BLE001
        print(f"[Wynik] No se pudo abrir el selector nativo iOS: {error}")
        return False


def _filtros_selector_archivo(permitir_omr: Optional[bool] = None) -> tuple[list[str], str]:
    """Devuelve (filtros, mensaje) para el selector de archivos según soporte OMR."""
    from servicios.omr_service import filtros_selector_partitura
    return filtros_selector_partitura(permitir_omr=permitir_omr)


def abrir_selector_de_archivo(callback_ruta_seleccionada: Callable[[Optional[str]], None]) -> None:
    """
    Abre el selector de archivos MusicXML (.xml, .musicxml, .mxl) y, en escritorio con
    Audiveris disponible, también PDF e imágenes.
    Llama a `callback_ruta_seleccionada` con la ruta absoluta o None si se cancela.
    """
    from kivy.utils import platform
    if platform == "android":
        if _abrir_selector_android(callback_ruta_seleccionada):
            return
    elif platform == "ios":
        if _abrir_selector_ios(callback_ruta_seleccionada):
            return

    from kivy.core.window import Window
    from kivy.metrics import dp
    from kivy.uix.filechooser import FileChooserListView

    from .componentes import Superficie

    ruta_inicial = os.path.expanduser("~")
    if platform == "android":
        for pos in ("/storage/emulated/0/Download", "/storage/emulated/0/Documents", "/sdcard/Download", "/sdcard"):
            if os.path.isdir(pos):
                ruta_inicial = pos
                break
    elif platform == "ios":
        docs = os.path.expanduser("~/Documents")
        if os.path.isdir(docs):
            ruta_inicial = docs
        else:
            from kivymd.app import MDApp
            app = MDApp.get_running_app()
            if app and os.path.isdir(app.user_data_dir):
                ruta_inicial = app.user_data_dir

    filtros, mensaje_selector = _filtros_selector_archivo()
    elegido = {"ruta": None, "hecho": False}
    panel = Superficie(size_hint_y=None, height=min(dp(380), max(dp(160), Window.height * 0.5)),
                       padding=dp(6), fondo=list(tema.TINTA), borde=list(tema.TINTA), radio=dp(14))
    selector = FileChooserListView(filters=filtros, path=ruta_inicial)
    panel.add_widget(selector)

    def aceptar():
        seleccion = selector.selection
        elegido["ruta"] = seleccion[0] if seleccion else None

    def cerrar():
        if not elegido["hecho"]:
            elegido["hecho"] = True
            callback_ruta_seleccionada(elegido["ruta"])

    vista = mostrar_dialogo("Importar partitura", mensaje_selector,
                            icono="file-music-outline",
                            botones=(("Cancelar", "texto", None), ("Abrir", "primario", aceptar)),
                            contenido=panel, ancho_max_dp=640, al_cerrar=cerrar)

    def doble_toque(_selector, seleccion, _toque):
        if seleccion:
            elegido["ruta"] = seleccion[0]
            vista.dismiss()
    selector.bind(on_submit=doble_toque)


MENSAJE_BIENVENIDA = (
    "Bienvenido, muchas gracias por probar Wynik. Wynik aún se encuentra en desarrollo, "
    "así que si encuentras errores o tienes ideas para implementar puedes enviarlos al correo: "
    "wynikapp@gmail.com.\n\n"
    "Aún no contamos con presencia en tiendas de aplicaciones, por lo que no tenemos firmas "
    "de aplicaciones; esto quiere decir que al instalar la app (en Android) o ejecutar la app "
    "en otras plataformas (Linux, Windows, Mac) pueden saltar mensajes de advertencia por "
    "origen desconocido.\n\n"
    "La app no se conecta al Wi-Fi, por lo que no envía datos, y también tenemos nuestro "
    "repositorio de la app público para que cualquiera pueda inspeccionarlo; el enlace es: "
    "https://github.com/MansillsRich/Wynik-app."
)


MENSAJE_AYUDA_IMPORTACION = (
    "Si estás usando la versión de escritorio de Wynik (Linux, Windows o Mac), puedes usar "
    "otros tipos de archivos para cargar partituras en vez de solo archivos MusicXML: puedes "
    "cargar partituras en PDF o imágenes. La calidad del traspaso depende de la calidad del "
    "formato; recomendamos fuertemente que, si usarás esta función, sea con PDF en alta "
    "calidad para así traspasar la mayor parte de las notas correctamente. Si la calidad del "
    "PDF o imagen es baja, provocará errores en el traspaso de notas.\n\n"
    "Si eres usuario de Android (celular), solo puedes cargar archivos MusicXML debido a las "
    "limitaciones de código; la forma más fácil es buscar en la web: «[Nombre canción] "
    "partitura [Instrumento] xml» o «musicxml»."
)


def _mostrar_aviso_con_casilla(
    titulo: str,
    mensaje: str,
    icono: str,
    al_confirmar: Callable[[bool], None],
    al_cerrar_sin_confirmar: Optional[Callable[[bool], None]] = None,
    ancho_max_dp: float = 520,
) -> None:
    """Muestra un diálogo informativo con casilla 'No volver a mostrar' y botón 'Entiendo'."""
    from kivy.metrics import dp, sp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.checkbox import CheckBox

    from .componentes import Etiqueta

    fila = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(40))
    casilla = CheckBox(active=False, size_hint=(None, None), size=(dp(32), dp(32)),
                       pos_hint={"center_y": 0.5}, color=tema.PRIMARIO)
    etiqueta = Etiqueta(text="No volver a mostrar", font_size=sp(tema.T_SECUNDARIO),
                        color=tema.TINTA, pos_hint={"center_y": 0.5})
    fila.add_widget(casilla)
    fila.add_widget(etiqueta)

    notificado = {"hecho": False}

    def confirmar():
        if not notificado["hecho"]:
            notificado["hecho"] = True
            al_confirmar(bool(casilla.active))

    def cerrar():
        if not notificado["hecho"]:
            notificado["hecho"] = True
            cb = al_cerrar_sin_confirmar or al_confirmar
            cb(bool(casilla.active))

    mostrar_dialogo(
        titulo,
        mensaje,
        icono=icono,
        botones=(("Entiendo", "primario", confirmar),),
        contenido=fila,
        ancho_max_dp=ancho_max_dp,
        al_cerrar=cerrar,
    )


def mostrar_bienvenida(al_confirmar: Callable[[bool], None]) -> None:
    """Muestra el aviso inicial de bienvenida con casilla 'No volver a mostrar'."""
    _mostrar_aviso_con_casilla(
        "Bienvenido a Wynik",
        MENSAJE_BIENVENIDA,
        "music-circle-outline",
        al_confirmar,
    )


def mostrar_ayuda_importacion(al_confirmar: Callable[[bool], None]) -> None:
    """Muestra la guía de formatos al abrir archivos, con casilla 'No volver a mostrar'."""
    _mostrar_aviso_con_casilla(
        "Importar partituras",
        MENSAJE_AYUDA_IMPORTACION,
        "file-music-outline",
        al_confirmar,
        al_cerrar_sin_confirmar=lambda _marcado: None,
    )
