"""
OMR vectorial: convierte partituras PDF *digitales* (exportadas desde MuseScore, Finale,
Sibelius, Dorico, LilyPond…) a MusicXML sin red, sin Java y sin dependencias externas.

Funciona en todas las plataformas (escritorio, Android e iOS) porque solo usa `re` y `zlib`.

Idea: un PDF digital no es una foto. Contiene las líneas del pentagrama como trazos y las
figuras musicales como caracteres de una fuente SMuFL (Bravura, Leland, Petaluma…), cuyo
código Unicode dice exactamente qué símbolo es (cabeza negra, blanca, silencio, clave…).
Leyendo esos datos se reconstruye la partitura con exactitud:

    1. Se leen los objetos del PDF, sus fuentes (tabla ToUnicode) y el contenido de cada página.
    2. Se interpreta el contenido: trazos (líneas, polígonos) y glifos con su posición.
    3. Se detectan los pentagramas (5 líneas horizontales equiespaciadas) y los sistemas.
    4. Por pentagrama: clave, armadura, compás, notas (altura por posición vertical),
       silencios, puntillos, corchetes, barras de corchea y líneas divisorias.
    5. Se escribe un MusicXML con una parte (dos pentagramas si es un sistema de piano).

Los PDF escaneados (imágenes) no contienen esta información: se informa con `ErrorOMRVectorial`.
"""

from __future__ import annotations

import os
import re
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from xml.sax.saxutils import escape


class ErrorOMRVectorial(Exception):
    """El PDF no es una partitura digital legible (escaneado, cifrado o sin pentagramas)."""


# ---------------------------------------------------------------------------------------------
#  Símbolos SMuFL
# ---------------------------------------------------------------------------------------------

CABEZAS = {0xE0A0: 8.0, 0xE0A2: 4.0, 0xE0A3: 2.0, 0xE0A4: 1.0,
           0xE1AD: 4.0, 0xE1AE: 2.0, 0xE1AF: 1.0}          # normales y «con nombre de nota»
LETRAS_EN_CABEZA = range(0xE150, 0xE1AD)                      # letra dibujada dentro de la cabeza
SILENCIOS = {0xE4E2: 8.0, 0xE4E3: 4.0, 0xE4E4: 2.0, 0xE4E5: 1.0, 0xE4E6: 0.5,
             0xE4E7: 0.25, 0xE4E8: 0.125}
CORCHETES = {0xE240: 1, 0xE241: 1, 0xE242: 2, 0xE243: 2, 0xE244: 3, 0xE245: 3}
PUNTILLO = 0xE1E7
ALTERACIONES = {0xE260: -1, 0xE261: 0, 0xE262: 1, 0xE263: 2, 0xE264: -2}
# clave → (signo, número diatónico de la nota de referencia en el origen del glifo, cambio de octava)
CLAVES = {0xE050: ("G", 32, 0), 0xE052: ("G", 25, -1), 0xE053: ("G", 39, 1),
          0xE062: ("F", 24, 0), 0xE064: ("F", 17, -1), 0xE065: ("F", 31, 1),
          0xE05C: ("C", 28, 0)}
CIFRAS_COMPAS = {0xE080 + i: i for i in range(10)}
COMPAS_C, COMPAS_C_CORTADO = 0xE08A, 0xE08B
LLAVES = (0xE000, 0xE002)

PASOS = "CDEFGAB"
ORDEN_SOSTENIDOS = "FCGDAEB"
ORDEN_BEMOLES = "BEADGCF"
TIPOS = {8.0: "breve", 4.0: "whole", 2.0: "half", 1.0: "quarter", 0.5: "eighth",
         0.25: "16th", 0.125: "32nd", 0.0625: "64th"}
DIVISIONES = 16


# ---------------------------------------------------------------------------------------------
#  Lectura del PDF
# ---------------------------------------------------------------------------------------------

_RE_OBJ = re.compile(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", re.S)
_RE_STREAM = re.compile(rb"^(.*?)stream\r?\n(.*?)\r?\n?endstream", re.S)
_RE_TOKEN = re.compile(
    r"/[^\s/\[\]()<>{}%]+|<[0-9A-Fa-f\s]*>|\((?:\\.|[^\\)])*\)|\[|\]|"
    r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[A-Za-z'\"*]+")


def _descomprimir(cabecera: bytes, cuerpo: bytes) -> bytes:
    if b"FlateDecode" not in cabecera:
        return cuerpo
    for intento in (cuerpo, cuerpo.rstrip(b"\r\n")):
        try:
            return zlib.decompress(intento)
        except zlib.error:
            try:
                return zlib.decompressobj().decompress(intento)
            except zlib.error:
                continue
    return b""


class _PDF:
    def __init__(self, datos: bytes):
        if not datos.startswith(b"%PDF"):
            raise ErrorOMRVectorial("El archivo no es un PDF válido.")
        if b"/Encrypt" in datos:
            raise ErrorOMRVectorial("El PDF está protegido (cifrado) y no se puede leer.")
        self.objetos: Dict[int, bytes] = {}
        for m in _RE_OBJ.finditer(datos):
            self.objetos[int(m.group(1))] = m.group(2)
        self._expandir_flujos_de_objetos()

    def _expandir_flujos_de_objetos(self) -> None:
        for cuerpo in list(self.objetos.values()):
            if b"/ObjStm" not in cuerpo:
                continue
            cab, datos = self._partes_stream(cuerpo)
            n = re.search(rb"/N\s+(\d+)", cab)
            primero = re.search(rb"/First\s+(\d+)", cab)
            if not (n and primero):
                continue
            n, primero = int(n.group(1)), int(primero.group(1))
            pares = [int(x) for x in datos[:primero].split()]
            for i in range(n):
                oid, off = pares[2 * i], pares[2 * i + 1]
                fin = pares[2 * i + 3] if i + 1 < n else len(datos) - primero
                self.objetos.setdefault(oid, datos[primero + off:primero + fin])

    @staticmethod
    def _partes_stream(cuerpo: bytes) -> Tuple[bytes, bytes]:
        m = _RE_STREAM.search(cuerpo)
        if not m:
            return cuerpo, b""
        return m.group(1), _descomprimir(m.group(1), m.group(2))

    def stream(self, oid: int) -> bytes:
        return self._partes_stream(self.objetos.get(oid, b""))[1]

    def paginas(self) -> List[int]:
        catalogo = next((o for o in self.objetos.values() if re.search(rb"/Type\s*/Catalog", o)), None)
        raiz = re.search(rb"/Pages\s+(\d+)\s+\d+\s+R", catalogo or b"")
        resultado: List[int] = []

        def recorrer(oid: int, vistos: set) -> None:
            if oid in vistos:
                return
            vistos.add(oid)
            cuerpo = self.objetos.get(oid, b"")
            hijos = re.search(rb"/Kids\s*\[(.*?)\]", cuerpo, re.S)
            if hijos:
                for h in re.findall(rb"(\d+)\s+\d+\s+R", hijos.group(1)):
                    recorrer(int(h), vistos)
            elif re.search(rb"/Type\s*/Page(?!s)", cuerpo):
                resultado.append(oid)

        if raiz:
            recorrer(int(raiz.group(1)), set())
        if not resultado:
            resultado = sorted(o for o, c in self.objetos.items() if re.search(rb"/Type\s*/Page(?!s)", c))
        return resultado

    def contenido(self, pagina: int) -> str:
        cuerpo = self.objetos.get(pagina, b"")
        m = re.search(rb"/Contents\s*(\[.*?\]|\d+\s+\d+\s+R)", cuerpo, re.S)
        if not m:
            return ""
        ids = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", m.group(1))]
        return b"\n".join(self.stream(i) for i in ids).decode("latin-1")

    def fuentes(self) -> Dict[str, Dict[int, int]]:
        """Nombre de recurso (/F7…) → tabla código → punto Unicode (de su ToUnicode)."""
        tablas: Dict[str, Dict[int, int]] = {}
        for cuerpo in list(self.objetos.values()):
            for nombre, oid in re.findall(rb"/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R", cuerpo):
                fuente = self.objetos.get(int(oid), b"")
                if b"/Font" not in fuente:
                    continue
                tu = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", fuente)
                if tu and nombre.decode() not in tablas:
                    tablas[nombre.decode()] = _leer_cmap(self.stream(int(tu.group(1))).decode("latin-1"))
        return tablas


def _leer_cmap(texto: str) -> Dict[int, int]:
    tabla: Dict[int, int] = {}
    for bloque in re.findall(r"beginbfrange(.*?)endbfrange", texto, re.S):
        for a, b, lista in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", bloque, re.S):
            for i, v in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", lista)):
                tabla[int(a, 16) + i] = int(v[:4], 16)
        for a, b, d in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloque):
            for i in range(int(b, 16) - int(a, 16) + 1):
                tabla.setdefault(int(a, 16) + i, int(d[:4], 16) + i)
    for bloque in re.findall(r"beginbfchar(.*?)endbfchar", texto, re.S):
        for a, v in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloque):
            tabla[int(a, 16)] = int(v[:4], 16)
    return tabla


# ---------------------------------------------------------------------------------------------
#  Intérprete del contenido de página
# ---------------------------------------------------------------------------------------------

@dataclass
class _Glifo:
    x: float
    y: float
    cp: int
    tam: float


@dataclass
class _Pagina:
    lineas: List[Tuple[float, float, float, float, float]] = field(default_factory=list)
    poligonos: List[List[Tuple[float, float]]] = field(default_factory=list)
    glifos: List[_Glifo] = field(default_factory=list)
    textos: List[Tuple[str, float, float]] = field(default_factory=list)


def _mult(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


def _aplicar(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _interpretar(contenido: str, fuentes: Dict[str, Dict[int, int]]) -> _Pagina:
    pag = _Pagina()
    ctm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    grosor, fuente, tam = 1.0, None, 12.0
    pila = []
    tm = tlm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    camino: List[List[Tuple[float, float]]] = []
    args: List[str] = []
    texto_bloque: List[str] = []
    pos_bloque: Optional[Tuple[float, float]] = None

    def escala():
        return (abs(ctm[0]) + abs(ctm[3])) / 2.0 or 1.0

    def mostrar(cadena: str):
        nonlocal pos_bloque
        if not cadena.startswith("<") or fuente not in fuentes:
            return
        hexa = re.sub(r"\s", "", cadena[1:-1])
        paso = 4 if len(hexa) % 4 == 0 and len(hexa) >= 4 else 2
        x, y = _aplicar(_mult(tm, ctm), 0.0, 0.0)
        tam_real = tam * abs(tm[3] or tm[0]) * escala()
        for k in range(0, len(hexa), paso):
            cp = fuentes[fuente].get(int(hexa[k:k + paso], 16), 0)
            if 0xE000 <= cp <= 0xF8FF:
                pag.glifos.append(_Glifo(x, y, cp, tam_real))
            elif cp:
                texto_bloque.append(chr(cp))
                if pos_bloque is None:
                    pos_bloque = (x, y)

    for tok in _RE_TOKEN.findall(contenido):
        if tok[0] in "/<([]" or tok[0].isdigit() or tok[0] in "+-.":
            args.append(tok)
            continue
        op = tok
        try:
            if op == "q":
                pila.append((ctm, grosor, fuente, tam))
            elif op == "Q":
                if pila:
                    ctm, grosor, fuente, tam = pila.pop()
            elif op == "cm":
                ctm = _mult(tuple(float(a) for a in args[-6:]), ctm)
            elif op == "w":
                grosor = float(args[-1])
            elif op == "m":
                camino.append([_aplicar(ctm, float(args[-2]), float(args[-1]))])
            elif op == "l" and camino:
                camino[-1].append(_aplicar(ctm, float(args[-2]), float(args[-1])))
            elif op == "c" and camino:
                camino[-1].append(_aplicar(ctm, float(args[-2]), float(args[-1])))
            elif op in ("v", "y") and camino:
                camino[-1].append(_aplicar(ctm, float(args[-2]), float(args[-1])))
            elif op == "re":
                x, y, w, h = (float(a) for a in args[-4:])
                camino.append([_aplicar(ctm, x, y), _aplicar(ctm, x + w, y),
                               _aplicar(ctm, x + w, y + h), _aplicar(ctm, x, y + h)])
            elif op in ("S", "s"):
                for sub in camino:
                    for p, q in zip(sub, sub[1:]):
                        pag.lineas.append((p[0], p[1], q[0], q[1], grosor * escala()))
                camino = []
            elif op in ("f", "F", "f*", "B", "B*", "b", "b*"):
                pag.poligonos.extend(sub for sub in camino if len(sub) >= 3)
                camino = []
            elif op == "n":
                camino = []
            elif op == "BT":
                tm = tlm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
                texto_bloque, pos_bloque = [], None
            elif op == "ET":
                if texto_bloque and pos_bloque:
                    pag.textos.append(("".join(texto_bloque).strip(), tam * escala(), pos_bloque[1]))
            elif op == "Tf":
                fuente, tam = args[-2].lstrip("/"), float(args[-1])
            elif op == "Tm":
                tm = tlm = tuple(float(a) for a in args[-6:])
            elif op in ("Td", "TD"):
                tlm = _mult((1, 0, 0, 1, float(args[-2]), float(args[-1])), tlm)
                tm = tlm
            elif op == "Tj" or op in ("'", '"'):
                mostrar(args[-1])
            elif op == "TJ":
                for a in args:
                    if a.startswith("<"):
                        mostrar(a)
        except (IndexError, ValueError):
            pass
        args = []
    return pag


# ---------------------------------------------------------------------------------------------
#  Análisis musical
# ---------------------------------------------------------------------------------------------

@dataclass
class _Pentagrama:
    lineas: List[float]           # y de las 5 líneas, de arriba abajo
    x0: float
    x1: float

    @property
    def arriba(self) -> float:
        return self.lineas[0]

    @property
    def abajo(self) -> float:
        return self.lineas[-1]

    @property
    def esp(self) -> float:
        return (self.arriba - self.abajo) / 4.0

    @property
    def centro(self) -> float:
        return (self.arriba + self.abajo) / 2.0


@dataclass
class _Evento:
    x: float
    duracion: float               # en negras, con puntillos
    base: float                   # figura sin puntillos
    puntillos: int
    alturas: List[Tuple[int, int]] = field(default_factory=list)   # (número diatónico, alteración)
    silencio: bool = False
    compas_completo: bool = False


def _detectar_pentagramas(pag: _Pagina) -> List[_Pentagrama]:
    horizontales: Dict[float, List[float]] = {}
    for x1, y1, x2, y2, _g in pag.lineas:
        if abs(y1 - y2) < 0.3 and abs(x2 - x1) > 40:
            clave = round((y1 + y2) / 2.0, 1)
            seg = horizontales.setdefault(clave, [min(x1, x2), max(x1, x2)])
            seg[0], seg[1] = min(seg[0], x1, x2), max(seg[1], x1, x2)
    ys = sorted(horizontales, reverse=True)
    fusion: List[float] = []
    for y in ys:
        if fusion and abs(fusion[-1] - y) < 0.4:
            continue
        fusion.append(y)
    pentagramas, i = [], 0
    while i + 4 < len(fusion):
        grupo = fusion[i:i + 5]
        difs = [grupo[k] - grupo[k + 1] for k in range(4)]
        media = sum(difs) / 4.0
        if 2.0 < media < 40.0 and all(abs(d - media) < 0.15 * media for d in difs):
            x0 = min(horizontales[round(y, 1)][0] for y in grupo if round(y, 1) in horizontales)
            x1 = max(horizontales[round(y, 1)][1] for y in grupo if round(y, 1) in horizontales)
            pentagramas.append(_Pentagrama(grupo, x0, x1))
            i += 5
        else:
            i += 1
    return pentagramas


def _pentagrama_de(pentagramas: List[_Pentagrama], x: float, y: float, margen: float = 5.0):
    mejor, dist = None, None
    for p in pentagramas:
        if not (p.x0 - 3 * p.esp <= x <= p.x1 + p.esp):
            continue
        if not (p.abajo - margen * p.esp <= y <= p.arriba + margen * p.esp):
            continue
        d = abs(y - p.centro)
        if dist is None or d < dist:
            mejor, dist = p, d
    return mejor


def _agrupar_sistemas(pag: _Pagina, pentagramas: List[_Pentagrama]) -> List[List[_Pentagrama]]:
    sistemas: List[List[_Pentagrama]] = []
    for p in pentagramas:
        if sistemas:
            previo = sistemas[-1][-1]
            tol = 0.4 * p.esp
            unidos = any(abs(x1 - x2) < 0.6 and min(y1, y2) <= p.abajo + tol and max(y1, y2) >= previo.arriba - tol
                         and abs(min(y1, y2) - p.abajo) < tol and abs(max(y1, y2) - previo.arriba) < tol
                         for x1, y1, x2, y2, _g in pag.lineas)
            llave = any(g.cp in LLAVES and p.abajo - p.esp <= g.y <= previo.arriba and g.x < p.x0 + p.esp
                        for g in pag.glifos)
            if (unidos or llave) and len(sistemas[-1]) < 2:
                sistemas[-1].append(p)
                continue
        sistemas.append([p])
    return sistemas


def _barras_divisorias(pag: _Pagina, sistema: List[_Pentagrama]) -> List[float]:
    tol = 0.3 * sistema[0].esp
    tops = [p.arriba for p in sistema]
    bottoms = [p.abajo for p in sistema]
    xs = []
    for x1, y1, x2, y2, _g in pag.lineas:
        if abs(x1 - x2) > 0.6:
            continue
        lo, hi = min(y1, y2), max(y1, y2)
        if any(abs(lo - b) < tol for b in bottoms) and any(abs(hi - t) < tol for t in tops) and hi - lo > 3.5 * sistema[0].esp:
            xs.append((x1 + x2) / 2.0)
    for poli in pag.poligonos:          # barras gruesas (final) dibujadas como rectángulos
        px = [p[0] for p in poli]
        py = [p[1] for p in poli]
        if max(px) - min(px) < 0.8 * sistema[0].esp and \
                any(abs(min(py) - b) < tol for b in bottoms) and any(abs(max(py) - t) < tol for t in tops):
            xs.append((max(px) + min(px)) / 2.0)
    xs.sort()
    unicas: List[float] = []
    for x in xs:
        if unicas and x - unicas[-1] < 1.5 * sistema[0].esp:
            unicas[-1] = x
        else:
            unicas.append(x)
    return unicas


def _vigas(pag: _Pagina):
    vigas = []
    for poli in pag.poligonos:
        if len(poli) < 4:
            continue
        px = [p[0] for p in poli]
        ancho = max(px) - min(px)
        if ancho <= 0:
            continue
        area = abs(sum(poli[i][0] * poli[(i + 1) % len(poli)][1] - poli[(i + 1) % len(poli)][0] * poli[i][1]
                       for i in range(len(poli)))) / 2.0
        grosor = area / ancho
        if not (1.5 <= grosor <= 15.0):
            continue
        izq = [p[1] for p in poli if p[0] - min(px) < 0.25 * ancho]
        der = [p[1] for p in poli if max(px) - p[0] < 0.25 * ancho]
        if izq and der:
            vigas.append((min(px), max(px), sum(izq) / len(izq), sum(der) / len(der), grosor))
    for x1, y1, x2, y2, g in pag.lineas:      # vigas trazadas como líneas gruesas
        if abs(x2 - x1) > 8.0 and 2.0 <= g <= 15.0:
            a, b = (x1, y1), (x2, y2)
            if x1 > x2:
                a, b = b, a
            vigas.append((a[0], b[0], a[1], b[1], g))
    return vigas


def _clave_en(claves: List[Tuple[float, int, str, int, int]], x: float):
    actual = claves[0] if claves else None
    for c in claves:
        if c[0] <= x:
            actual = c
    return actual


def _analizar_pentagrama(pag: _Pagina, p: _Pentagrama, glifos: List[_Glifo], vigas) -> dict:
    s = p.esp
    medio = s / 2.0

    def posicion(y):
        return int(round((y - p.abajo) / medio))

    claves = []
    for g in sorted(glifos, key=lambda g: g.x):
        if g.cp in CLAVES:
            signo, ref, octava = CLAVES[g.cp]
            pos_ref = posicion(g.y)
            claves.append((g.x, ref - pos_ref, signo, pos_ref // 2 + 1, octava))
    if not claves:
        claves = [(p.x0, 30, "G", 2, 0)]

    cabezas = [g for g in glifos if g.cp in CABEZAS]
    letras = [g for g in glifos if g.cp in LETRAS_EN_CABEZA
              and not any(abs(g.x - c.x) < 0.5 * s and abs(g.y - c.y) < 0.5 * s for c in cabezas)]
    cabezas += [_Glifo(g.x, g.y, 0xE0A4, g.tam) for g in letras]
    silencios = [g for g in glifos if g.cp in SILENCIOS]
    eventos_x = [g.x for g in cabezas + silencios]
    primer_evento = min(eventos_x) if eventos_x else p.x1

    # Compás
    cifras = sorted((g for g in glifos if g.cp in CIFRAS_COMPAS and g.x < primer_evento), key=lambda g: g.x)
    compas = None
    if cifras:
        x_ref = cifras[0].x
        columna = sorted((g for g in cifras if abs(g.x - x_ref) < 2 * s), key=lambda g: -g.y)
        arriba = [g for g in columna if g.y > p.centro - 0.1 * s]
        abajo = [g for g in columna if g.y <= p.centro - 0.1 * s]
        if arriba and abajo:
            num = int("".join(str(CIFRAS_COMPAS[g.cp]) for g in sorted(arriba, key=lambda g: g.x)))
            den = int("".join(str(CIFRAS_COMPAS[g.cp]) for g in sorted(abajo, key=lambda g: g.x)))
            compas = (num, den)
    for g in glifos:
        if g.cp == COMPAS_C and g.x < primer_evento:
            compas = (4, 4)
        elif g.cp == COMPAS_C_CORTADO and g.x < primer_evento:
            compas = (2, 2)

    # Armadura: alteraciones entre la clave y el primer evento, lejos de cualquier cabeza
    x_clave = claves[0][0]
    limite = min([g.x for g in cifras] + [primer_evento - 2.0 * s])
    armadura_glifos = [g for g in glifos if g.cp in (0xE260, 0xE262) and x_clave < g.x < limite]
    fifths = 0
    if armadura_glifos:
        sost = sum(1 for g in armadura_glifos if g.cp == 0xE262)
        bem = sum(1 for g in armadura_glifos if g.cp == 0xE260)
        fifths = sost if sost >= bem else -bem
    usadas = {id(g) for g in armadura_glifos}
    alteraciones = [g for g in glifos if g.cp in ALTERACIONES and id(g) not in usadas]
    puntillos = [g for g in glifos if g.cp == PUNTILLO]
    corchetes = [g for g in glifos if g.cp in CORCHETES]

    # Eventos (agrupando acordes)
    items = sorted(cabezas + silencios, key=lambda g: g.x)
    grupos: List[List[_Glifo]] = []
    for g in items:
        if g.cp in CABEZAS and grupos and grupos[-1][0].cp in CABEZAS:
            ultimo = grupos[-1]
            dx = g.x - ultimo[0].x
            if dx < 0.6 * s or (dx < 1.4 * s and min(abs(g.y - c.y) for c in ultimo) <= 1.05 * s):
                ultimo.append(g)
                continue
        grupos.append([g])

    eventos: List[_Evento] = []
    for grupo in grupos:
        g0 = grupo[0]
        if g0.cp in SILENCIOS:
            base = SILENCIOS[g0.cp]
            ev = _Evento(g0.x, base, base, 0, silencio=True, compas_completo=(g0.cp == 0xE4E3))
        else:
            base = min(CABEZAS[g.cp] for g in grupo)
            if base == 1.0:
                nivel = 0
                x_izq, x_der = g0.x, max(g.x for g in grupo) + 1.25 * s
                for bx0, bx1, by0, by1, gr in vigas:
                    if not (0.25 * s <= gr <= 1.2 * s) or (bx1 - bx0) < 1.2 * s:
                        continue
                    for sx in (x_izq, x_der):
                        if bx0 - 0.3 * s <= sx <= bx1 + 0.3 * s:
                            t = (sx - bx0) / (bx1 - bx0) if bx1 > bx0 else 0.0
                            by = by0 + t * (by1 - by0)
                            if min(abs(by - c.y) for c in grupo) < 7.5 * s and abs(by - p.centro) < 12 * s:
                                nivel += 1
                                break
                for c in corchetes:
                    if -0.4 * s <= c.x - g0.x <= 1.8 * s and min(abs(c.y - h.y) for h in grupo) < 5 * s:
                        nivel = max(nivel, CORCHETES[c.cp])
                base = 1.0 / (2 ** min(nivel, 4))
            ev = _Evento(g0.x, base, base, 0)
            for h in grupo:
                d = _clave_en(claves, h.x)[1] + posicion(h.y)
                alt = None
                for a in alteraciones:
                    if 0 < h.x - a.x < 3.2 * s and abs(a.y - h.y) < 0.35 * s:
                        alt = ALTERACIONES[a.cp]
                ev.alturas.append((d, alt))
        n_p = 0
        x_ultimo = max(g.x for g in grupo)
        xs_vistos = []
        for d in sorted(puntillos, key=lambda d: d.x):
            if 0.6 * s < d.x - x_ultimo < 3.5 * s and min(abs(d.y - g.y) for g in grupo) < 0.8 * s:
                if not any(abs(d.x - v) < 0.3 * s for v in xs_vistos):
                    xs_vistos.append(d.x)
                    n_p += 1
        n_p = min(n_p, 2)
        ev.puntillos = n_p
        ev.duracion = ev.base * (1.0, 1.5, 1.75)[n_p]
        eventos.append(ev)

    c0 = claves[0]
    return {"eventos": eventos, "clave": (c0[2], c0[3], c0[4]), "fifths": fifths, "compas": compas}


# ---------------------------------------------------------------------------------------------
#  Ensamblado y MusicXML
# ---------------------------------------------------------------------------------------------

def _altura_real(d: int, alt_explicita: Optional[int], fifths: int, locales: Dict[int, int]) -> Tuple[str, int, int]:
    paso = PASOS[d % 7]
    octava = d // 7
    if alt_explicita is not None:
        locales[d] = alt_explicita
        alter = alt_explicita
    elif d in locales:
        alter = locales[d]
    elif fifths > 0 and paso in ORDEN_SOSTENIDOS[:fifths]:
        alter = 1
    elif fifths < 0 and paso in ORDEN_BEMOLES[:-fifths]:
        alter = -1
    else:
        alter = 0
    return paso, alter, octava


def _xml_eventos(eventos: List[_Evento], pentagrama: int, voz: int, fifths: int, largo_compas: float) -> Tuple[List[str], int]:
    partes, total, locales = [], 0, {}
    for ev in eventos:
        if ev.silencio and ev.compas_completo:
            dur = int(round(largo_compas * DIVISIONES))
            partes.append(f"<note><rest measure=\"yes\"/><duration>{dur}</duration><voice>{voz}</voice>"
                          f"<staff>{pentagrama}</staff></note>")
            total += dur
            continue
        dur = max(1, int(round(ev.duracion * DIVISIONES)))
        tipo = TIPOS.get(ev.base, "quarter")
        puntos = "<dot/>" * ev.puntillos
        if ev.silencio:
            partes.append(f"<note><rest/><duration>{dur}</duration><voice>{voz}</voice><type>{tipo}</type>"
                          f"{puntos}<staff>{pentagrama}</staff></note>")
        else:
            for i, (d, alt) in enumerate(sorted(ev.alturas)):
                paso, alter, octava = _altura_real(d, alt, fifths, locales)
                acorde = "<chord/>" if i else ""
                alt_xml = f"<alter>{alter}</alter>" if alter else ""
                partes.append(f"<note>{acorde}<pitch><step>{paso}</step>{alt_xml}<octave>{octava}</octave></pitch>"
                              f"<duration>{dur}</duration><voice>{voz}</voice><type>{tipo}</type>{puntos}"
                              f"<staff>{pentagrama}</staff></note>")
        total += dur
    return partes, total


def _repartir_por_duracion(eventos: List[_Evento], largo: float) -> List[List[_Evento]]:
    compases, actual, acumulado = [], [], 0.0
    for ev in eventos:
        actual.append(ev)
        acumulado += ev.duracion if not ev.compas_completo else largo
        if acumulado >= largo - 1e-6:
            compases.append(actual)
            actual, acumulado = [], 0.0
    if actual:
        compases.append(actual)
    return compases


def _titulo(paginas: List[_Pagina]) -> str:
    if not paginas or not paginas[0].textos:
        return ""
    texto, _tam, _y = max(paginas[0].textos, key=lambda t: t[1])
    return " ".join(texto.split())


def analizar_pdf(ruta_pdf: str) -> dict:
    """Devuelve el análisis intermedio (para pruebas y diagnóstico)."""
    with open(ruta_pdf, "rb") as f:
        pdf = _PDF(f.read())
    fuentes = pdf.fuentes()
    paginas = [_interpretar(pdf.contenido(p), fuentes) for p in pdf.paginas()]
    if not any(p.glifos for p in paginas):
        raise ErrorOMRVectorial(
            "El PDF no contiene símbolos musicales digitales (parece escaneado o una imagen). "
            "Usa un PDF exportado desde un editor de partituras (MuseScore, Finale, Sibelius…).")

    sistemas_totales = []
    for pag in paginas:
        pentagramas = _detectar_pentagramas(pag)
        if not pentagramas:
            continue
        vigas = _vigas(pag)
        por_pentagrama: Dict[int, List[_Glifo]] = {id(p): [] for p in pentagramas}
        for g in pag.glifos:
            p = _pentagrama_de(pentagramas, g.x, g.y)
            if p is not None:
                por_pentagrama[id(p)].append(g)
        for sistema in _agrupar_sistemas(pag, pentagramas):
            barras = _barras_divisorias(pag, sistema)
            analizados = [_analizar_pentagrama(pag, p, por_pentagrama[id(p)], vigas) for p in sistema]
            primer_ev_x = min(
                (ev.x for pt in analizados for ev in pt["eventos"]),
                default=sistema[0].x1,
            )
            sistemas_totales.append({
                "pentagramas": analizados,
                "barras": [b for b in barras if b > primer_ev_x],
                "x0": sistema[0].x0,
            })
    if not sistemas_totales or not any(pt["eventos"] for s in sistemas_totales for pt in s["pentagramas"]):
        raise ErrorOMRVectorial("No se encontraron pentagramas con notas en el PDF.")
    return {"sistemas": sistemas_totales, "titulo": _titulo(paginas)}


def convertir_pdf_vectorial(ruta_pdf: str, ruta_salida: str) -> str:
    """Convierte un PDF digital a MusicXML y devuelve la ruta del archivo escrito."""
    analisis = analizar_pdf(ruta_pdf)
    sistemas = analisis["sistemas"]
    n_pent = max(len(s["pentagramas"]) for s in sistemas)

    primero = sistemas[0]["pentagramas"]
    compas = next((pt["compas"] for s in sistemas for pt in s["pentagramas"] if pt["compas"]), None) or (4, 4)
    largo = compas[0] * 4.0 / compas[1]
    fifths = primero[0]["fifths"]
    claves = [pt["clave"] for pt in primero] + [("F", 4, 0)] * (n_pent - len(primero))
    usar_barras = any(s["barras"] for s in sistemas)

    # Compases: lista de [eventos por pentagrama]
    compases: List[List[List[_Evento]]] = []
    for s in sistemas:
        por_pent = []
        for pt in s["pentagramas"]:
            if usar_barras:
                cortes = s["barras"]
                trozos: List[List[_Evento]] = [[] for _ in range(len(cortes) + 1)]
                for ev in pt["eventos"]:
                    trozos[sum(1 for b in cortes if b < ev.x)].append(ev)
                while trozos and not trozos[-1]:
                    trozos.pop()
            else:
                trozos = _repartir_por_duracion(pt["eventos"], largo)
            por_pent.append(trozos)
        n = max((len(t) for t in por_pent), default=0)
        for i in range(n):
            compases.append([t[i] if i < len(t) else [] for t in por_pent] + [[]] * (n_pent - len(por_pent)))

    lineas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<score-partwise version="3.1">']
    titulo = analisis["titulo"]
    if titulo:
        lineas.append(f"<work><work-title>{escape(titulo)}</work-title></work>")
    nombre_parte = "Piano" if n_pent == 2 else "Melodía"
    lineas.append(f'<part-list><score-part id="P1"><part-name>{nombre_parte}</part-name></score-part></part-list>')
    lineas.append('<part id="P1">')
    for numero, contenido in enumerate(compases, start=1):
        lineas.append(f'<measure number="{numero}">')
        if numero == 1:
            attrs = [f"<divisions>{DIVISIONES}</divisions>", f"<key><fifths>{fifths}</fifths></key>",
                     f"<time><beats>{compas[0]}</beats><beat-type>{compas[1]}</beat-type></time>"]
            if n_pent > 1:
                attrs.append(f"<staves>{n_pent}</staves>")
            for i, (signo, linea, octava) in enumerate(claves, start=1):
                num = f' number="{i}"' if n_pent > 1 else ""
                oct_xml = f"<clef-octave-change>{octava}</clef-octave-change>" if octava else ""
                attrs.append(f"<clef{num}><sign>{signo}</sign><line>{linea}</line>{oct_xml}</clef>")
            lineas.append("<attributes>" + "".join(attrs) + "</attributes>")
        anterior = 0
        for i, eventos in enumerate(contenido, start=1):
            if not eventos:
                eventos = [_Evento(0, largo, 4.0, 0, silencio=True, compas_completo=True)]
            if anterior:
                lineas.append(f"<backup><duration>{anterior}</duration></backup>")
            notas, total = _xml_eventos(eventos, i, 1 if i == 1 else 5, fifths, largo)
            lineas.extend(notas)
            anterior = total
        lineas.append("</measure>")
    lineas.append("</part></score-partwise>")

    os.makedirs(os.path.dirname(os.path.abspath(ruta_salida)), exist_ok=True)
    with open(ruta_salida, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    return ruta_salida


__all__ = ["ErrorOMRVectorial", "analizar_pdf", "convertir_pdf_vectorial"]
