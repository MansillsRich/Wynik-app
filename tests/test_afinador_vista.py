"""Pruebas de integración ligera para la vista dedicada del afinador de guitarra (Fase 2)."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from audio.afinador import ConfiguracionAfinador, LecturaAfinador
from tests.test_seleccion_parte import _cargar_wynik_app_headless


class _CapturaFalsa:
    def __init__(self):
        self.abierta = False
        self.cerrada = False
        self.cola = self

    def vaciar(self):
        pass

    def abrir(self):
        self.abierta = True

    def cerrar(self):
        self.cerrada = True
        self.abierta = False


class _PanelFalso:
    def __init__(self):
        self.abierto = False
        self.captura = None
        self.soltada = False
        self.cerrado = False

    def abrir(self):
        self.abierto = True

    def tomar_captura(self, captura):
        self.captura = captura

    def soltar_captura(self, _estado="no_disponible"):
        self.captura = None
        self.soltada = True

    def cerrar(self):
        self.abierto = False
        self.captura = None
        self.cerrado = True


def _cargar_afinador_widget_headless():
    """Carga `vistas/widgets/afinador_widget.py` sin inicializar ventana OpenGL/SDL."""
    raiz = Path(__file__).resolve().parents[1]

    class _Prop:
        def __init__(self, default=None, **_kw):
            self.default = default
            self.name = None

        def __set_name__(self, _owner, name):
            self.name = name

        def __get__(self, inst, _owner=None):
            if inst is None:
                return self
            if self.name not in inst.__dict__:
                val = self.default
                if isinstance(val, list):
                    val = list(val)
                elif isinstance(val, dict):
                    val = dict(val)
                inst.__dict__[self.name] = val
            return inst.__dict__[self.name]

        def __set__(self, inst, value):
            inst.__dict__[self.name] = value
            for cb in inst._bindings.get(self.name, ()):
                cb(inst, value)

    class _CanvasFalso:
        def clear(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    class _WidgetBase:
        def __init__(self, **kwargs):
            self._bindings = {}
            self.canvas = _CanvasFalso()
            self.pos = kwargs.pop("pos", (0.0, 0.0))
            self.size = kwargs.pop("size", (360.0, 320.0))
            for k, v in kwargs.items():
                setattr(self, k, v)

        @property
        def x(self):
            return self.pos[0]

        @property
        def y(self):
            return self.pos[1]

        @property
        def width(self):
            return self.size[0]

        @property
        def height(self):
            return self.size[1]

        @property
        def top(self):
            return self.y + self.height

        @property
        def center_x(self):
            return self.x + self.width / 2.0

        @property
        def center_y(self):
            return self.y + self.height / 2.0

        def bind(self, **kwargs):
            for prop, cb in kwargs.items():
                self._bindings.setdefault(prop, []).append(cb)

        def collide_point(self, px, py):
            return self.x <= px <= self.x + self.width and self.y <= py <= self.y + self.height

        def on_touch_down(self, _touch):
            return False

        def _redibujar(self, *_args):
            pass

    class _EventoFalso:
        def cancel(self):
            pass

    kivy_mod = types.ModuleType("kivy")
    kivy_clock = types.ModuleType("kivy.clock")
    kivy_clock.Clock = types.SimpleNamespace(
        schedule_interval=lambda *_a, **_kw: _EventoFalso(),
        schedule_once=lambda *_a, **_kw: _EventoFalso(),
    )
    kivy_graphics = types.ModuleType("kivy.graphics")
    for _g in ("Color", "Ellipse", "Line", "Mesh", "RoundedRectangle", "Triangle"):
        setattr(kivy_graphics, _g, lambda *_a, **_kw: None)
    kivy_metrics = types.ModuleType("kivy.metrics")
    kivy_metrics.dp = lambda v: float(v)
    kivy_metrics.sp = lambda v: float(v)
    kivy_props = types.ModuleType("kivy.properties")
    for _p in ("BooleanProperty", "ListProperty", "NumericProperty", "ObjectProperty", "StringProperty"):
        setattr(kivy_props, _p, _Prop)
    kivy_uix = types.ModuleType("kivy.uix")
    kivy_uix_behaviors = types.ModuleType("kivy.uix.behaviors")
    kivy_uix_behaviors.ButtonBehavior = type("ButtonBehavior", (), {})
    kivy_uix_widget = types.ModuleType("kivy.uix.widget")
    kivy_uix_widget.Widget = _WidgetBase

    vistas_pkg = types.ModuleType("vistas")
    vistas_pkg.__path__ = [str(raiz / "vistas")]
    import importlib
    tema_spec = importlib.util.spec_from_file_location("vistas.tema", str(raiz / "vistas" / "tema.py"))
    tema_mod = importlib.util.module_from_spec(tema_spec)
    tema_spec.loader.exec_module(tema_mod)

    vistas_comp = types.ModuleType("vistas.componentes")
    vistas_comp.MedidorCents = _WidgetBase
    vistas_comp.Opcion = _WidgetBase
    vistas_comp.Superficie = _WidgetBase

    vistas_widgets = types.ModuleType("vistas.widgets")
    vistas_widgets.__path__ = [str(raiz / "vistas" / "widgets")]
    vistas_dibujo = types.ModuleType("vistas.widgets.dibujo")
    vistas_dibujo.texto = lambda *_a, **_kw: None

    stubs = {
        "kivy": kivy_mod,
        "kivy.clock": kivy_clock,
        "kivy.graphics": kivy_graphics,
        "kivy.metrics": kivy_metrics,
        "kivy.properties": kivy_props,
        "kivy.uix": kivy_uix,
        "kivy.uix.behaviors": kivy_uix_behaviors,
        "kivy.uix.widget": kivy_uix_widget,
        "vistas": vistas_pkg,
        "vistas.tema": tema_mod,
        "vistas.componentes": vistas_comp,
        "vistas.widgets": vistas_widgets,
        "vistas.widgets.dibujo": vistas_dibujo,
    }

    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location(
            "vistas.widgets.afinador_widget_headless",
            str(raiz / "vistas" / "widgets" / "afinador_widget.py"),
        )
        modulo = importlib.util.module_from_spec(spec)
        modulo.__package__ = "vistas.widgets"
        spec.loader.exec_module(modulo)
    return modulo


class TestAfinadorVistaLogica(unittest.TestCase):
    """Verifica el ciclo de vida del micrófono, navegación y KV sin abrir ventana gráfica."""

    def test_kv_contiene_pantalla_afinador_y_accesos(self):
        kv = (Path(__file__).resolve().parents[1] / "vistas" / "wynik.kv").read_text(encoding="utf-8")
        self.assertIn("<AfinadorScreen>:", kv)
        self.assertIn("AfinadorScreen:", kv)
        self.assertIn("MedidorAfinador:", kv)
        self.assertIn("ClavijeroGuitarraWidget:", kv)
        self.assertIn("SwitchAutoAfinador:", kv)
        self.assertIn("app.abrir_afinador()", kv)
        self.assertIn("app.abrir_menu_afinacion(self)", kv)
        # En Ajustes ya no debe existir un AfinadorWidget embebido duplicado
        self.assertNotIn("id: panel_afinador\n", kv)

    def test_ciclo_vida_microfono_entrar_y_salir_afinador(self):
        WynikApp, _stubs = _cargar_wynik_app_headless()
        app = WynikApp()
        app._inicializar_estado()
        app._con_interfaz = False

        panel = _PanelFalso()
        captura = _CapturaFalsa()
        app.fabrica_captura = lambda: captura

        pantalla_afinador = mock.Mock()
        pantalla_afinador.ids = {"panel_afinador_vista": panel}
        root = mock.Mock()
        root.current = "menu"
        root.transition = None
        root.get_screen.return_value = pantalla_afinador
        app.root = root

        with mock.patch.dict(sys.modules, _stubs):
            app.abrir_afinador()
            self.assertEqual(root.current, "afinador")
            self.assertEqual(app._pantalla_antes_afinador, "menu")

            app.entrar_afinador()
            self.assertTrue(panel.abierto)
            self.assertTrue(captura.abierta)
            self.assertIs(panel.captura, captura)

            app.change_screen("menu")
            self.assertEqual(root.current, "menu")
            self.assertTrue(panel.cerrado)
            self.assertTrue(captura.cerrada)
            self.assertIsNone(app._captura_afinador)

    def test_atras_desde_afinador_vuelve_a_ajustes_si_vino_de_ajustes(self):
        WynikApp, _stubs = _cargar_wynik_app_headless()
        app = WynikApp()
        app._inicializar_estado()
        app._con_interfaz = False

        root = mock.Mock()
        root.current = "ajustes"
        root.transition = None
        app.root = root

        app.abrir_afinador()
        self.assertEqual(root.current, "afinador")
        self.assertEqual(app._pantalla_antes_afinador, "ajustes")

        app.atras()
        self.assertEqual(root.current, "ajustes")

    def test_cambiar_afinacion_actualiza_texto_corto(self):
        WynikApp, _stubs = _cargar_wynik_app_headless()
        app = WynikApp()
        app._inicializar_estado()
        app._guardar_ajustes = lambda inmediato=False: None

        app.cambiar_afinacion("re_grave")
        self.assertEqual(app.texto_afinacion_corta, "Drop D")
        app.cambiar_afinacion("medio_tono_abajo")
        self.assertEqual(app.texto_afinacion_corta, "Medio tono abajo")
        app.cambiar_afinacion("re_abierta")
        self.assertEqual(app.texto_afinacion_corta, "Re abierta")
        app.cambiar_afinacion("estandar")
        self.assertEqual(app.texto_afinacion_corta, "Estándar")


class TestAfinadorWidgetEstados(unittest.TestCase):
    """Prueba estados del widget, aros verdes persistentes, AUTO/manual y clavijero 3+3."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _cargar_afinador_widget_headless()

    def test_etiqueta_nota_sin_octava(self):
        _etiqueta_nota = self.mod._etiqueta_nota
        self.assertEqual(_etiqueta_nota("E2"), "E")
        self.assertEqual(_etiqueta_nota("E♭2"), "E♭")
        self.assertEqual(_etiqueta_nota("F♯3"), "F♯")
        self.assertEqual(_etiqueta_nota("—"), "—")

    def test_estados_auto_manual_y_aros_verdes_persistentes(self):
        widget = self.mod.AfinadorWidget()
        widget.abrir()
        self.addCleanup(widget.cerrar)

        self.assertTrue(widget.modo_auto)
        self.assertIsNone(widget.manual)
        self.assertEqual(widget.cuerdas_afinadas, [])

        # Simular cuerda 4 afinada en modo AUTO
        lectura_d = LecturaAfinador(estado="afinada", cuerda=4, frecuencia=146.83, desviacion=1.1)
        widget._marcar_cuerda_afinada(4)
        widget._mostrar(lectura_d, ConfiguracionAfinador("estandar"))
        self.assertTrue(widget.afinada)
        self.assertEqual(widget.nota_corta, "D")
        self.assertEqual(widget.cuerdas_afinadas, [4])

        # Simular cuerda 5 afinada: la 4 debe persistir en cuerdas_afinadas
        widget._marcar_cuerda_afinada(5)
        self.assertEqual(widget.cuerdas_afinadas, [4, 5])

        # Alternar AUTO -> modo manual
        widget.alternar_auto()
        self.assertFalse(widget.modo_auto)
        self.assertIsNotNone(widget.manual)

        # Seleccionar cuerda 6 manualmente
        widget.seleccionar(6)
        self.assertFalse(widget.modo_auto)
        self.assertEqual(widget.manual, 6)
        self.assertEqual(widget.cuerda, 6)

        # Cambiar afinación a Drop D actualiza notas y limpia aros persistentes
        widget.afinacion = "re_grave"
        self.assertEqual(widget.notas_cuerdas[5], "D2")
        self.assertEqual(widget.cuerdas_afinadas, [])

    def test_clavijero_distribucion_3_mas_3_y_zonas_toque(self):
        clavijero = self.mod.ClavijeroGuitarraWidget(pos=(0, 0), size=(360, 320))
        clavijero._redibujar()

        # Deben existir zonas táctiles para las 6 cuerdas
        self.assertEqual(set(clavijero._zonas_toque.keys()), {1, 2, 3, 4, 5, 6})

        # Lado izquierdo: 4 (arriba), 5 (medio), 6 (abajo); derecho: 3, 2, 1
        centros_btn = {n: zonas[-1][:2] for n, zonas in clavijero._zonas_toque.items()}
        self.assertLess(centros_btn[4][0], clavijero.center_x)
        self.assertLess(centros_btn[5][0], clavijero.center_x)
        self.assertLess(centros_btn[6][0], clavijero.center_x)
        self.assertGreater(centros_btn[3][0], clavijero.center_x)
        self.assertGreater(centros_btn[2][0], clavijero.center_x)
        self.assertGreater(centros_btn[1][0], clavijero.center_x)
        self.assertGreater(centros_btn[4][1], centros_btn[5][1])
        self.assertGreater(centros_btn[5][1], centros_btn[6][1])
        self.assertGreater(centros_btn[3][1], centros_btn[2][1])
        self.assertGreater(centros_btn[2][1], centros_btn[1][1])

        # Hit-test exacto sobre cada botón circular
        for cuerda, (bx, by) in centros_btn.items():
            self.assertEqual(clavijero.cuerda_en_punto(bx, by), cuerda)

    def test_clavijero_y_dial_responsivos_movil_y_escritorio(self):
        clavijero = self.mod.ClavijeroGuitarraWidget(pos=(20, 40), size=(340, 280))
        pulsadas = []
        clavijero.al_pulsar_cuerda = pulsadas.append

        for tam in ((340, 280), (540, 480)):
            clavijero.size = tam
            clavijero._redibujar()
            for cuerda in range(1, 7):
                bx, by, _br = clavijero._zonas_toque[cuerda][-1]
                self.assertTrue(clavijero.collide_point(bx, by))
                touch = types.SimpleNamespace(pos=(bx, by))
                self.assertTrue(clavijero.on_touch_down(touch))
            self.assertEqual(pulsadas[-6:], [1, 2, 3, 4, 5, 6])

        dial = self.mod.MedidorAfinador(pos=(0, 0), size=(360, 250))
        for tam in ((360, 250), (560, 460)):
            dial.size = tam
            cx, cy, radio = dial.geometria()
            self.assertAlmostEqual(cx, dial.center_x)
            self.assertGreater(radio, 55.0)
            self.assertGreaterEqual(cy, dial.y)
            self.assertLess(cy + radio, dial.top)


if __name__ == "__main__":
    unittest.main()
