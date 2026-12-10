"""Datos temporales y geometría de piano, independientes del lienzo."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import accumulate

from nucleo.digitacion import es_tecla_negra

VENTANA_S = 2.5


@dataclass(frozen=True)
class NotaCascada:
    indice: int
    inicio: float
    duracion: float
    midis: tuple[int, ...]


class PistaPiano:
    """Índice de ataques y finales, construido una vez por partitura y tempo."""

    def __init__(self, esperadas):
        self.notas = tuple(NotaCascada(i, n.inicio_s, n.duracion_s,
                                      tuple(dict.fromkeys(round(m) for m in (n.alturas_midi or (n.midi,)))))
                           for i, n in enumerate(esperadas))
        self._orden = tuple(sorted(self.notas, key=lambda n: n.inicio))
        self._inicios = tuple(n.inicio for n in self._orden)
        self._finales = tuple(accumulate((n.inicio + n.duracion for n in self._orden), max))

    def en_ventana(self, desde, hasta):
        primero = bisect_right(self._finales, desde)
        ultimo = bisect_left(self._inicios, hasta, lo=primero)
        return (n for n in self._orden[primero:ultimo] if n.inicio + n.duracion > desde)


@dataclass(frozen=True)
class Tecla:
    x: float
    ancho: float
    negra: bool

    @property
    def centro(self):
        return self.x + self.ancho / 2


class GeometriaPiano:
    def __init__(self, ancho, alto, rango, unidad=1.0):
        self.unidad = unidad
        self.x = 10 * unidad
        self.ancho = max(0.0, ancho - 2 * self.x)
        self.y = 6 * unidad
        disponible = max(0.0, alto - 2 * self.y)
        inicial, final = rango
        blancas = [midi for midi in range(inicial, final + 1) if not es_tecla_negra(midi)]
        self.teclas = {}
        if blancas:
            # Reserva el medio saliente si el rango termina en una tecla negra.
            unidades = len(blancas) + 0.31 * (int(inicial < blancas[0]) + int(final > blancas[-1]))
            paso = self.ancho / unidades
            origen = self.x + (0.31 * paso if inicial < blancas[0] else 0.0)
            self.teclas = {midi: Tecla(origen + i * paso, paso, False)
                           for i, midi in enumerate(blancas)}
            for midi in range(inicial, final + 1):
                if es_tecla_negra(midi):
                    anterior = self.teclas.get(midi - 1)
                    centro = anterior.x + paso if anterior else origen
                    self.teclas[midi] = Tecla(centro - 0.31 * paso, 0.62 * paso, True)
        else:
            # Un tramo de una sola negra sigue teniendo una columna válida.
            paso = self.ancho
            if inicial == final:
                self.teclas[inicial] = Tecla(self.x, paso, True)
        if disponible >= 58 * unidad:
            self.alto_tecla = min(disponible * 0.46, max(30 * unidad, paso * 4))
            self.base = self.y + self.alto_tecla + 2 * unidad
            self.alto_cascada = disponible - self.alto_tecla - 2 * unidad
        else:
            self.alto_tecla = disponible * 0.88
            self.base = self.y + self.alto_tecla
            self.alto_cascada = 0.0
        self.velocidad = self.alto_cascada / VENTANA_S

    def caja_tecla(self, tecla):
        alto = self.alto_tecla * (0.60 if tecla.negra else 1.0)
        return tecla.x, self.y + self.alto_tecla - alto, tecla.ancho, alto

    def caja_nota(self, tecla, nota, tiempo):
        margen = min(1.5 * self.unidad, tecla.ancho * 0.18)
        return (tecla.x + margen, self.base + (nota.inicio - tiempo) * self.velocidad,
                tecla.ancho - 2 * margen, nota.duracion * self.velocidad)
