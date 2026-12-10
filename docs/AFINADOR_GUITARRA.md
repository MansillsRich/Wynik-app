# Afinador de guitarra de Wynik

## Uso

1. Ejecuta `python main.py` desde la raíz del repositorio con las dependencias de escritorio instaladas.
2. Abre **Ajustes → Afinación de la guitarra**. Elige Estándar, Drop D, Medio tono abajo o Re abierta y pulsa **Abrir afinador de guitarra**.
3. Pulsa una sola cuerda y déjala sonar. **Automático** selecciona el objetivo más cercano. También puedes pulsar una de las seis cuerdas para fijarla en modo **Manual**. En ese modo puedes afinar cuerdas alejadas de su objetivo, incluso cuando la aguja llega al extremo de la escala.
4. Si aparece **↑ Demasiado grave**, sube la afinación. Si aparece **↓ Demasiado aguda**, bájala. **✓ Cuerda afinada** confirma varias mediciones dentro de ±3 cents. La nota grande incluye la octava. Las frecuencias detectada y objetivo aparecen debajo, junto a la desviación.
5. Pulsa **Reproducir nota objetivo** para escuchar la cuerda activa al volumen de referencia configurado en Ajustes. El panel pausa la medición mientras suena el tono y durante una guarda breve de salida. Puedes elegir manualmente una cuerda para escucharla antes de tocar.
6. Pulsa **Cerrar afinador** o vuelve a la pantalla anterior. El afinador vuelve a estar cerrado al regresar a Ajustes.

El afinador usa el valor **La4** de Ajustes y funciona localmente, sin importar una partitura. Si muestra **Señal insuficiente**, deja sonar una sola cuerda con claridad y revisa la entrada y la sensibilidad. Si el dispositivo se desconecta, conecta el micrófono, cámbialo en Ajustes o vuelve a abrir el afinador.

## Procesamiento y recursos

- `audio/afinador.py` toma bloques continuos de `ColaDeBloques`, usa la tasa real de la captura y estima la altura en un hilo dedicado con `EstimadorYin`. Comprueba nivel, confianza y rango, y reinicia la ventana si hay desbordes o huecos entre índices de muestra.
- Los objetivos se derivan de `AFINACIONES_GUITARRA` en su orden interno de 1.ª a 6.ª, con `midi_a_frecuencia` y el La4 vigente. En modo automático se confirma el cambio de cuerda en dos mediciones y se aplica histéresis cerca del punto medio. Una mediana breve estabiliza la lectura. La desviación usa `1200 × log₂(frecuencia detectada / frecuencia objetivo)` y se muestra completa aunque el medidor tenga un recorrido de −50 a +50 cents.
- El panel consulta la última lectura desde `Clock` cada 40 ms y usa la interpolación de `MedidorCents` en una subclase semicircular. La detección usa el umbral de ruido de Ajustes, con el valor por defecto, el medido durante la calibración o el de sensibilidad manual, según corresponda.
- Ajustes conserva un único flujo de entrada. Mientras el panel está abierto, el afinador consume su cola y el medidor recibe de él el nivel dBFS. Al cerrar, se detiene el hilo y el medidor vuelve a leer la cola. El flujo de entrada de Ajustes se cierra al salir de la pantalla. La calibración, la prueba de sensibilidad y el cambio de dispositivo suspenden ese flujo antes de abrir otro.
- La referencia usa `SonidoGuia`, `sintetizar` y un `MezcladorSalida` propio. El afinador descarta el audio de entrada durante el tono y durante 350 ms de guarda. Al reanudar, toma una ventana nueva. Al cerrar el panel se cancelan sus actualizaciones y se detiene la salida.

## Verificación

Desde la raíz del repositorio:

```powershell
python -m unittest discover -s tests -v
```

Para probar la interfaz con datos aislados en PowerShell:

```powershell
$env:WYNIK_DATOS = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ("wynik-afinador-" + [guid]::NewGuid()))).FullName
python main.py
```

- Línea base en Windows con Python 3.12.3. **55 de 55** pruebas aprobadas.
- Suite final en Windows con Python 3.13.13 y las dependencias fijadas de escritorio. **73 de 73** pruebas aprobadas, incluidas 18 del afinador. Se ejercitaron las cuatro afinaciones, tres tasas de muestreo, señales débiles y ruidosas, armónicos, cambios de objetivo, pausa, discontinuidades y recuperación de recursos.
- Prueba gráfica en Windows con Python 3.13.13, datos temporales y entrada sintética. Arranque, desplazamiento y panel en ventanas de 1040 × 720, 412 × 915 y 360 × 340. Se comprobó una sola captura activa durante apertura y cierre repetidos, calibración, cambio de dispositivo, fallo de apertura, reconexión y salida de Ajustes. La salida de referencia se simuló para verificar el descarte de sus bloques de entrada y la reanudación.
- Prueba de PortAudio en Windows. La entrada real a 44 100 Hz entregó 24 bloques, la salida silenciosa completó su reproducción y ambos flujos se cerraron.

## Límites

El afinador está orientado a cuerdas individuales. Una señal formada casi exclusivamente por un armónico puede ser ambigua. El margen de ±3 cents se comprobó con señales sintéticas. Queda pendiente medir la precisión con una guitarra real y verificar el comportamiento con altavoces, ruido de sala y distintos dispositivos. La ejecución en Linux, macOS y dispositivos móviles queda pendiente.
