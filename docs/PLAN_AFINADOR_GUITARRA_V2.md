# Plan de Mejora del Afinador de Guitarra (Wynik V2)

Este documento especifica las dos fases de trabajo para:
1. **Diagnosticar y corregir la calibración/detección del motor del afinador** antes de tocar la interfaz.
2. **Promover el afinador a una vista exclusiva de guitarra accesible desde la vista principal**, inspirada en el flujo y claridad visual de **TunerPro** (dial semicircular, modo `AUTO`/manual, selector de afinación y clavijero interactivo de 6 cuerdas).

> **Regla de ejecución:** No iniciar la Fase 2 hasta que la Fase 1 pase todas las pruebas unitarias y valide correctamente grabaciones reales de guitarra por micrófono.

---

## Contexto actual del repositorio

- **Motor DSP y estado:** `audio/afinador.py` (`ConfiguracionAfinador`, `LecturaAfinador`, `MedicionAfinador`, `ControladorAfinador`) y `audio/estimador_yin.py` (`EstimadorYin`, `refinar_fundamental`).
- **Afinaciones definidas:** `nucleo/instrumentos.py` (`AFINACIONES_GUITARRA`: `estandar`, `drop_d`, `medio_tono_abajo`, `re_abierta`).
- **UI actual:** `vistas/widgets/afinador_widget.py` (`AfinadorWidget`, `MedidorAfinador`, `OpcionCuerdaAfinador`) embebido solo dentro de `Ajustes` en `vistas/wynik.kv` y controlado desde `vistas/app.py` (`alternar_afinador`, `_activar_captura_afinador`, `cerrar_afinador`).
- **Pruebas actuales:** `tests/test_afinador.py` y documentación previa en `docs/AFINADOR_GUITARRA.md`.

---

## Fase 1: Diagnóstico real, calibración DSP y detección robusta de cuerda

**Modelo sugerido:** Claude Opus 5.5 (Medium).

### 1.1 Causas raíz identificadas en el código actual
Al comparar el afinador de Wynik con TunerPro en una guitarra real, se presentan dos fallos: (a) a veces no detecta la nota y (b) a veces asigna el número de cuerda equivocado. En el código actual existen cuatro causas concretas:

1. **Umbral YIN y confianza excesivamente estrictos (`audio/afinador.py`):**
   - `EstimadorYin` se instancia con `umbral=0.012` (en YIN estándar suele estar entre `0.10` y `0.15`) y se exige `CONFIANZA_MINIMA = 0.90`.
   - Una guitarra real con micrófono de laptop/celular tiene ruido de ataque, inarmonicidad de cuerdas entorchadas y ruido de sala; es habitual que la confianza real sea `0.78–0.90`. Un solo bloque bajo `0.90` dispara `_limpiar_altura()` y muestra `"insuficiente"`.
2. **Saltos por armónicos / error de octava al elegir cuerda (`audio/afinador.py` y `audio/estimador_yin.py`):**
   - En cuerdas graves (**6.ª E2 = 82.4 Hz** y **5.ª A2 = 110 Hz**), muchos micrófonos atenúan la fundamental y dejan dominantes el 2.º o 3.º armónico.
   - `_medir_altura()` selecciona la cuerda únicamente con `min(distancias)` en cents, sin validar relación armónica ni rango de captura por cuerda:
     - 2.º armónico de E2 (`164.8 Hz`) cae cerca de la **4.ª cuerda (D3, 146.8 Hz)**.
     - 3.º armónico de E2 (`247.2 Hz`) coincide casi exacto con la **2.ª cuerda (B3, 246.9 Hz)**.
     - 4.º armónico de E2 (`329.6 Hz`) coincide con la **1.ª cuerda (E4, 329.6 Hz)**.
   - La comprobación de subarmónicos en `estimador_yin.py` (`APERIODICIDAD_MINIMA_SUBARMONICO = 0.02`, `FACTOR_SUBARMONICO = 0.5`) no corrige estos casos cuando el armónico dominante tiene baja aperiodicidad.
3. **Reinicio demasiado agresivo ante micro-caídas y ataques cortos (`audio/afinador.py`):**
   - Cualquier bloque bajo `umbral_dbfs = -50.0` o con `bloque.estado` ejecuta `_reiniciar()`, borrando `_ventana`, `_cuerda` y `_frecuencias`.
   - `self._frecuencias = deque(maxlen=3)` (120 ms) y `self._confirmaciones < 2` (80 ms) hacen que el transiente del rasgueo enganche una cuerda errónea o parpadee.
4. **Falta de validación con audio real:**
   - `docs/AFINADOR_GUITARRA.md` indica que la precisión (±3 cents) solo se probó con ondas sintéticas.

### 1.2 Qué debe hacer el agente en la Fase 1
1. **Instrumentación y diagnóstico previo (antes de ajustar parámetros a ciegas):**
   - Crear un script CLI de diagnóstico temporal o de pruebas en `scripts/diagnostico_afinador.py` capaz de analizar archivos `.wav` (y señales sintéticas con fundamental débil / 2.º y 3.º armónico dominantes + ruido de sala) imprimiendo por frame: `dBFS`, frecuencia YIN cruda, aperiodicidad/confianza, candidatos subarmónicos, cuerda elegida y desviación en cents.
   - Si el usuario provee grabaciones `.wav` de su guitarra, correr el diagnóstico sobre ellas primero y registrar los hallazgos exactos antes de modificar el algoritmo.
2. **Mejoras en el pipeline DSP (`audio/afinador.py` y, si aplica, `audio/estimador_yin.py`):**
   - **Preprocesamiento de señal:** aplicar filtrado pasa-banda enfocado en guitarra (p. ej. ~65 Hz – 1200 Hz) para eliminar zumbido eléctrico / golpes graves y ruido de alta frecuencia antes de YIN.
   - **Calibración YIN y confianza:** ajustar `umbral` de YIN y `CONFIANZA_MINIMA` a valores realistas para guitarra real (con histéresis: umbral de entrada más exigente que el umbral de mantenimiento).
   - **Protección contra errores de octava y armónicos:**
     - Verificar subarmónicos (`f/2`, `f/3`) usando evidencia espectral/CMND o relación armónica cuando la frecuencia estimada coincide con un múltiplo de E2/A2/D3.
     - En modo **manual** (`cuerda_manual != None`), priorizar la búsqueda alrededor de la frecuencia objetivo de esa cuerda (p. ej. ±700 cents) para evitar saltos a octavas superiores.
     - En modo **AUTO**, exigir mayor estabilidad para cambiar de cuerda (p. ej. confirmación tras descartar el ataque inicial y margen de histéresis en cents).
   - **Estabilidad temporal (hold + suavizado):**
     - No borrar la lectura en el primer frame ruidoso: mantener la última lectura válida durante un *hold* breve (~250–400 ms) o degradar suavemente antes de pasar a `"escuchando"` / `"esperando"`.
     - Suavizar la desviación en cents (mediana + filtro exponencial/EMA) para que la aguja no tiemble, manteniendo respuesta ágil al girar la clavija.
     - Mantener la precisión dentro de **±3 cents** en estado `"afinada"` (y verificar que `la4` configurado en Ajustes se respete siempre).
3. **Pruebas unitarias (`tests/test_afinador.py`):**
   - Mantener todas las pruebas existentes pasando.
   - Agregar casos realistas de guitarra:
     - Cuerda 6.ª (E2) y 5.ª (A2) con fundamental atenuada (-12 dB respecto al 2.º/3.º armónico) → debe detectar 6.ª/5.ª cuerda, nunca 4.ª (D3) ni 2.ª (B3).
     - Señal con ruido blanco/ambiente moderado (SNR ~15–20 dB) → no debe caerse a `"insuficiente"`.
     - Transiente de ataque + decaimiento natural (ADSR) → detección estable sin parpadeo.
     - Modo manual bloqueado en una cuerda desafinada ±200 cents → no cambia de cuerda ni salta de octava.
     - Ejecutar `pytest` completo y verificar cero regresiones.

### 1.3 Criterio de salida de Fase 1
- `pytest` pasa al 100%.
- El script de diagnóstico confirma detección estable y cuerda correcta en las 6 cuerdas (tanto en señales realistas con armónicos fuertes como en prueba directa con guitarra real).

---

## Fase 2: Vista exclusiva de guitarra en la pantalla principal (estilo TunerPro)

**Modelo sugerido:** Claude Sonnet 5.5 (Medium).

### 2.1 Objetivo funcional y de navegación
- Promover el afinador desde Ajustes a una **vista dedicada y exclusiva para guitarra** accesible directamente desde la **vista principal** (`MenuScreen` / barra o acceso principal de Wynik), conservando coherencia con el estilo visual actual de Wynik (`vistas/tema.py`) pero adoptando la ergonomía clara de **TunerPro**.
- Gestionar el ciclo de vida del micrófono de forma limpia y segura en `vistas/app.py`:
  - Iniciar captura al entrar a la vista del afinador (solicitando permiso de micrófono si corresponde).
  - Detener y liberar el flujo de entrada automáticamente al salir de la pantalla o cambiar a práctica/partitura, sin conflictos con el resto de Wynik.
  - Conservar el acceso desde Ajustes solo si no duplica estado (o redirigir desde Ajustes a esta nueva pantalla dedicada).

### 2.2 Componentes visuales requeridos (referencia: TunerPro)
1. **Encabezado de la vista:**
   - Botón volver / navegación clara hacia la pantalla principal.
   - Selector de afinación visible arriba a la izquierda (p. ej. `Guitarra 6 cuerdas > Estándar`, permitiendo cambiar entre `Estándar`, `Drop D`, `Medio tono abajo`, `Re abierta`).
   - Interruptor **`AUTO`** arriba a la derecha:
     - `AUTO ON`: detecta automáticamente qué cuerda estás tocando.
     - `AUTO OFF`: modo manual bloqueado en la cuerda seleccionada en el clavijero.
2. **Dial semicircular de afinación (centro superior):**
   - Arco semicircular graduado de **`-20` a `+20` cents** (marcas en `-20, -16, -12, -7, -3, 0, +3, +7, +12, +16, +20`) con línea central verde de referencia.
   - Indicador textual claro sobre el arco: **`Subir tensión`** (grave), **`Bajar tensión`** (aguda), **`Afinada`** (verde dentro de ±3 cents) o **`Toca una cuerda`** (en espera).
   - Sector iluminado dinámico desde el centro hacia la aguja (naranja/ámbar cuando está desafinada, verde al afinar) + aguja blanca fluida con **insignia numérica** de la desviación en cents (clamp visual al rango del arco).
   - Debajo del arco: **nota grande centrada** (ej. `D`, `E`, `A`, `G`, `B`) y **frecuencia detectada en Hz** (ej. `146.8 Hz` o `162 Hz`).
3. **Clavijero interactivo de guitarra (mitad inferior):**
   - Dibujo vectorial limpio en Kivy `Canvas` (estilo coherente con `vistas/widgets/ilustraciones.py` y responsive para escritorio, iOS y Android) de un **clavijero 3+3**:
     - Lado izquierdo (de arriba a abajo): cuerdas **4.ª (`D`)**, **5.ª (`A`)**, **6.ª (`E`)** (ajustando las etiquetas dinámicamente según la afinación elegida, p. ej. `D` en 6.ª para Drop D).
     - Lado derecho (de arriba a abajo): cuerdas **3.ª (`G`)**, **2.ª (`B`)**, **1.ª (`E`)**.
   - **Botones circulares** a los costados de cada clavija + interacción táctil/clic sobre cada botón o clavija:
     - Al pulsar una cuerda: cambia a modo manual (o selecciona esa cuerda objetivo), **resalta el botón, la clavija y la cuerda trazada desde la cejuela hasta el poste correspondiente**, y reproduce el **tono de referencia** (`SonidoGuia`) con pausa de escucha durante el tono para no retroalimentar el micrófono.
     - En modo `AUTO`, al detectar una cuerda, resalta automáticamente la clavija, el botón circular y la línea de la cuerda activa.
     - Al lograr `"afinada"` estable en una cuerda, feedback visual claro (color verde / check sutil en el botón de esa cuerda).

### 2.3 Requisitos técnicos y multiplataforma
- Todo el dibujo del dial y el clavijero debe ser **vectorial/escalable** (`dp`/`sp`, proporciones relativas) para verse bien tanto en ventana de escritorio (macOS/Windows/Linux) como en pantalla vertical móvil (Android/iOS).
- Mantener la separación de capas: **ninguna lógica DSP dentro de `vistas/`**; la UI solo consume `LecturaAfinador` desde `ControladorAfinador`.
- Mantener soporte del botón/tono de referencia y del valor `la4` configurado en Ajustes.
- Agregar/actualizar pruebas de integración ligera de estados del widget si aplica y asegurar que `pytest` completo pase sin errores.
