"""
Adaptador de audio nativo para iOS mediante `pyobjus` (`AVAudioSession` y `AVAudioEngine`)
con respaldo a `audiostream` (CoreAudio).

En iOS no existe `sounddevice`/PortAudio. Este módulo permite:
1. Configurar `AVAudioSession` en categoría `PlayAndRecord` con opción `DefaultToSpeaker`
   (y `AllowBluetooth` / `MixWithOthers`) para que el metrónomo y la pista de referencia
   salgan por el altavoz principal del iPhone incluso mientras el micrófono escucha.
2. Reproducir audio PCM `float32` en tiempo real desde `MezcladorSalida` mediante
   `AVAudioEngine` + `AVAudioPlayerNode` (o `audiostream` como respaldo), degradando en
   silencio sin lanzar excepciones si el entorno no es iOS o falta `pyobjus`.
"""

from __future__ import annotations

import ctypes
import threading
import time
from typing import Callable, Optional

import numpy as np

# Opciones de AVAudioSessionCategoryOptions (Apple AVFoundation)
_OPT_MIX_WITH_OTHERS = 0x1
_OPT_ALLOW_BLUETOOTH = 0x4
_OPT_DEFAULT_TO_SPEAKER = 0x8


def configurar_sesion_audio_ios() -> bool:
    """Configura `AVAudioSession` para grabación + salida por el parlante principal del iPhone."""
    try:
        from pyobjus import autoclass, objc_str
        from pyobjus.dylib_manager import load_framework

        try:
            load_framework("/System/Library/Frameworks/AVFoundation.framework")
        except Exception:  # noqa: BLE001
            pass

        AVAudioSession = autoclass("AVAudioSession")
        session = AVAudioSession.sharedInstance()
        categoria = objc_str("AVAudioSessionCategoryPlayAndRecord")
        opciones = _OPT_DEFAULT_TO_SPEAKER | _OPT_ALLOW_BLUETOOTH | _OPT_MIX_WITH_OTHERS
        session.setCategory_withOptions_error_(categoria, opciones, None)
        session.setActive_error_(True, None)
        return True
    except Exception as error:  # noqa: BLE001
        print(f"[Wynik] AVAudioSession aviso: {error}")
        return False


class SalidaAudioIOS:
    """Stream de salida PCM en tiempo real para iOS (AVAudioEngine con respaldo a audiostream)."""

    def __init__(
        self,
        sample_rate: int,
        generar_bloque: Callable[[int], np.ndarray],
        blocksize: int = 1024,
    ):
        self.sample_rate = int(sample_rate)
        self._generar_bloque = generar_bloque
        self.blocksize = int(blocksize)
        self._activo = False
        self._hilo: Optional[threading.Thread] = None
        self._engine = None
        self._player = None
        self._formato = None
        self._audiostream_out = None
        self._audiostream_src = None

    def start(self) -> bool:
        """Inicia la salida nativa en iOS. Devuelve False si no se pudo inicializar."""
        configurar_sesion_audio_ios()
        if self._iniciar_av_audio_engine():
            return True
        if self._iniciar_audiostream():
            return True
        return False

    def _iniciar_av_audio_engine(self) -> bool:
        try:
            from pyobjus import autoclass
            from pyobjus.dylib_manager import load_framework

            try:
                load_framework("/System/Library/Frameworks/AVFoundation.framework")
            except Exception:  # noqa: BLE001
                pass

            AVAudioEngine = autoclass("AVAudioEngine")
            AVAudioPlayerNode = autoclass("AVAudioPlayerNode")
            AVAudioFormat = autoclass("AVAudioFormat")
            AVAudioPCMBuffer = autoclass("AVAudioPCMBuffer")

            engine = AVAudioEngine.alloc().init()
            player = AVAudioPlayerNode.alloc().init()
            formato = AVAudioFormat.alloc().initStandardFormatWithSampleRate_channels_(
                float(self.sample_rate), 1
            )
            if formato is None:
                return False

            engine.attachNode_(player)
            mixer = engine.mainMixerNode
            if callable(mixer):
                mixer = mixer()
            engine.connect_to_format_(player, mixer, formato)
            engine.prepare()
            ok = engine.startAndReturnError_(None)
            if not ok:
                return False
            player.play()

            self._engine = engine
            self._player = player
            self._formato = formato
            self._pcm_buffer_cls = AVAudioPCMBuffer
            self._activo = True
            self._hilo = threading.Thread(
                target=self._bucle_av_audio_engine,
                name="wynik-salida-ios",
                daemon=True,
            )
            self._hilo.start()
            return True
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] AVAudioEngine salida no disponible: {error}")
            self._limpiar_av_audio_engine()
            return False

    def _bucle_av_audio_engine(self) -> None:
        """Alimenta `AVAudioPlayerNode` con bloques PCM `float32` continuos."""
        duracion_bloque = self.blocksize / float(self.sample_rate)
        proximo = time.monotonic()
        while self._activo and self._player is not None:
            try:
                muestras = self._generar_bloque(self.blocksize)
                buf = self._pcm_buffer_cls.alloc().initWithPCMFormat_frameCapacity_(
                    self._formato, self.blocksize
                )
                if buf is None:
                    break
                buf.frameLength = self.blocksize
                canales_ptr = buf.floatChannelData
                if callable(canales_ptr):
                    canales_ptr = canales_ptr()
                if canales_ptr is not None:
                    ptr_val = getattr(canales_ptr, "arg_ref", None) or int(canales_ptr)
                    chan0 = ctypes.c_void_p.from_address(ptr_val).value
                    if chan0:
                        ctypes.memmove(chan0, muestras.ctypes.data, self.blocksize * 4)
                        self._player.scheduleBuffer_completionHandler_(buf, None)
            except Exception as error:  # noqa: BLE001
                print(f"[Wynik] Error alimentando AVAudioEngine: {error}")
                break
            proximo += duracion_bloque
            espera = proximo - time.monotonic()
            if espera > 0.001:
                time.sleep(espera)
            elif espera < -0.2:
                proximo = time.monotonic()

    def _iniciar_audiostream(self) -> bool:
        try:
            from audiostream import get_output
            from audiostream.sources.thread import ThreadSource

            generar = self._generar_bloque
            blocksize = self.blocksize

            class _FuenteMezclador(ThreadSource):
                def get_bytes(self_src):
                    bloque = generar(blocksize)
                    i16 = (np.clip(bloque, -1.0, 1.0) * 32767.0).astype(np.int16)
                    return i16.tobytes()

            salida = get_output(channels=1, rate=self.sample_rate, buffersize=blocksize)
            fuente = _FuenteMezclador(salida)
            fuente.start()
            self._audiostream_out = salida
            self._audiostream_src = fuente
            self._activo = True
            return True
        except Exception as error:  # noqa: BLE001
            print(f"[Wynik] audiostream salida no disponible: {error}")
            return False

    def _limpiar_av_audio_engine(self) -> None:
        player, self._player = self._player, None
        engine, self._engine = self._engine, None
        self._formato = None
        if player is not None:
            try:
                player.stop()
            except Exception:  # noqa: BLE001
                pass
        if engine is not None:
            try:
                engine.stop()
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        self._activo = False
        hilo, self._hilo = self._hilo, None
        if hilo is not None and hilo is not threading.current_thread() and hilo.is_alive():
            hilo.join(timeout=0.5)
        self._limpiar_av_audio_engine()
        src, self._audiostream_src = self._audiostream_src, None
        self._audiostream_out = None
        if src is not None:
            try:
                src.stop()
            except Exception:  # noqa: BLE001
                pass

    def close(self) -> None:
        self.stop()
