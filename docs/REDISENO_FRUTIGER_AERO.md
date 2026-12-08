# Rediseño Visual Neo-Frutiger Aero — Especificación Técnica para Agente (Wynik)

> **Propósito:** Fuente de verdad para implementar el rediseño visual **Neo-Frutiger Aero** en Wynik (Python 3.13 + Kivy 2.3.1 + KivyMD 2.0.0), manteniendo 100 % la funcionalidad, el carácter local de la app y la estabilidad del motor de audio YIN.

---

## 0. Reglas duras (NO romper)

1. **Capas prohibidas:** NO modificar `nucleo/`, `audio/` ni `servicios/` (salvo exponer un dato de solo lectura si falta, por ejemplo nivel `dBFS` actual o fecha de última sesión). Respetar `nucleo ← audio ← servicios ← vistas`.
2. **Contratos `.kv` ↔ `WynikApp`:** NO renombrar propiedades ni métodos llamados desde `vistas/wynik.kv` o `vistas/componentes.kv` (`app.*`), ni alterar el parche `vistas/avisos.py::SnackbarWynik.init_fbos`.
3. **App 100 % local:** NO añadir login, perfiles de usuario, nube, notificaciones ni insignias *Premium*.
4. **Accesibilidad musical:** Los estados de evaluación (`correcta`, `desafinada`, `error`, `omitida`) SIEMPRE mantienen sus símbolos (`✓`, `≈`, `✗`, `−`) junto al color.
5. **Rendimiento de audio:** Prohibido correr animaciones pesadas de redibujo continuo sobre el pentagrama mientras el micrófono captura audio. Todas las animaciones de portada deben detenerse en `on_leave` (`animar = False`).
6. **Pruebas limpias:** Al verificar la app en ejecución, usar siempre `WYNIK_DATOS=/tmp/wynik_ui_test python main.py` para no ensuciar los JSON locales del repo.

---

## 1. Assets del logotipo (`vistas/assets/`) y mockups de referencia (`docs/mockups/`)

### 1.1 Logotipo y assets gráficos glossy (`vistas/assets/`)
Archivos ya disponibles en `vistas/assets/` listos para usar con `Image(source=...)` en Kivy:
- `wynik_isotipo.png`: isotipo Nota Líquida «W» solo (barra superior junto al título `Wynik`, ícono de ventana `self.icon` y Buildozer).
- `wynik_logo_blanco.png`: isotipo + texto blanco `#FFFFFF` (para tarjetas oscuras `#0E5A62`).
- `fondo_aero.jpg`: fondo líquido Frutiger Aero (`1920×1080`) con degradado cielo-hielo, ondas vítreas en los costados y burbujas suaves para usar en `<Screen> canvas.before`.
- `ilustracion_portada.png`: ilustración cristalina transparente (`1280×720`) con pentagrama, notas, guitarra y piano para la tarjeta hero de `MenuScreen` (animar con flotación suave y reactividad).
- `icon_importar.png`, `icon_partituras.png`, `icon_progreso.png`, `icon_ajustes.png`: los 4 íconos principales glossy (`512×512`, PNG transparentes) para los mosaicos de `MenuScreen`.

Mantener siempre un fallback limpio si faltara algún archivo.

### 1.2 Mockups visuales de referencia (`docs/mockups/`)
Los 12 mockups ya están guardados en `docs/mockups/` y deben consultarse antes de editar cada pantalla:
- **Escritorio (`16:9`):** `inicio_desktop.jpg`, `preparar_desktop.jpg`, `practica_desktop.jpg`, `progreso_desktop.jpg`, `mis_partituras_desktop.jpg`, `ajustes_desktop.jpg`.
- **Móvil (`9:16`):** `inicio_movil.jpg`, `preparar_movil.jpg`, `practica_movil.jpg`, `progreso_movil.jpg`, `mis_partituras_movil.jpg`, `ajustes_movil.jpg`.

**Reglas de coherencia al leer los mockups:**
- Aplicar también en escritorio las dos mejoras finales de los mockups móviles refinados: selector `Ordenar: Recientes ▾` + total de notas + última fecha en *Mis partituras* (`mis_partituras_movil.jpg`) y controles secundarios planos/limpios sin bisel pesado en *Ajustes* (`ajustes_movil.jpg`).
- Omitir cualquier ícono decorativo de perfil, campana o etiqueta *Premium* que aparezca en `inicio_desktop.jpg` o `progreso_desktop.jpg` (Wynik es 100 % local).

---

## 2. Tokens de color (`vistas/tema.py`)

Conservar todos los nombres de constantes existentes en `vistas/tema.py` para compatibilidad inmediata con `.kv`, y agregar los tokens nuevos:

| Constante | Hex | RGBA (Kivy) | Uso |
|---|---|---|---|
| `FONDO` | `#EBF7FA` | `(0.922, 0.969, 0.980, 1.0)` | Fondo superior cielo-hielo |
| `FONDO_INFERIOR` | `#F5FBFD` | `(0.961, 0.984, 0.992, 1.0)` | Fondo inferior del degradado base |
| `SUPERFICIE` | `#FFFFFF` (82%) | `(1.000, 1.000, 1.000, 0.82)` | Tarjetas de vidrio esmerilado |
| `SUPERFICIE_2` | `#EAF5F8` (88%) | `(0.918, 0.961, 0.973, 0.88)` | Superficies secundarias / campos |
| `SUPERFICIE_LIMPIA` | `#FAFEFF` (96%) | `(0.980, 0.996, 1.000, 0.96)` | Pentagrama y guía («Aero Limpio») |
| `BORDE` | `#CBE8EF` | `(0.796, 0.910, 0.937, 1.0)` | Borde fino de tarjetas (`1 dp`) |
| `BORDE_CONTROL` | `#B8D6DE` | `(0.722, 0.839, 0.871, 1.0)` | Borde limpio de botones secundarios |
| `PRIMARIO` | `#0E5A62` | `(0.055, 0.353, 0.384, 1.0)` | Inicio degradado hero / acento profundo |
| `PRIMARIO_OSCURO` | `#094148` | `(0.035, 0.255, 0.282, 1.0)` | Contraste sobre primario |
| `PRIMARIO_AQUA` | `#19A7B8` | `(0.098, 0.655, 0.722, 1.0)` | Activos, filtros, fin degradado hero |
| `PRIMARIO_SUAVE` | `#D7F1F5` | `(0.843, 0.945, 0.961, 1.0)` | Fondos suaves de píldoras activas |
| `ESMERALDA` | `#2DBE7F` | `(0.176, 0.745, 0.498, 1.0)` | Barras líquidas, modo activo, CTA *Practicar* |
| `ACENTO` | `#F29F3D` | `(0.949, 0.624, 0.239, 1.0)` | Acento ámbar (gota del logo / avisos) |
| `ACENTO_SUAVE` | `#FEF1DF` | `(0.996, 0.945, 0.875, 1.0)` | Fondo suave de avisos |
| `TINTA` | `#10323A` | `(0.063, 0.196, 0.227, 1.0)` | Títulos y texto principal |
| `TINTA_SUAVE` | `#4A6B73` | `(0.290, 0.420, 0.451, 1.0)` | Subtítulos, metadatos, fechas |
| `TINTA_TENUE` | `#749199` | `(0.455, 0.569, 0.600, 1.0)` | Placeholders / texto inactivo |
| `CORRECTO` | `#1FA35B` | `(0.122, 0.639, 0.357, 1.0)` | Nota afinada `≤ ±25 cents` (`✓`) |
| `DESAFINADO` | `#D48817` | `(0.831, 0.533, 0.090, 1.0)` | Nota desafinada `±25..50 cents` (`≈`) |
| `ERROR` | `#D93E36` | `(0.851, 0.243, 0.212, 1.0)` | Nota incorrecta `> 50 cents` (`✗`) |
| `SOMBRA` | `#0E5A62` (10%) | `(0.055, 0.353, 0.384, 0.10)` | Sombra ambiental fría |
| `BRILLO_ESPECULAR` | `#FFFFFF` (24%) | `(1.000, 1.000, 1.000, 0.24)` | Reflejo superior en botones gel y hero |
| `HALO_ACTUAL` | `#19A7B8` (32%) | `(0.098, 0.655, 0.722, 0.32)` | Resplandor en la nota actual y guía |

---

## 3. Geometría y 4 niveles de superficie (`vistas/componentes.py`)

### Medidas (`dp`)
- `RADIO_HERO = 24`, `RADIO = 18` (tarjetas), `RADIO_BOTON = 14`, `RADIO_PEQUENO = 12`, `RADIO_PILDORA = height / 2`.
- `MARGEN = 16`, `HUECO = 12`, `ALTO_BARRA = 60`, `ALTO_BOTON = 48`, `ALTO_TOQUE = 44`, `ALTO_NAV_MOVIL = 64`.
- Tipografía sin cambios de familia: `WynikTexto` (`DejaVu Sans`) para notas/símbolos, `WynikTitulo` / `WynikRotulo` para encabezados y controles.

### Recetas en `canvas.before`
1. **Degradados cacheados (`textura_degradado`):** crear helper con caché en memoria usando `kivy.graphics.texture.Texture.create(size=(64, 1))` (horizontal) y `(1, 64)` (vertical) para evitar recrear texturas en cada redibujo.
2. **Tarjeta de vidrio esmerilado (`Tarjeta` / `Superficie`):**
   - Sombra `RoundedRectangle` desplazada `-2 dp` en Y (`SOMBRA`, radio `18 dp`).
   - Fondo `SUPERFICIE` (`rgba 1, 1, 1, 0.82`).
   - Borde `Line(rounded_rectangle=..., width=dp(1))` en `BORDE`.
   - Filete especular superior blanco (`rgba 1, 1, 1, 0.65`, `1.2 dp`) recortado `14 dp` en los costados.
3. **Botón primario gel (`Boton` variante `"primario"`):**
   - Relleno con textura degradada `PRIMARIO_AQUA → ESMERALDA` (o `PRIMARIO → PRIMARIO_AQUA` en hero).
   - Banda especular blanca superior (`rgba 1, 1, 1, 0.22`) en el 45 % superior; sin bisel pesado.
4. **Botón secundario limpio (estilo Ajustes refinado):**
   - Vidrio blanco plano `rgba(1, 1, 1, 0.78)` + borde fino `BORDE_CONTROL` (`1 dp`), cero bisel 3D y cero brillo pesado.
5. **Contenedor «Aero Limpio» (`PartituraWidget`, `GuiaInstrumentoWidget`):**
   - Fondo `SUPERFICIE_LIMPIA` (`0.96`), borde `BORDE` al `0.70`, cero brillos sobre el pentagrama.

---

## 4. Especificación por pantalla (`vistas/wynik.kv`)

- **Inicio (`MenuScreen`):**
  - Barra superior con `wynik_isotipo.png` + `Wynik` + botón ajustes.
  - Tarjeta hero con degradado `PRIMARIO → PRIMARIO_AQUA`, reflejo curvo superior, botón claro *Continuar / Importar partitura* e `IlustracionPortada` con notas/burbujas translúcidas.
  - Franja vítrea de 3 pasos (*1. Importa MusicXML → 2. Elige instrumento → 3. Toca y afina*).
  - 4 mosaicos vítreos (*Importar*, *Mis partituras*, *Progreso*, *Ajustes*) en 4 columnas (escritorio) o 2×2 (móvil `< 600 dp`).
  - Pie discreto con estado del micrófono y referencia `La4`.
- **Mis partituras (`ElegirPartituraScreen`):**
  - Buscador translúcido (`Buscar partitura...`), píldoras de filtro (*Todas*, *Guitarra*, *Piano*) y selector **Ordenar: Recientes ▾** (*Recientes*, *Precisión*, *Nombre*).
  - Tarjetas vítreas con ícono de instrumento en orbe cristalino, metadatos (`Instrumento · compás · BPM · N notas`), barra líquida de precisión (o insignia *Nueva*) y línea de **Última práctica** (*hoy*, *ayer*, *hace N días*, *Sin practicar*).
- **Preparar la práctica (`AjustesInicioScreen`):**
  - Reproductor de referencia con barra líquida degradada `PRIMARIO_AQUA → ESMERALDA`.
  - Selectores activos con borde luminoso cian (*Instrumento* / *Vista*) y esmeralda (*Modo*); CTA gel *Practicar* fijado abajo.
- **Práctica activa (`InterpreteScreen`):**
  - HUD superior con **Toca**, **Oído**, píldora de estado y **MedidorCents** translúcido (`-50…±25…+50`) con zona verde central.
  - Pentagrama y guía del instrumento en modo **«Aero Limpio»** con halo cian (`HALO_ACTUAL`) en la nota activa y en el traste/tecla correspondiente.
  - Botón principal *Pausar* en estilo gel con 2 anillos concéntricos suaves cuando el estado es `escuchando`.
- **Ajustes (`AjustesScreen`):**
  - Botones secundarios y opciones inactivas en estilo **secundario limpio** (sin brillo pesado).
  - Medidor visual `dBFS` en vivo (`-60` a `0 dBFS`) dentro de *Micrófono*, calibración *Ruido de fondo*, stepper `La4`, grilla 2×2 de *Afinación de la guitarra*, *Evaluación* y deslizador líquido de volumen.
- **Progreso (`ProgresoScreen`):**
  - Anillo de progreso con degradado aqua-esmeralda, gráfico de *Últimas sesiones* con relleno suave y tarjetas *Por partitura* con barras líquidas.
- **Navegación móvil (`Window.width < dp(600)`):**
  - Barra inferior translúcida fija (*Práctica*, *Partituras*, *Progreso*, *Ajustes*) con píldora aqua activa en las pantallas principales (oculta durante práctica activa).

---

## 5. Catálogo de animaciones (`kivy.animation.Animation`)

| Elemento | Duración | Curva | Comportamiento |
|---|---|---|---|
| Transición de pantalla | `0.24 s` | `out_cubic` | `SlideTransition` / fundido suave |
| Pulsación de botón | `0.08 s` / `0.12 s` | `out_quad` | Escala `0.97 → 1.0` + brillo `+0.08` |
| Cambio de filtro / tab | `0.18 s` | `out_cubic` | Desplazamiento y alfa de píldora activa |
| `IlustracionPortada` | `3.4 s` (loop) | `in_out_sine` | Flotación `±3 dp` (solo con `animar=True`) |
| Pulso botón *Pausar* | Tick `30 Hz` | `lerp 0.20` | 2 anillos reactivos al nivel `dBFS` |
| Aguja `MedidorCents` | Tick `30 Hz` | `lerp 0.25` | Movimiento amortiguado sin vibración |
| Acierto en nota y guía | `0.22 s` | `out_quad` | Halo verde `1.0× → 1.45×`, alfa `0.45 → 0` |
| Anillo y barras en Progreso | `0.55 s` | `out_cubic` | Llenado `0 → valor` en `on_enter` |
| Tarjetas en listas | `0.20 s` | `out_cubic` | Aparición con `stagger 50 ms` |

---

## 6. Plan de ejecución paso a paso (1 paso por iteración)

- **Paso 1 — Assets e ícono:** crear `vistas/assets/`, conectar `self.icon` con fallback seguro y verificar arranque limpio.
- **Paso 2 — `vistas/tema.py` y `vistas/componentes.py`:** actualizar tokens, añadir caché de `textura_degradado`, implementar los 4 niveles de superficie y microinteracción de pulsación.
- **Paso 3 — Inicio, Mis partituras y Ajustes:** aplicar nuevo layout en `vistas/wynik.kv`, `ilustraciones.py` y añadir ordenamiento/metadatos en biblioteca + estilo secundario limpio y medidor `dBFS` en Ajustes.
- **Paso 4 — Práctica activa y Progreso:** aplicar «Aero Limpio» en `interprete_screen`, `partitura_widget` y `guia_instrumento_widget`, amortiguar `MedidorCents`, añadir pulso acústico en *Pausar* y animar barras/anillo en `progreso_screen`.
- **Paso 5 — Adaptación móvil y verificación:** activar barra inferior móvil para `< 600 dp` y validar las 6 pantallas en `1040×720` y `412×915` con `WYNIK_DATOS` temporal.
