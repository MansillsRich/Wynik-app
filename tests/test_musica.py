import sys
import tempfile
import unittest
from pathlib import Path

# Permitir ejecución directa del archivo de test
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nucleo.importador_musicxml import importar_musicxml
from nucleo.musica import Altura, ErrorAltura, LigaduraExpresion, comparar_alturas


class TestMusica(unittest.TestCase):
    def test_altura_desde_nombre(self):
        do_central = Altura.desde_nombre("C4")
        self.assertEqual(do_central.midi, 60)
        self.assertEqual(do_central.paso, "C")
        self.assertEqual(do_central.octava, 4)
        self.assertEqual(do_central.nombre_solfeo, "Do4")

    def test_enarmonicos(self):
        la_sostenido = Altura.desde_nombre("A#4")
        si_bemol = Altura.desde_nombre("Bb4")
        self.assertEqual(la_sostenido.midi, si_bemol.midi)
        self.assertEqual(la_sostenido.midi, 70)

    def test_comparar_alturas(self):
        resultado = comparar_alturas("C4", "C4")
        self.assertTrue(resultado.es_acierto)
        self.assertEqual(resultado.diferencia_semitonos, 0)

        # Enarmónico debe considerarse acierto en altura
        resultado_enarmonico = comparar_alturas("F#4", "Gb4")
        self.assertTrue(resultado_enarmonico.es_acierto)

        # Distinta nota
        resultado_error = comparar_alturas("C4", "D4")
        self.assertFalse(resultado_error.es_acierto)
        self.assertEqual(resultado_error.diferencia_semitonos, -2)

    def test_nombre_invalido(self):
        with self.assertRaises(ErrorAltura):
            Altura.desde_nombre("NotaInvalida")

    def test_importar_ligadura_expresion_musicxml(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN"
  "http://www.musicxml.org/dtds/partwise.dtd">
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <note>
        <pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type>
        <notations><slur type="start" number="1"/></notations>
      </note>
      <note>
        <pitch><step>D</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type>
        <notations><slur type="stop" number="1"/></notations>
      </note>
    </measure>
  </part>
</score-partwise>"""
        with tempfile.NamedTemporaryFile("w", suffix=".musicxml", encoding="utf-8", delete=False) as tmp:
            tmp.write(xml)
            ruta = Path(tmp.name)
        try:
            partitura = importar_musicxml(str(ruta))
            parte = partitura.partes[0]
            self.assertEqual(parte.ligaduras_expresion, (LigaduraExpresion(1, "1", 0.0, 1.0),))
        finally:
            ruta.unlink(missing_ok=True)

    def test_importar_ligadura_entre_pentagramas_musicxml(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN"
  "http://www.musicxml.org/dtds/partwise.dtd">
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>1</divisions>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <staves>2</staves>
      </attributes>
      <note>
        <pitch><step>E</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type><staff>1</staff>
        <notations><slur type="stop" number="1"/></notations>
      </note>
      <backup><duration>1</duration></backup>
      <note>
        <pitch><step>G</step><octave>3</octave></pitch><duration>1</duration><type>quarter</type><staff>2</staff>
        <notations><slur type="start" number="1"/></notations>
      </note>
    </measure>
  </part>
</score-partwise>"""
        with tempfile.NamedTemporaryFile("w", suffix=".musicxml", encoding="utf-8", delete=False) as tmp:
            tmp.write(xml)
            ruta = Path(tmp.name)
        try:
            partitura = importar_musicxml(str(ruta))
            parte = partitura.partes[0]
            self.assertEqual(parte.pentagramas, 2)
            self.assertEqual(len(parte.eventos), 2)
        finally:
            ruta.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
