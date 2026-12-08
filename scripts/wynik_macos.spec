# -*- mode: python ; coding: utf-8 -*-
"""
Especificación de PyInstaller para empaquetar Wynik como aplicación nativa de macOS (Wynik.app).

Uso desde la raíz de Wynik-app:
    KIVY_DPI=96 KIVY_METRICS_DENSITY=1 KIVY_NO_ARGS=1 .venv/bin/pyinstaller --noconfirm --clean scripts/wynik_macos.spec
"""

import importlib.util
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))


def _pkg_dir(nombre: str) -> str:
    local = os.path.join(ROOT, nombre)
    if os.path.isdir(local):
        return local
    spec = importlib.util.find_spec(nombre)
    if spec is None or not spec.submodule_search_locations:
        raise RuntimeError(f"No se encontró el paquete {nombre}")
    return os.path.abspath(list(spec.submodule_search_locations)[0])


def _listar_submodulos_en_disco(nombre: str, excluir_dirs: tuple[str, ...] = ()) -> list[str]:
    """Descubre submódulos .py sin importar el paquete (soporta __getattr__ lazy y evita abrir ventana Kivy)."""
    base = _pkg_dir(nombre)
    modulos = [nombre]
    excluidos = set(excluir_dirs) | {"__pycache__"}
    for raiz, dirs, archivos in os.walk(base):
        dirs[:] = [d for d in dirs if d not in excluidos and not d.startswith(".")]
        rel_dir = os.path.relpath(raiz, base)
        prefijo = nombre if rel_dir == "." else f"{nombre}.{rel_dir.replace(os.sep, '.')}"
        if rel_dir != "." and "__init__.py" in archivos:
            modulos.append(prefijo)
        for archivo in archivos:
            if archivo.endswith(".py") and archivo != "__init__.py":
                modulos.append(f"{prefijo}.{archivo[:-3]}")
    return sorted(set(modulos))


def _datos_no_py(nombre: str) -> list[tuple[str, str]]:
    """Recoge archivos de datos (.kv, .ttf, .png, .glsl, .json, etc.) sin importar el paquete."""
    base = _pkg_dir(nombre)
    resultado = []
    for raiz, dirs, archivos in os.walk(base):
        dirs[:] = [d for d in dirs if d != "__pycache__" and not d.startswith(".")]
        rel_dir = os.path.relpath(raiz, base)
        destino = nombre if rel_dir == "." else os.path.join(nombre, rel_dir)
        for archivo in archivos:
            if archivo.endswith((".py", ".pyc", ".pyo", ".pyx", ".pxd", ".c", ".h")):
                continue
            resultado.append((os.path.join(raiz, archivo), destino))
    return resultado


datas = [
    (os.path.join(ROOT, "vistas", "wynik.kv"), "vistas"),
    (os.path.join(ROOT, "vistas", "componentes.kv"), "vistas"),
    (os.path.join(ROOT, "vistas", "assets"), os.path.join("vistas", "assets")),
]
datas += _datos_no_py("kivy")
datas += _datos_no_py("kivymd")
datas += collect_data_files("_sounddevice_data")

binaries = []
binaries += collect_dynamic_libs("_sounddevice_data")

hiddenimports = (
    _listar_submodulos_en_disco("nucleo")
    + _listar_submodulos_en_disco("audio")
    + _listar_submodulos_en_disco("servicios")
    + _listar_submodulos_en_disco("vistas")
    + _listar_submodulos_en_disco("kivymd")
    + _listar_submodulos_en_disco(
        "music21",
        excluir_dirs=("corpus", "test", "demos", "ipython21", "alpha"),
    )
    + [
        "sounddevice",
        "_sounddevice_data",
        "kivy.core.audio.audio_sdl2",
        "kivy.core.clipboard.clipboard_sdl2",
        "kivy.core.image.img_pil",
        "kivy.core.image.img_sdl2",
        "kivy.core.text.text_sdl2",
        "kivy.core.window.window_sdl2",
        "kivy.graphics.cgl_backend.cgl_gl",
        "kivy.graphics.cgl_backend.cgl_sdl2",
    ]
)

excludes = [
    "matplotlib",
    "scipy",
    "librosa",
    "pytest",
    "IPython",
    "jupyter",
    "notebook",
    "tkinter",
]

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Wynik",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Wynik",
)

app = BUNDLE(
    coll,
    name="Wynik.app",
    icon=os.path.join(ROOT, "scripts", "Wynik.icns"),
    bundle_identifier="cl.wynik.app",
    info_plist={
        "CFBundleName": "Wynik",
        "CFBundleDisplayName": "Wynik",
        "CFBundleShortVersionString": "1.0.0",
        "CFBundleVersion": "1",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": (
            "Wynik necesita acceso al micrófono para escuchar tu instrumento "
            "y evaluar las notas en tiempo real."
        ),
    },
)
