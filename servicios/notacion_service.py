"""
Servicio de notación: fachada de compatibilidad sobre `nucleo.musica`.

Mantiene las funciones que usa la interfaz (nombres para mostrar, posición en el pentagrama
y comparación de notas), pero todas las conversiones se hacen con números (MIDI) a partir de
`Altura.desde_nombre`, que entiende los nombres de music21 ('B-4') y de librosa ('A♯4').
No depende de Kivy, librosa ni sounddevice.
"""

from typing import Optional

from nucleo.musica import Altura, ErrorAltura


def nombre_para_mostrar(nombre_nota: Optional[str], usar_solfeo: bool) -> str:
    """Nombre legible con la alteración original: 'B-3' -> 'B♭3' o, en solfeo, 'Si♭3'.

    Un texto que no es un nombre de nota se devuelve sin cambios.
    """
    if not nombre_nota:
        return ""
    try:
        altura = Altura.desde_nombre(nombre_nota)
    except ErrorAltura:
        return nombre_nota
    return altura.nombre_solfeo if usar_solfeo else altura.nombre
