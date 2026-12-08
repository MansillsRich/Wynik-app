#!/usr/bin/env bash
# =============================================================================
# Wynik — Script de preparación de proyecto Xcode para iOS (kivy-ios)
# =============================================================================
# Uso en macOS (desde cualquier carpeta):
#   bash scripts/preparar_xcode_ios.sh [RUTA_BUILD_SIN_ESPACIOS]
#
# Ejemplo:
#   bash scripts/preparar_xcode_ios.sh "$HOME/Documents/Projects/wynik-ios-build"
#
# Requisitos previos en macOS:
#   - Xcode instalado con SDK de iOS + MetalToolchain (`xcodebuild -downloadComponent MetalToolchain`)
#   - Homebrew con: `brew install autoconf automake libtool pkg-config cmake`
#   - Python 3.12 instalado (`brew install python@3.12`)
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BUILD_DIR="${1:-${HOME}/Documents/Projects/wynik-ios-build}"
BUNDLE_ID="${WYNIK_IOS_BUNDLE_ID:-com.richardmansilla.wynik.app}"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3.12 || command -v python3)}"

echo "==> App Wynik : ${APP_DIR}"
echo "==> Build iOS : ${BUILD_DIR}"
echo "==> Bundle ID : ${BUNDLE_ID}"
echo "==> Python    : ${PYTHON_BIN}"

mkdir -p "${BUILD_DIR}"
cd "${BUILD_DIR}"

if [ ! -d ".venv" ]; then
    echo "==> Creando entorno virtual para kivy-ios..."
    "${PYTHON_BIN}" -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "==> Instalando kivy-ios y Cython 0.29.37 (requerido por numpy 1.24.4 en kivy-ios)..."
pip install --upgrade pip
pip install kivy-ios "cython==0.29.37"

echo "==> Ajustando IPHONEOS_DEPLOYMENT_TARGET=15.0 para Xcode moderno..."
python - <<'PYEOF'
import pathlib, kivy_ios
base = pathlib.Path(kivy_ios.__file__).resolve().parent

tc = base / "toolchain.py"
txt = tc.read_text(encoding="utf-8")
txt = txt.replace("-miphonesimulator-version-min=9.0", "-miphonesimulator-version-min=15.0")
txt = txt.replace("-miphoneos-version-min=9.0", "-miphoneos-version-min=15.0")
tc.write_text(txt, encoding="utf-8")

for rel in (
    "recipes/libffi/__init__.py",
    "recipes/sdl2/__init__.py",
    "recipes/sdl2_image/__init__.py",
    "recipes/sdl2_mixer/__init__.py",
    "recipes/sdl2_ttf/__init__.py",
):
    p = base / rel
    if p.is_file():
        s = p.read_text(encoding="utf-8")
        if "IPHONEOS_DEPLOYMENT_TARGET=15.0" not in s:
            s = s.replace('"ONLY_ACTIVE_ARCH=NO",', '"ONLY_ACTIVE_ARCH=NO",\n                "IPHONEOS_DEPLOYMENT_TARGET=15.0",')
            p.write_text(s, encoding="utf-8")
print("Parches de deployment target aplicados.")
PYEOF

echo "==> Compilando recetas nativas con kivy-ios (solo tarda la primera vez)..."
toolchain build python3 kivy pillow numpy materialyoucolor pyobjus audiostream

echo "==> Instalando dependencias Python puras verificadas en el runtime iOS..."
toolchain pip install --no-deps \
    "asyncgui==0.6.3" \
    "asynckivy==0.6.4" \
    "materialshapes==0.3" \
    "kivymd==2.0.0" \
    "chardet==5.2.0" \
    joblib \
    jsonpickle \
    more-itertools \
    webcolors \
    "music21>=9.1,<11"

# KivyMD 2.0.0 requiere materialyoucolor>=3.0 (sin el .so de macOS)
toolchain pip install --force-reinstall --no-deps "materialyoucolor==3.0.4"
rm -f "${BUILD_DIR}/dist/root/python3/lib/python3.11/site-packages/materialyoucolor/quantize/"*.so

# Recortar corpus pesado de music21 para mantener la app liviana en iPhone
rm -rf "${BUILD_DIR}/dist/root/python3/lib/python3.11/site-packages/music21/corpus/"{bach,beethoven,mozart,handel,haydn,monteverdi,palestrina,schubert,schumann,trecento,essenFolksong}

echo "==> Creando / actualizando proyecto Xcode..."
ln -sfn "${APP_DIR}" "${BUILD_DIR}/wynik-src"
if [ ! -d "${BUILD_DIR}/wynik-ios/wynik.xcodeproj" ]; then
    toolchain create Wynik "${BUILD_DIR}/wynik-src"
else
    toolchain update wynik-ios
fi

PBX="${BUILD_DIR}/wynik-ios/wynik.xcodeproj/project.pbxproj"
PLIST="${BUILD_DIR}/wynik-ios/wynik-Info.plist"

echo "==> Configurando project.pbxproj (deployment target 15.0, Bundle ID y exclusiones rsync)..."
python - "${PBX}" "${APP_DIR}" "${BUNDLE_ID}" <<'PYEOF'
import re, sys, pathlib
pbx_path, app_dir, bundle_id = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
s = pbx_path.read_text(encoding="utf-8")
s = re.sub(r"IPHONEOS_DEPLOYMENT_TARGET = [0-9.]+;", "IPHONEOS_DEPLOYMENT_TARGET = 15.0;", s)
s = s.replace("org.kivy.wynik", bundle_id)
excl = (
    "--delete --delete-excluded "
    "--exclude='.venv' --exclude='.git' --exclude='docs' --exclude='tests' "
    "--exclude='__pycache__' --exclude='.cache' --exclude='.pytest_cache' --exclude='.DS_Store'"
)
s = re.sub(
    r'shellScript = "rsync -av[^"]*";',
    f'shellScript = "rsync -av {excl} \\"{app_dir}\\"/ \\"$PROJECT_DIR\\"/YourApp";',
    s,
    count=1,
)
pbx_path.write_text(s, encoding="utf-8")
print("project.pbxproj actualizado.")
PYEOF

echo "==> Configurando permisos obligatorios en ${PLIST}..."
python - "${PLIST}" "${BUNDLE_ID}" <<'PYEOF'
import plistlib, sys, pathlib
plist_path, bundle_id = pathlib.Path(sys.argv[1]), sys.argv[2]
with plist_path.open("rb") as f:
    data = plistlib.load(f)

data["CFBundleIdentifier"] = bundle_id
data["NSMicrophoneUsageDescription"] = (
    "Wynik necesita acceso al micrófono para escuchar tu instrumento y evaluar las notas en tiempo real."
)
data["UIFileSharingEnabled"] = True
data["LSSupportsOpeningDocumentsInPlace"] = True

with plist_path.open("wb") as f:
    plistlib.dump(data, f)
print("wynik-Info.plist actualizado con permisos de micrófono y Archivos.")
PYEOF

# =============================================================================
# REFERENCIA DE PERMISOS OBLIGATORIOS EN Wynik-Info.plist
# =============================================================================
# <key>NSMicrophoneUsageDescription</key>
# <string>Wynik necesita acceso al micrófono para escuchar tu instrumento y evaluar las notas en tiempo real.</string>
# <key>UIFileSharingEnabled</key>
# <true/>
# <key>LSSupportsOpeningDocumentsInPlace</key>
# <true/>
# =============================================================================

echo ""
echo "✅ Proyecto Xcode listo en: ${BUILD_DIR}/wynik-ios/wynik.xcodeproj"
echo "   Ábrelo con: open \"${BUILD_DIR}/wynik-ios/wynik.xcodeproj\""
