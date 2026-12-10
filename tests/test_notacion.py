import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nucleo.musica import Altura, Clave, Compas, Evento, Ligadura, LigaduraExpresion, NotaEvento, Parte
from nucleo.notacion import disponer


def _nota(nombre: str, inicio: float, duracion: float, figura: str = "") -> Evento:
    a = Altura.desde_nombre(nombre)
    return Evento(inicio, duracion, (NotaEvento(a, a),), figura=figura)


class TestNotacion(unittest.TestCase):
    def test_dos_corcheas_mismo_pulso_generan_barra(self):
        parte = Parte(
            "P1", "Piano",
            (_nota("C4", 0.0, 0.5, "eighth"), _nota("D4", 0.5, 0.5, "eighth")),
            claves=(Clave(0.0, 1, "G", 2),),
            compases=(Compas(0.0, 4, 4),),
        )
        disp = disponer(parte)
        barras = [e for e in disp.elementos if e.tipo == "barra_corchea"]
        corchetes = [e for e in disp.elementos if e.tipo == "corchete"]
        plicas = [e for e in disp.elementos if e.tipo == "plica"]
        self.assertEqual(len(barras), 1)
        self.assertEqual(len(corchetes), 0)
        self.assertEqual(len(plicas), 2)
        self.assertAlmostEqual(barras[0].x, plicas[0].x, places=6)
        self.assertAlmostEqual(barras[0].x2, plicas[1].x, places=6)
        self.assertAlmostEqual(barras[0].y, plicas[0].y2, places=6)
        self.assertAlmostEqual(barras[0].y2, plicas[1].y2, places=6)

    def test_corchea_aislada_o_en_distinto_pulso_usa_corchete(self):
        parte = Parte(
            "P1", "Piano",
            (_nota("C4", 0.5, 0.5, "eighth"), _nota("D4", 1.0, 0.5, "eighth")),
            claves=(Clave(0.0, 1, "G", 2),),
            compases=(Compas(0.0, 4, 4),),
        )
        disp = disponer(parte)
        self.assertEqual([e for e in disp.elementos if e.tipo == "barra_corchea"], [])
        self.assertEqual(len([e for e in disp.elementos if e.tipo == "corchete"]), 2)

    def test_corchea_y_dos_semicorcheas_generan_doble_barra(self):
        parte = Parte(
            "P1", "Piano",
            (
                _nota("C4", 0.0, 0.5, "eighth"),
                _nota("D4", 0.5, 0.25, "16th"),
                _nota("E4", 0.75, 0.25, "16th"),
            ),
            claves=(Clave(0.0, 1, "G", 2),),
            compases=(Compas(0.0, 4, 4),),
        )
        disp = disponer(parte)
        barras = [e for e in disp.elementos if e.tipo == "barra_corchea"]
        self.assertEqual([b.n for b in barras], [1, 2])

    def test_ligadura_expresion_y_union_emiten_arcos(self):
        c4 = Altura.desde_nombre("C4")
        d4 = Altura.desde_nombre("D4")
        parte = Parte(
            "P1", "Piano",
            (
                Evento(0.0, 1.0, (NotaEvento(c4, c4, Ligadura.INICIO),), figura="quarter"),
                Evento(1.0, 1.0, (NotaEvento(c4, c4, Ligadura.FIN),), figura="quarter"),
                Evento(2.0, 1.0, (NotaEvento(d4, d4),), figura="quarter"),
            ),
            claves=(Clave(0.0, 1, "G", 2),),
            compases=(Compas(0.0, 4, 4),),
            ligaduras_expresion=(LigaduraExpresion(1, "1", 1.0, 2.0),),
        )
        disp = disponer(parte)
        ligaduras = [e for e in disp.elementos if e.tipo == "ligadura"]
        self.assertEqual(len(ligaduras), 2)
        for lig in ligaduras:
            self.assertLess(lig.x, lig.x2)
            self.assertIn(lig.direccion, (-1, 1))


if __name__ == "__main__":
    unittest.main()
