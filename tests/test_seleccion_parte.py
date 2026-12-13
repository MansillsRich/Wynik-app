"""Pruebas unitarias para la selección de parte en partituras multiparte."""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock


_MUSICXML_MULTIPARTE = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list>
    <score-part id="P1"><part-name>Voice</part-name></score-part>
    <score-part id="P2"><part-name>Piano</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <note><rest/><duration>4</duration></note>
    </measure>
    <measure number="2">
      <note><pitch><step>A</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
      <note><pitch><step>B</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
    </measure>
  </part>
  <part id="P2">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
    </measure>
    <measure number="2">
      <note><pitch><step>G</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note>
    </measure>
  </part>
</score-partwise>
"""


def _cargar_wynik_app_headless():
    raiz = Path(__file__).resolve().parent.parent

    class _FakeProperty:
        def __init__(self, default=None, **_kwargs):
            self.default = default
            self.name = None

        def __set_name__(self, _owner, name):
            self.name = name

        def __get__(self, instance, _owner):
            if instance is None:
                return self
            val = instance.__dict__.get(self.name, self.default)
            if isinstance(val, (list, dict)):
                return instance.__dict__.setdefault(self.name, val.copy())
            return val

        def __set__(self, instance, value):
            instance.__dict__[self.name] = value

    class _FakeMDApp:
        def __init__(self, **_kwargs):
            self.root = None
            self.theme_cls = types.SimpleNamespace(
                theme_style="Light",
                primary_palette="Teal",
                accent_palette="Amber",
            )

    kivy_mod = types.ModuleType("kivy")
    kivy_clock = types.ModuleType("kivy.clock")
    kivy_clock.Clock = types.SimpleNamespace(
        schedule_once=lambda fn, _dt=0: None,
        schedule_interval=lambda fn, _dt=0: None,
    )
    kivy_core = types.ModuleType("kivy.core")
    kivy_core_audio = types.ModuleType("kivy.core.audio")
    kivy_core_audio.SoundLoader = types.SimpleNamespace(load=lambda _p: None)
    kivy_lang = types.ModuleType("kivy.lang")
    kivy_lang.Builder = types.SimpleNamespace(load_file=lambda _p: None)
    kivy_props = types.ModuleType("kivy.properties")
    for _pname in (
        "BooleanProperty",
        "DictProperty",
        "ListProperty",
        "NumericProperty",
        "ObjectProperty",
        "StringProperty",
    ):
        setattr(kivy_props, _pname, _FakeProperty)
    kivy_utils = types.ModuleType("kivy.utils")
    kivy_utils.platform = "linux"
    kivy_metrics = types.ModuleType("kivy.metrics")
    kivy_metrics.dp = lambda x: x
    kivymd_mod = types.ModuleType("kivymd")
    kivymd_app = types.ModuleType("kivymd.app")
    kivymd_app.MDApp = _FakeMDApp

    vistas_pkg = types.ModuleType("vistas")
    vistas_pkg.__path__ = [str(raiz / "vistas")]
    vistas_screens = types.ModuleType("vistas.screens")
    for _sname in (
        "MenuScreen",
        "AfinadorScreen",
        "ElegirPartituraScreen",
        "AjustesInicioScreen",
        "InterpreteScreen",
        "AjustesScreen",
        "ProgresoScreen",
        "PartituraSimpleScreen",
    ):
        setattr(vistas_screens, _sname, type(_sname, (), {}))
    vistas_widgets = types.ModuleType("vistas.widgets")
    for _wname in ("PartituraWidget", "GuiaInstrumentoWidget", "PartituraSimpleWidget"):
        setattr(vistas_widgets, _wname, type(_wname, (), {}))
    vistas_dialogs = types.ModuleType("vistas.dialogs")
    vistas_dialogs.abrir_selector_de_archivo = lambda _cb: None

    stubs = {
        "kivy": kivy_mod,
        "kivy.clock": kivy_clock,
        "kivy.core": kivy_core,
        "kivy.core.audio": kivy_core_audio,
        "kivy.lang": kivy_lang,
        "kivy.properties": kivy_props,
        "kivy.utils": kivy_utils,
        "kivy.metrics": kivy_metrics,
        "kivymd": kivymd_mod,
        "kivymd.app": kivymd_app,
        "vistas": vistas_pkg,
        "vistas.screens": vistas_screens,
        "vistas.widgets": vistas_widgets,
        "vistas.dialogs": vistas_dialogs,
    }

    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("vistas.app_parte_test", str(raiz / "vistas" / "app.py"))
        modulo = importlib.util.module_from_spec(spec)
        modulo.__package__ = "vistas"
        sys.modules["vistas.app_parte_test"] = modulo
        try:
            spec.loader.exec_module(modulo)
            return modulo.WynikApp, stubs
        finally:
            sys.modules.pop("vistas.app_parte_test", None)


class TestSeleccionParte(unittest.TestCase):
    def test_seleccionar_parte_actualiza_notas_y_reinicia_guia(self):
        WynikApp, stubs = _cargar_wynik_app_headless()
        with tempfile.TemporaryDirectory() as tmp:
            ruta_xml = os.path.join(tmp, "multiparte.musicxml")
            with open(ruta_xml, "w", encoding="utf-8") as fh:
                fh.write(_MUSICXML_MULTIPARTE)

            with mock.patch.dict(sys.modules, stubs):
                app = WynikApp()
                app._inicializar_estado()
                cargado = app._cargar_partitura(ruta_xml, agregar=False, registrar_analitica=False)
                self.assertTrue(cargado)
                self.assertTrue(app.partitura_multiparte)
                self.assertEqual(app.parte_seleccionada_id, "P1")
                self.assertEqual([p["id"] for p in app.partes_disponibles], ["P1", "P2"])
                self.assertEqual(len(app.notas_partitura), 2)
                self.assertEqual(app.notas_partitura[0]["nombre"], "A4")

                # Simulamos que había un sonido guía cargado para P1
                sonido_falso = mock.MagicMock()
                app.sonido_guia = sonido_falso
                app.reproductor = mock.MagicMock()
                app._timbre_cargado = "piano"

                # Cambiamos a P2 (Piano)
                cambiado = app.seleccionar_parte("P2")
                self.assertTrue(cambiado)
                self.assertEqual(app.parte_seleccionada_id, "P2")
                self.assertEqual(len(app.notas_partitura), 3)
                self.assertEqual(app.notas_partitura[0]["nombre"], "C4")
                sonido_falso.stop.assert_called_once()
                sonido_falso.unload.assert_called_once()
                self.assertIsNone(app.sonido_guia)
                self.assertIsNone(app.reproductor)
                self.assertIsNone(app._timbre_cargado)

                # Casos borde: misma parte o parte inexistente
                self.assertFalse(app.seleccionar_parte("P2"))
                self.assertFalse(app.seleccionar_parte("P99"))

                # Al recargar la misma ruta en la sesión, recuerda P2
                app._cargar_partitura(ruta_xml, agregar=False, registrar_analitica=False)
                self.assertEqual(app.parte_seleccionada_id, "P2")

    def test_saltar_silencio_inicial_en_guia(self):
        import struct
        import wave
        from servicios.audio_service import duracion_wav, generar_guia

        notas = [
            {"frecuencia_hz": 440.0, "inicio_s": 5.0, "duracion_s": 0.5, "offset_beats": 10.0, "duracion_beats": 1.0},
            {"frecuencia_hz": 493.88, "inicio_s": 5.5, "duracion_s": 0.5, "offset_beats": 11.0, "duracion_beats": 1.0},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ruta_wav = os.path.join(tmp, "guia_sin_silencio.wav")
            res = generar_guia(
                notas,
                ruta_wav,
                duracion_total_s=6.0,
                timbre="seno",
                saltar_silencio_inicial=True,
            )
            self.assertEqual(res, ruta_wav)
            self.assertAlmostEqual(duracion_wav(ruta_wav), 1.0, places=2)
            with wave.open(ruta_wav, "rb") as wf:
                raw = wf.readframes(int(wf.getframerate() * 0.2))
                muestras = struct.unpack(f"<{len(raw) // 2}h", raw)
                self.assertGreater(max(abs(x) for x in muestras), 1000)


if __name__ == "__main__":
    unittest.main()
