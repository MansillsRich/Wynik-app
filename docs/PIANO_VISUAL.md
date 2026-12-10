# Teclado y cascada de piano en práctica

## Geometría y sincronización

El máximo anterior de 42 dp por tecla blanca hacía que el teclado y la cascada quedaran centrados en una fracción del ancho en ventanas grandes. Ahora ambos usan la misma geometría MIDI y ocupan el ancho interior con márgenes de 10 dp a cada lado. Las teclas negras conservan el 62 % del ancho y el 60 % de la altura de las blancas, con su centro entre ellas. En tramos densos se muestran las etiquetas que caben sin invadir la tecla vecina. El texto de práctica sigue mostrando la nota o acorde esperado.

El rango parte de `rango_teclado` y tiene en cuenta las notas que entran en el horizonte visual de 2,5 s, incluidas las sostenidas. Si las notas siguen cabiendo y la diferencia de extensión es de una octava o menos, conserva el rango anterior. En la disposición ancha de piano se reservan primero las alturas de la evaluación y los controles para evitar su solapamiento con la partitura y entre sí.

El reloj anterior consultaba un atributo inexistente del controlador y podía reanclar la animación al ataque seleccionado. En **Seguir tempo** se consulta el reloj del controlador en cada ciclo gráfico y se usa el origen de ataques de la sesión, incluida su alineación. El inicio de la barra llega a la línea de ejecución en el ataque y su longitud representa la duración escalada por el tempo configurado. El pentagrama conserva su avance por el índice de práctica. La vista queda fija en pausa y durante la cuenta de reanudación. En **Esperar nota**, el movimiento parte del cambio de nota que emite la práctica y se interpola solo en pantalla hasta el siguiente ataque.

## Renderizado

El teclado antes se reconstruía desde el dibujo tanto al recibir una actualización de práctica como al avanzar el reloj visual. Ahora el fondo, las teclas en reposo y el recorte se mantienen mientras no cambien las dimensiones, el rango o la notación. Las barras reutilizan las instrucciones de sus formas y los recursos de texto. En cada ciclo se mueve el tramo visible y se actualizan los resaltados que cambian. Se detienen las actualizaciones de la cascada y se libera el lienzo de piano al salir de práctica.

## Mediciones

Medición aislada del widget en Windows, Python 3.13.13, Kivy 2.3.1 y NVIDIA RTX 3050. Misma ventana lógica de 1280 × 720, mismo rango de 24 semitonos y secuencia sintética de 4 000 ataques de tres notas con duraciones cortas y sostenidas. Se midieron siete segundos después del calentamiento en cada versión. La cadencia cuenta ciclos de Kivy y no mide la frecuencia de presentación del monitor. El tiempo de dibujo mide el trabajo de Python en el hilo de interfaz.

| Métrica | Antes | Después |
| --- | ---: | ---: |
| Ciclos por segundo de Kivy | 73,7 | 83,1 |
| Intervalo entre ciclos, percentil 95 | 16,20 ms | 13,07 ms |
| Mayor intervalo entre ciclos | 30,51 ms | 43,92 ms |
| Tiempo de dibujo, mediana | 2,83 ms | 0,30 ms |
| Tiempo de dibujo, percentil 95 | 3,47 ms | 1,25 ms |
| Mayor tiempo de dibujo | 14,58 ms | 2,25 ms |
| CPU del proceso, equivalente de un núcleo | 90,1 % | 27,1 % |
| Memoria residente al final | 120,6 MiB | 135,7 MiB |
| Instrucciones de lienzo en la muestra final | 947 | 1 785 |

El lienzo conserva más instrucciones en memoria y la vista incluye todo el horizonte. La versión anterior truncaba los candidatos a 20 ataques próximos. La medición aislada no incluye el coste del pentagrama ni demuestra una cadencia determinada con audio en todos los equipos.

## Validación

- Línea base de **73 pruebas aprobadas**. Suite final de **79 pruebas aprobadas**, incluidas seis pruebas de geometría y sincronización visual.
- Ventanas de 800 × 600, 1040 × 720, 1280 × 720, 1366 × 768, 1920 × 1080, 416 × 916 y 360 × 340. La prueba gráfica comprobó ancho útil, alineación de acordes, controles separados, redimensionamiento en marcha, maximización y restauración.
- Con `WYNIK_DATOS` temporal, la práctica de piano reconoció una señal de 440 Hz inyectada por la entrada simulada y la evaluó como correcta. También se comprobó la cuenta, la pausa, la reanudación, el final, el reinicio, el modo de espera y la cancelación de actualizaciones al salir. Se inició una práctica de guitarra y se comprobó su guía.
- En una prueba corta con el micrófono real, el motor procesó 26 bloques a 44 100 Hz con cada perfil, piano y guitarra, sin descartes ni desbordes. Quedan pendientes las sesiones con instrumentos acústicos y la medición conjunta de audio y gráficos bajo carga sostenida.

## Comprobación manual

Ejecuta `python main.py`, carga una partitura de piano con sostenidos, acordes y notas largas, y abre la vista de pentagrama. Empieza en **Seguir tempo** y redimensiona la ventana mientras caen las notas. Comprueba que las barras se mantengan centradas sobre sus teclas y que su posición se conserve durante la pausa y la cuenta de reanudación. En **Esperar nota**, toca la nota objetivo para que avance la vista. Ejecuta `python -m unittest discover -s tests -v` para repetir las pruebas automatizadas.
