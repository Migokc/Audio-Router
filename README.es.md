![Nexalis](docs/assets/nexalis.png)

[English](README.md) · Español · [Descargar para Windows](https://github.com/Migokc/Audio-Router/releases/latest)

**Nexalis convierte tu música en colores y vibración sincronizados.** Reproduce
un archivo o captura el audio de un altavoz en tu PC con Windows. Abre la sala
en tu teléfono por Wi-Fi y elige qué pistas controlan cada pantalla, mando o tira LED.

![Nexalis reproduce dos pistas mientras cambia el volumen general. La sala muestra el color y los medidores Volume, Bass y Beat.](docs/assets/live-room.gif)

En esta grabación, el color sigue la percusión con **Beat**. La demostración
usa dos archivos WAV generados en modo de análisis y un navegador conectado al
servidor en la misma PC.

## Instalación en Windows

Descarga el EXE para Windows 10/11 x64 desde
[Releases](https://github.com/Migokc/Audio-Router/releases/latest).
La versión 0.4.0 todavía se llama **Audio Router**. Para probar la nueva
interfaz de Nexalis antes de su primer lanzamiento, usa el código fuente.

El EXE incluye todo lo necesario. La primera apertura puede tardar más
mientras se prepara la caché de Node.js. Las instalaciones nuevas guardan
los ajustes, identidades y registros en `%APPDATA%\Nexalis` y la caché
en `%LOCALAPPDATA%\Nexalis`. Si ya tienes una sala en `AudioRouter`,
Nexalis conserva sus carpetas salvo que exista una configuración propia de
Nexalis. La carpeta `licenses` incluye los avisos de terceros.

### Ejecutar desde el código fuente

En GitHub elige **Code → Download ZIP**. Instala Python 3.12 de 64 bits con pip,
venv y Tkinter, además de Node.js 20 o superior (24 recomendado). Extrae el ZIP
y abre PowerShell en su carpeta:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
```

El script comprueba requisitos, crea `.venv`, instala dependencias y abre el
administrador. No instala Python ni Node.js. Añade `-NoLaunch` para preparar sin
abrir. Después puedes usar `Open Editor.cmd`. MP3 usa SoundFile sin FFmpeg.
Los ajustes de esta modalidad se quedan en la carpeta del proyecto.

Si falta `.venv\Scripts\pythonw.exe`, ejecuta Setup y corrige el primer error.
Python 3.13/3.14 no sustituye la versión 3.12 requerida. No copies una `.venv`
desde otro equipo.

## Red local y uso

El administrador detecta IP privada y subred. Abre la dirección que muestra en
dispositivos de esa red; no necesitas editar direcciones en el código. Si el
firewall bloquea el acceso, ejecuta `enable-lan.ps1` como administrador. Usa
`-Port 8001` si corresponde. Reinicia la app si cambias de red.

- Arrastra un archivo a una tarjeta o pulsa su nombre para elegirlo. **Spk**
  selecciona salida; **Realtime** analiza el sonido de esa salida. **Volume**
  ajusta el volumen por pista. En modo Realtime solo afecta al análisis de la
  señal capturada. Play/Pause/Stop controlan la reproducción.
- **Master volume** ajusta todas las pistas. El control de la ventana principal
  y el de **Settings** comparten el mismo valor.
- El engranaje abre una ventana independiente con Source, Signals, Routing y
  Colors. Cerrarla conserva la pista. Solo la **X** roja elimina la pista.
  Las tarjetas y opciones tienen desplazamiento para pantallas pequeñas.
- **For:** elige color, vibración del teléfono y rumble; **At:** elige destinos.
  Cada efecto permite **Volume**, **Bass** o **Beat**, con ajustes por pista.
  Estos ajustes funcionan también sin activar **Custom colors**.
- Beat detecta ataques de percusión, no separa instrumentos; una pista de batería
  aislada mejora el resultado. Usa una adaptación causal de SuperFlux para
  reducir disparos por cambios de tono sostenidos, con umbrales por bandas.
  Consulta [el método y sus límites](docs/beat-detection.md). El sitio muestra
  barras Volume, Bass y Beat.
- Elige colores de 0% y 100% generales o propios de cada pista. Los selectores
  incluyen rueda de tono/saturación y brillo vertical a su derecha, además de
  RGB y HEX. Apply guarda y Cancel conserva el color anterior. En Settings,
  ajusta suavizado de color/vibración y activa **Gain stabilizer** si los efectos
  se saturan. No cambia el volumen del altavoz.
- **Play All** y la barra temporal siguen la pista más larga. Signal offset
  negativo anticipa efectos de archivos; positivo los retrasa. La captura en
  tiempo real no puede anticipar muestras que todavía no recibió.
- Los navegadores pueden editar su etiqueta y conservan su identidad al volver.
  Se pueden reutilizar números de dispositivos desconectados. Los mandos usan
  **C1**, **C2**, etc.; Controller options permite ajustes compartidos o hasta
  cuatro grupos con rumble y rango de respuesta de color independientes.

Rumble usa XInput en Windows. Los LEDs compatibles son Machenike G5 Pro por USB
en modo PC (`2345:E00B`) y dongle de 2.4 GHz (`2345:E02F`). No implica soporte
RGB universal. La vibración de teléfonos depende del navegador y de activarla
en cada dispositivo; mantén la página visible.

## Tiras LED mediante teléfono

Para BJ_LED_M, usa Chrome en Android con Bluetooth encendido, teléfono y PC en
la misma Wi-Fi y MohuanLED desconectado. Desde la sala local pulsa **Connect LED
strip**, luego **Connect to PC** en la interfaz HTTPS y permite acceso a la red
local. Pulsa **Connect LED strip** otra vez y elige BJ_LED_M.

No hay que instalar certificados ni conectar USB. La tira aparece como un
dispositivo propio **L1**, **L2**, etc.; el teléfono conserva su imagen y vibración.
La pestaña **LED stips** ajusta el rango de respuesta de las tiras. Los colores,
rutas y offsets siguen aplicándose.

Solo la interfaz está alojada públicamente y necesita internet para cargar.
Los efectos y datos de la sala viajan por la LAN al PC. La sala HTTP normal
funciona sin internet. El servidor restringe la subred; no expongas su puerto
a internet. Consulta los detalles y limitaciones en la
[guía de tiras LED](README.md#phone-relayed-led-strips).

## Arquitectura

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-es-dark.svg">
  <img src="docs/assets/architecture-es.svg" alt="El administrador Qt analiza audio y envía efectos a navegadores por Node y a mandos mediante procesos separados." width="560">
</picture>

Diagrama adaptado de la [contribución de G10hdz](https://github.com/Migokc/Audio-Router/pull/1), creado con [legibify](https://github.com/G10hdz/legibify).

La ruta adicional de tiras es Node → navegador del teléfono → Bluetooth. Cada
tira mantiene su propia identidad y ruta, independiente del teléfono.

Consulta la [guía de pruebas](docs/setup-and-testing.md),
[Contributing](CONTRIBUTING.md), las [notas de mantenimiento](docs/maintainer-notes.md)
y el [plan de plataformas](docs/multiplatform-roadmap.md) (en inglés).
La [guía inglesa](README.md#build-the-portable-release) contiene los comandos de
compilación y comprobaciones del EXE.
