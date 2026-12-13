"""Graba muestras reales de guitarra (WAV mono PCM 16-bit) para diagnosticar el afinador.

Guarda los archivos en `ejemplos/afinador_real/` (carpeta ignorada por `.gitignore`),
usando el mismo micrófono y frecuencia de muestreo que utiliza Wynik mediante `sounddevice`.

Uso:
    .venv/bin/python scripts/grabar_muestras_afinador.py
"""

from __future__ import annotations

import math
import os
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

CARPETA_SALIDA = Path("ejemplos") / "afinador_real"
DURACION_S = 4.0

CUERDAS = [
    ("6_E2", "6.ª cuerda (Mi grave - E2)"),
    ("5_A2", "5.ª cuerda (La - A2)"),
    ("4_D3", "4.ª cuerda (Re - D3)"),
    ("3_G3", "3.ª cuerda (Sol - G3)"),
    ("2_B3", "2.ª cuerda (Si - B3)"),
    ("1_E4", "1.ª cuerda (Mi aguda - E4)"),
]


def _guardar_wav(ruta: Path, muestras: np.ndarray, sr: int) -> None:
    pcm = (np.clip(muestras, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(ruta), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _pico_dbfs(muestras: np.ndarray) -> float:
    pico = float(np.max(np.abs(muestras))) if muestras.size else 0.0
    if pico <= 1e-12:
        return -120.0
    return 20.0 * math.log10(pico)


def _grabar_toma(nombre_archivo: str, descripcion: str, sr: int) -> None:
    ruta = CARPETA_SALIDA / f"{nombre_archivo}.wav"
    while True:
        input(f"\nPresiona ENTER y toca la {descripcion} (déjala sonar {DURACION_S:.0f}s)...")
        print("  Grabando...")
        audio = sd.rec(int(DURACION_S * sr), samplerate=sr, channels=1, dtype="float32")
        sd.wait()
        canal = audio[:, 0]
        pico = _pico_dbfs(canal)
        _guardar_wav(ruta, canal, sr)
        aviso = ""
        if pico > -1.0:
            aviso = "  [AVISO: señal muy alta / posible saturación]"
        elif pico < -42.0:
            aviso = "  [AVISO: señal muy baja, acércate un poco al micrófono]"
        print(f"  Guardado: {ruta} ({sr} Hz, pico {pico:.1f} dBFS){aviso}")
        opcion = input("  [ENTER] continuar | [r] repetir esta toma: ").strip().lower()
        if opcion != "r":
            return


def main() -> None:
    os.makedirs(CARPETA_SALIDA, exist_ok=True)
    dispositivo = sd.query_devices(kind="input")
    sr = int(dispositivo["default_samplerate"])
    print(f"Micrófono activo: {dispositivo['name']} ({sr} Hz)")
    print(f"Carpeta de salida: {CARPETA_SALIDA.resolve()}")
    print("Consejo: silencia las demás cuerdas antes de cada toma y deja sonar la cuerda limpia.")

    for archivo, descripcion in CUERDAS:
        _grabar_toma(archivo, descripcion, sr)

    print("\nOpcional: puedes grabar tomas extra con alguna cuerda desafinada a propósito")
    print("(ej. escribe '6_E2_grave' o '5_A2_aguda', o presiona ENTER para terminar).")
    while True:
        extra = input("\nNombre de toma extra (o ENTER para salir): ").strip()
        if not extra:
            break
        nombre_limpio = "".join(c if c.isalnum() or c in "-_" else "_" for c in extra)
        _grabar_toma(nombre_limpio, f"toma extra '{nombre_limpio}'", sr)

    print(f"\nListo. Archivos guardados en: {CARPETA_SALIDA}")


if __name__ == "__main__":
    main()
