# Wynik 🎵 - Práctica Musical Interactiva en Tiempo Real

Wynik es una aplicación avanzada diseñada para la práctica musical interactiva. Funciona como un entrenador personal virtual, permitiendo al usuario cargar partituras complejas (MusicXML) y recibir *feedback* inmediato sobre su rendimiento al tocar notas en instrumentos virtuales o reales a través del micrófono.

El objetivo de Wynik es cerrar la brecha entre el estudio teórico y la aplicación práctica, proporcionando una herramienta robusta y configurable para músicos de todos los niveles.

## 💡 Funcionalidades Clave

*   **Soporte MusicXML:** Carga completa de archivos MusicXML, interpretando estructuras musicales complejas (partes, eventos, tempo).
*   **Importación de PDF e imágenes (escritorio):** Audiveris convierte partituras digitales, escaneos e imágenes a MusicXML. Si Audiveris no está disponible, Wynik también puede leer PDF vectoriales compatibles con fuentes musicales SMuFL.
*   **Feedback en Tiempo Real:** Utiliza el micrófono del dispositivo para analizar la frecuencia y el momento exactos en que se toca una nota.
    *   Evalúa si la nota tocada es correcta.
    *   Evalúa la precisión rítmica y temporal (*timing*).
*   **Representaciones Visuales Múltiples:** Muestra la nota esperada utilizando múltiples visualizadores, adaptándose al instrumento seleccionado:
    *   Pentagrama tradicional (notación musical).
    *   Diapasón de Guitarra.
    *   Teclado de Piano.
*   **Núcleo Musical Independiente:** La lógica central del proyecto (`nucleo`) está desacoplada de la interfaz gráfica y del hardware de audio, garantizando modularidad y mantenibilidad.

## 🎸 Alcance de Instrumentos

El motor de análisis de audio (basado en YIN para notas individuales y saliencia armónica para polifonía en el rango MIDI 21–108, **A0–C8**) detecta frecuencia fundamental y armónicos sin depender de un timbre único.

*   **Perfiles definidos en `nucleo.instrumentos`:**
    *   **Guitarra (`disponible`):** rango E2–E6 (MIDI 40–88), con transposición habitual de escritura (`-12` semitonos), afinaciones alternativas y guía visual de diapasón.
    *   **Piano (`disponible`):** rango A0–C8 (MIDI 21–108), con refinamiento de fundamental para compensar inarmonicidad de cuerdas y guía visual de teclado.
    *   **Flauta (`experimental`):** rango C4–C7 (MIDI 60–96), con parámetros genéricos de detección.
*   **Otros instrumentos compatibles (detección tonal general):** siempre que el instrumento produzca notas con altura definida dentro del rango del perfil activo (por ejemplo, usando el rango amplio de Piano A0–C8), la aplicación puede procesar otros instrumentos como:
    *   **Teclados y láminas tonales:** xilófono, marimba, vibráfono, metalófono, glockenspiel, kalimba, acordeón, melódica, órgano y sintetizador.
    *   **Cuerdas pulsadas y frotadas:** ukelele, charango, mandolina, arpa, bajo (hasta A0), violín, viola, violonchelo y contrabajo.
    *   **Vientos (madera y metal) y voz:** flauta traversa, quena, armónica, clarinete, oboe, saxofón, trompeta, trombón y canto.
*   **Limitaciones actuales:**
    *   **Percusión sin altura definida:** instrumentos como batería, caja, platillos o cajón no son compatibles al no tener frecuencia fundamental estable.
    *   **Instrumentos transpositores:** el detector analiza la altura real que suena; si la partitura MusicXML está escrita transpuesta (p. ej. saxofón o clarinete) sin etiqueta `<transpose>`, habrá diferencia de tono respecto a lo escrito.
    *   **Guías visuales y calibración:** solo Guitarra y Piano cuentan con guía visual de digitación y parámetros calibrados específicamente; otros instrumentos pueden requerir ajustar umbrales de ataque o YIN si tienen ataques muy suaves o vibrato amplio.

## ⚙️ Arquitectura Técnica (Para Desarrolladores)

Wynik está construido con una arquitectura limpia que separa completamente las preocupaciones:

1.  **`wynik.nucleo.musica`:** El corazón teórico del sistema. Gestiona todas las reglas musicales, tolerancias de frecuencia, cálculos de tempo y la secuencia lógica de eventos sin depender de ninguna GUI o librería de audio externa (solo usa librerías estándar).
2.  **`wynik.nucleo.instrumentos`:** Define perfiles de instrumentos específicos, estableciendo los rangos sonoros válidos y las convenciones de representación gráfica para cada tipo de instrumento (piano, guitarra, flauta, etc.).
3.  **`wynik.nucleo.importador_musicxml`:** Maneja la compleja tarea de leer y parsear el formato MusicXML utilizando `music21`, traduciendo la notación en una estructura de datos usable por el núcleo.
4.  **`servicios.omr_service`:** Integra la **CLI de [Audiveris](https://github.com/Audiveris/audiveris)** en escritorio para convertir partituras en PDF o imagen a MusicXML antes de cargarlas en el flujo estándar (deshabilitado en Android). Crédito a Audiveris por el motor OMR externo.

> **Base Tecnológica:** Kivy/KivyMD para la interfaz gráfica (GUI). Python 3.13 como lenguaje principal, con un fuerte enfoque en la eficiencia y estabilidad del procesamiento de señales de audio (`sounddevice`).

## 🛠️ Instalación (Escritorio)

Wynik requiere Python 3.13 y acceso a micrófono. Sigue estos pasos para configurar tu entorno:

**Requisitos Previos:**
*   Python 3.13 instalado.
*   Un micrófono funcional conectado al sistema operativo.
*   ***[IMPORTANTE]*** **(Linux):** Puede que necesites instalar dependencias del sistema como `libcairo2-dev` y `pkg-config`.

**Pasos de Instalación:**

```bash
# 1. Crear un entorno virtual (recomendado)
python3.13 -m venv .venv

# 2. Activar el entorno
source .venv/bin/activate # En Windows: .venv\Scripts\activate

# 3. Instalar todas las dependencias necesarias
pip install -r requirements-escritorio.txt
```

En Windows, instala [Audiveris 5.11.0 x64](https://github.com/Audiveris/audiveris/releases/tag/5.11.0) para habilitar PDF escaneados e imágenes al ejecutar `main.py` desde VS Code. Su instalador incluye Java. Wynik busca la instalación habitual en `Program Files` y en `PATH`. Para una instalación personalizada, configura `WYNIK_AUDIVERIS_BIN` con la ruta completa a `Audiveris.exe` en el entorno desde el que arrancas Wynik.

Para generar el ejecutable de Windows y su instalador, pasa a la compilación la carpeta completa de Audiveris que contiene `Audiveris.exe`, `app` y `runtime`. El empaquetado conserva esa estructura junto a `Wynik.exe` e Inno Setup instala ambas aplicaciones juntas. Los binarios de Audiveris se distribuyen sin modificaciones. Su licencia y código fuente están disponibles en el [repositorio de Audiveris](https://github.com/Audiveris/audiveris/tree/5.11.0).

```powershell
python -m pip install -r scripts/requirements-windows-build.txt
.\scripts\build_windows.ps1 -AudiverisDir "C:\Program Files\Audiveris"
```

Para comprobar una conversión desde terminal se puede ejecutar `python main.py --convertir-omr "partitura.pdf" "carpeta-salida"` o `Wynik.exe --convertir-omr "partitura.pdf" "carpeta-salida"`. Ambos usan el mismo conversor que **Importar partitura**. Usa una carpeta de salida vacía para cada partitura.
