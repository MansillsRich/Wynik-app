"""Diagnóstico del motor del afinador (`audio/afinador.py`) con WAV reales o señales sintéticas.

Alimenta `MedicionAfinador` con bloques de 1024 muestras, igual que la captura real, y
registra por medición: nivel dBFS, frecuencia YIN cruda, aperiodicidad/confianza,
candidatos subarmónicos (d' en 2τ y 3τ), cuerda elegida, estado y desviación en cents.

Uso:
    .venv/bin/python scripts/diagnostico_afinador.py                 # ejemplos/afinador_real/
    .venv/bin/python scripts/diagnostico_afinador.py archivo.wav -v  # detalle por frame
    .venv/bin/python scripts/diagnostico_afinador.py --sinteticas    # señales sintéticas
    .venv/bin/python scripts/diagnostico_afinador.py --manual        # además, modo manual
    .venv/bin/python scripts/diagnostico_afinador.py --json res.json # resumen en JSON

El número de cuerda esperado se toma del prefijo del nombre del archivo (`6_E2.wav` → 6.ª).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median, pstdev

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from audio.afinador import ConfiguracionAfinador, MedicionAfinador  # noqa: E402
from audio.captura import BloqueAudio  # noqa: E402
from audio.senal import cents  # noqa: E402

TAM_BLOQUE = 1024
CARPETA_REAL = RAIZ / "ejemplos" / "afinador_real"
ESTADOS_CON_ALTURA = {"grave", "aguda", "afinada", "escuchando"}


def leer_wav(ruta: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(ruta), "rb") as wf:
        sr, canales, ancho = wf.getframerate(), wf.getnchannels(), wf.getsampwidth()
        datos = wf.readframes(wf.getnframes())
    if ancho != 2:
        raise ValueError(f"{ruta.name}: solo PCM de 16 bits")
    x = np.frombuffer(datos, dtype="<i2").astype(np.float32) / 32768.0
    if canales > 1:
        x = x.reshape(-1, canales).mean(axis=1)
    return x, sr


@dataclass
class Frame:
    t: float
    nivel: float
    estado: str
    cuerda: int | None
    frecuencia: float | None
    desviacion: float | None
    yin_hz: float = math.nan
    aperiodicidad: float = math.nan
    d_2tau: float = math.nan
    d_3tau: float = math.nan


@dataclass
class Resultado:
    nombre: str
    esperada: int | None
    modo: str
    frames: list[Frame] = field(default_factory=list)

    # --- métricas -------------------------------------------------------
    def _activos(self):
        """Frames desde la primera medición con altura (descarta el silencio inicial)."""
        inicio = next((i for i, f in enumerate(self.frames) if f.cuerda is not None), None)
        return [] if inicio is None else self.frames[inicio:]

    def resumen(self) -> dict:
        frames = self.frames
        activos = self._activos()
        sonando = [f for f in frames if f.nivel >= -50.0]
        con_altura = [f for f in sonando if f.desviacion is not None]
        correctas = [f for f in con_altura if f.cuerda == self.esperada]
        cuerdas = [f.cuerda for f in activos if f.cuerda is not None]
        saltos = sum(1 for a, b in zip(cuerdas, cuerdas[1:]) if a != b)
        erroneas: dict[int, int] = {}
        for f in con_altura:
            if f.cuerda != self.esperada:
                erroneas[f.cuerda] = erroneas.get(f.cuerda, 0) + 1
        perdidas = sum(1 for f in activos if f.nivel >= -50.0 and f.desviacion is None)
        desv = [f.desviacion for f in correctas]
        conf = [1 - f.aperiodicidad for f in sonando if not math.isnan(f.aperiodicidad)]
        primera = next((f.t for f in frames if f.cuerda == self.esperada and f.desviacion is not None), None)
        estados: dict[str, int] = {}
        for f in sonando:
            estados[f.estado] = estados.get(f.estado, 0) + 1
        return {
            "archivo": self.nombre, "modo": self.modo, "esperada": self.esperada,
            "frames_sonando": len(sonando), "con_lectura": len(con_altura),
            "cobertura_pct": 100.0 * len(con_altura) / max(1, len(sonando)),
            "cuerda_correcta_pct": 100.0 * len(correctas) / max(1, len(con_altura)),
            "perdidas_tras_enganche": perdidas, "saltos_de_cuerda": saltos,
            "cuerdas_erroneas": erroneas,
            "cents_mediana": median(desv) if desv else None,
            "cents_desv_tipica": pstdev(desv) if len(desv) > 1 else None,
            "cents_p95_abs": float(np.percentile(np.abs(desv), 95)) if desv else None,
            "confianza_mediana": median(conf) if conf else None,
            "confianza_min": min(conf) if conf else None,
            "primera_lectura_s": primera, "estados": estados,
        }


def analizar(muestras: np.ndarray, sr: int, config: ConfiguracionAfinador, nombre: str,
             esperada: int | None, detalle: bool = False) -> Resultado:
    medicion = MedicionAfinador(sr, config)
    yin = medicion.yin
    resultado = Resultado(nombre, esperada, "manual" if config.cuerda_manual else "auto")
    historial = np.empty(0, dtype=np.float32)
    if detalle:
        print(f"\n== {nombre} ({resultado.modo}) ==")
        print("   t[s]   dBFS  estado        cuerda   Hz(lect)   cents  | YIN Hz   aper   d'(2τ) d'(3τ)")
    for inicio in range(0, len(muestras) - TAM_BLOQUE + 1, TAM_BLOQUE):
        bloque = muestras[inicio:inicio + TAM_BLOQUE]
        historial = np.concatenate((historial, bloque))[-yin.longitud_trama:]
        lectura = medicion.procesar(BloqueAudio(bloque, inicio, inicio / sr, ""))
        if lectura is None:
            continue
        frame = Frame(inicio / sr, lectura.nivel, lectura.estado, lectura.cuerda,
                      lectura.frecuencia, lectura.desviacion)
        diag = getattr(medicion, "diagnostico", None)
        if diag is not None:
            frame.yin_hz = diag.yin_hz
            frame.aperiodicidad = diag.aperiodicidad
            for k, _, d_k, _ in diag.subarmonicos:
                if k == 2:
                    frame.d_2tau = d_k
                elif k == 3:
                    frame.d_3tau = d_k
        elif len(historial) >= yin.longitud_trama:
            d = yin.diferencia_normalizada(historial)[0]
            est = yin.estimar(historial)
            frame.yin_hz, frame.aperiodicidad = est.frecuencia_hz, est.aperiodicidad
            if est.tiene_altura:
                tau = sr / est.frecuencia_hz
                for k, attr in ((2, "d_2tau"), (3, "d_3tau")):
                    c = int(round(k * tau))
                    if c + 2 < len(d):
                        setattr(frame, attr, float(d[max(1, c - 2):c + 3].min()))
        resultado.frames.append(frame)
        if detalle:
            f = frame
            print(f"  {f.t:5.2f}  {f.nivel:6.1f}  {f.estado:<12}  {str(f.cuerda or '-'):>4}  "
                  f"{(f.frecuencia or float('nan')):9.2f}  {(f.desviacion if f.desviacion is not None else float('nan')):7.1f}"
                  f"  | {f.yin_hz:7.2f}  {f.aperiodicidad:5.3f}  {f.d_2tau:5.3f}  {f.d_3tau:5.3f}")
    return resultado


# --- señales sintéticas realistas ----------------------------------------

def guitarra_sintetica(f0: float, sr: int = 48000, duracion: float = 3.0, fundamental_db: float = -12.0,
                       snr_db: float | None = 18.0, inarmonicidad: float = 1e-4, semilla: int = 7) -> np.ndarray:
    """Cuerda pulsada: fundamental atenuada respecto del 2.º/3.º armónico, inarmonicidad,
    ataque ruidoso, decaimiento exponencial (más rápido en armónicos altos) y ruido de sala."""
    rng = np.random.default_rng(semilla)
    t = np.arange(int(duracion * sr)) / sr
    amplitudes = {1: 10 ** (fundamental_db / 20), 2: 1.0, 3: 0.8, 4: 0.45, 5: 0.3, 6: 0.2, 7: 0.12, 8: 0.08}
    x = np.zeros_like(t)
    for n, a in amplitudes.items():
        fn = n * f0 * math.sqrt(1 + inarmonicidad * n * n)
        if fn > sr * 0.45:
            continue
        x += a * np.exp(-t * (0.8 + 0.35 * n)) * np.sin(2 * np.pi * fn * t + rng.uniform(0, 2 * np.pi))
    ataque = np.minimum(1.0, t / 0.004)
    x *= ataque
    x += rng.normal(0, 1, len(t)) * np.exp(-t / 0.02) * 0.6  # golpe de la púa
    x = 0.3 * x / np.max(np.abs(x))
    if snr_db is not None:
        potencia = np.mean(x[: int(sr * 1.0)] ** 2)
        x += rng.normal(0, math.sqrt(potencia / 10 ** (snr_db / 10)), len(t))
        x += 0.01 * np.sin(2 * np.pi * 50 * t)  # zumbido de red
    return x.astype(np.float32)


# --- informe ----------------------------------------------------------------

def _fmt(v, patron="{:.1f}"):
    return "—" if v is None else patron.format(v)


def tabla(resumenes: list[dict]):
    cab = ("Archivo", "Modo", "Esp.", "Cobert.", "Cuerda OK", "Pérd.", "Saltos", "Cuerdas erróneas",
           "Cents med", "σ cents", "|c| p95", "Conf med", "Conf min", "1.ª lect")
    filas = []
    for r in resumenes:
        err = ", ".join(f"{k}.ª×{v}" for k, v in sorted(r["cuerdas_erroneas"].items())) or "—"
        filas.append((r["archivo"], r["modo"], str(r["esperada"]),
                      f"{r['cobertura_pct']:.0f}%", f"{r['cuerda_correcta_pct']:.0f}%",
                      str(r["perdidas_tras_enganche"]), str(r["saltos_de_cuerda"]), err,
                      _fmt(r["cents_mediana"], "{:+.1f}"), _fmt(r["cents_desv_tipica"]),
                      _fmt(r["cents_p95_abs"]), _fmt(r["confianza_mediana"], "{:.3f}"),
                      _fmt(r["confianza_min"], "{:.3f}"), _fmt(r["primera_lectura_s"], "{:.2f}s")))
    anchos = [max(len(c), *(len(f[i]) for f in filas)) for i, c in enumerate(cab)]
    print("| " + " | ".join(c.ljust(a) for c, a in zip(cab, anchos)) + " |")
    print("|" + "|".join("-" * (a + 2) for a in anchos) + "|")
    for f in filas:
        print("| " + " | ".join(c.ljust(a) for c, a in zip(f, anchos)) + " |")
    print("\nEstados por archivo (frames con nivel ≥ −50 dBFS):")
    for r in resumenes:
        print(f"  {r['archivo']:<22} {r['modo']:<6} {r['estados']}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("wavs", nargs="*", type=Path, help="Archivos .wav (por defecto ejemplos/afinador_real)")
    p.add_argument("-v", "--detalle", action="store_true", help="Imprime cada medición")
    p.add_argument("--manual", action="store_true", help="Analiza también en modo manual con la cuerda esperada")
    p.add_argument("--sinteticas", action="store_true", help="Analiza señales sintéticas realistas")
    p.add_argument("--afinacion", default="estandar")
    p.add_argument("--la4", type=float, default=440.0)
    p.add_argument("--umbral", type=float, default=-50.0, help="Umbral de nivel en dBFS")
    p.add_argument("--json", type=Path, help="Guarda los resúmenes en JSON")
    args = p.parse_args(argv)

    base = ConfiguracionAfinador(afinacion=args.afinacion, la4=args.la4, umbral_dbfs=args.umbral)
    entradas: list[tuple[str, np.ndarray, int, int | None]] = []
    if args.sinteticas:
        for cuerda, f0 in enumerate(base.frecuencias, 1):
            entradas.append((f"sint_{cuerda}_{f0:.1f}Hz", guitarra_sintetica(f0), 48000, cuerda))
    wavs = args.wavs or ([] if args.sinteticas else sorted(CARPETA_REAL.glob("*.wav"), reverse=True))
    for ruta in wavs:
        x, sr = leer_wav(ruta)
        m = re.match(r"(\d)_", ruta.name)
        entradas.append((ruta.name, x, sr, int(m.group(1)) if m else None))
    if not entradas:
        print("No hay entradas para analizar.", file=sys.stderr)
        return 1

    resumenes = []
    for nombre, x, sr, esperada in entradas:
        resumenes.append(analizar(x, sr, base, nombre, esperada, args.detalle).resumen())
        if args.manual and esperada:
            cfg = ConfiguracionAfinador(args.afinacion, args.la4, args.umbral, cuerda_manual=esperada)
            resumenes.append(analizar(x, sr, cfg, nombre, esperada, args.detalle).resumen())
    print()
    tabla(resumenes)
    if args.json:
        args.json.write_text(json.dumps(resumenes, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
