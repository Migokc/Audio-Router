# Audio Router

[English](README.md) · Español

Audio Router convierte música en colores y efectos hápticos opcionales en dispositivos de una red local. Usa el editor en Windows para reproducir archivos o analizar la salida de un altavoz en vivo. Abre la sala en el navegador para ver los efectos mientras el audio suena en los altavoces del equipo anfitrión.

## Qué puedes hacer

- Coloca una pantalla junto a los altavoces y haz que el color siga el volumen o los graves.
- Envía una pista a una pantalla y otra a la vibración de un teléfono. Usa etiquetas para distinguirlos.
- Ensaya una entrada con **Play All** y ajusta el momento de los efectos con **Signal offset**.
- Prueba la vibración de un control XInput en Windows o los LEDs de un Machenike G5 Pro compatible.

## Demo del navegador

![Grabación de la sala conectada que cambia de color y muestra niveles de volumen y graves mientras corre una pista.](docs/assets/live-room.gif)

Captura con Playwright en loopback. El editor analizó un WAV generado en modo **(analysis only)** y envió los efectos al navegador en vivo.

## Inicio rápido en Windows

Necesitas Python 3.12 de 64 bits con Tkinter, Node.js 24 y una red IPv4 local de confianza. Pon FFmpeg en el PATH si quieres reproducir archivos MP3. El servidor usa módulos incluidos con Node y no requiere instalar paquetes npm.

```powershell
git clone https://github.com/Migokc/Audio-Router.git
cd Audio-Router
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
if (-not (Test-Path website-state.json)) { Copy-Item website-state.example.json website-state.json }
```

1. [Configura el servidor, el editor y el firewall para tu dirección IPv4](docs/setup-and-testing.md#configure-the-local-network). Los valores iniciales corresponden a la red original.
2. Ejecuta `.\'Open Editor.cmd'` en PowerShell. El editor levanta el servidor cuando hace falta.
3. En un dispositivo conectado a la misma red abre `http://<host-ip>:8000/`. Guarda una etiqueta en **Device tag** si quieres seleccionar ese navegador por separado.
4. Presiona **Test pulse** en el editor para ver una prueba de tres segundos sin sonido. Luego carga un WAV, selecciona **Spk 1** para escuchar, elige efectos en **For:** y destinos en **At:** y presiona **Play All**. En un teléfono compatible, toca **Enable vibration** y mantén la página visible.

Usa **Realtime** para analizar la salida WASAPI seleccionada en Windows. Para que una pista de archivo genere efectos sin reproducir una copia audible, elige **(analysis only)**. Puedes usar paletas por pista. Si varias pistas van a la misma pantalla, el color se mezcla según la intensidad de cada señal.

## Cómo funciona

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-es-dark.svg">
  <img src="docs/assets/architecture-es.svg" width="560" alt="El editor envía niveles a Node mediante un archivo JSON local y a un proceso aparte para los controles. Node transmite cambios a los navegadores mediante SSE.">
</picture>

1. [`audio_player.py`](audio_player.py) carga archivos o captura la salida del altavoz. [`audio_engine.py`](audio_engine.py) mezcla las pistas de archivo por salida y [`audio_features.py`](audio_features.py) mide la señal.
2. `AudioRoom.tick_audio` en [`editor.py`](editor.py) calcula los efectos por destino y actualiza `.audio-state.json` de forma atómica. También envía actualizaciones al proceso de controles si está habilitado.
3. [`server.mjs`](server.mjs) valida el estado local y transmite niveles, colores y ajustes mediante Server-Sent Events. [`app.js`](app.js) muestra la sala y solicita vibración en dispositivos compatibles. El sonido se reproduce en el anfitrión.

## Compatibilidad en esta rama

| Plataforma o dispositivo | Qué permite el código |
| --- | --- |
| Anfitrión Windows x64 | Plataforma de instalación para el servidor Node, el editor Tkinter, la reproducción de archivos y la captura WASAPI. |
| Anfitrión Linux o macOS | El servidor Node y la reproducción de archivos son candidatos a validación. La instalación completa del editor, la captura en vivo y los efectos de hardware aún no son objetivos compatibles de esta rama. |
| Navegadores en Windows, Linux y macOS | Los visuales usan HTML, CSS y SSE. Esta revisión probó Chromium en macOS con loopback. |
| Navegador en Android | Visuales en un navegador moderno con SSE. La vibración depende del navegador, del equipo y de que se active manualmente. Falta probar en un dispositivo físico. |
| Navegadores en iPhone y iPad | Los visuales son el objetivo. Safari en iOS no expone la API de vibración que usa el proyecto. Falta probar en un dispositivo físico. |
| Control XInput en Windows | Vibración mediante XInput. Los LEDs se limitan a interfaces USB compatibles de Machenike G5 Pro en modo PC (`2345:E00B`). |

Consulta la [configuración, pruebas y solución de problemas](docs/setup-and-testing.md) y la [guía para contribuir](CONTRIBUTING.md).

## Créditos

Proyecto creado y mantenido por [Migokc](https://github.com/Migokc). Diagrama de arquitectura preparado con [legibify](https://github.com/G10hdz/legibify).

El repositorio aún no tiene un archivo de licencia.
