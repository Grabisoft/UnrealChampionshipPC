# Unreal Championship for PC

The original Xbox **Unreal Championship** (Epic Games / Digital Extremes, 2002) running natively on Windows.
Not an emulator: the console's machine code is translated to C and compiled into a normal 64-bit Windows
program, with a Direct3D 11 renderer, PC controls and a settings launcher around it.

> **No game content is included, here or in the releases.** You need your own copy of the game. The setup
> reads your disc image, and everything that comes from the game is created on your PC and stays there.

## Quick start

1. Download **[UnrealChampionshipPC-1.0.5.zip](https://github.com/Grabisoft/UnrealChampionshipPC/releases/latest)** and extract it.
2. Run **Setup.exe** and choose your Unreal Championship disc image (`.iso`).
3. When it finishes, play with **Unreal Championship.exe**.

[En español](#en-español)

## Features

- **Picture:** window or borderless fullscreen, supersampling from 1x to 6x, 16x anisotropic filtering,
  VSync, frame rate cap, 4:3 or 16:9 with a wider view and the HUD in its original proportions.
- **Retro filters:** scanlines, or a full CRT look (curved tube, phosphor mask, vignette).
- **Mouse and keyboard:** direct mouse aim like a PC shooter (no stick emulation; slower when zoomed in),
  with sensitivity and inverted Y; double-tap W A S D to dodge; weapons on the number keys and
  the wheel, and every action on the key you choose.
- **Controllers:** Xbox and PlayStation 4/5, by USB or Bluetooth, detected on their own; every player's buttons can
  be changed in the launcher (*Pads* tab), with inverted look, swapped sticks and vibration on or off.
- **Split screen for up to 4 players** on one PC at 60 fps, each view at the full picture quality you choose.
- **Ragdoll bodies** with Karma physics, as on the Xbox.
- **Skip the intro videos** and go straight to the title screen.
- **Single player and bots** on all 29 maps of the disc.
- **LAN play (System Link)** *(experimental)*: matches between PCs of the same network.
- **Settings in game** with **F1**.
- **Manual viewer** in the launcher: give it your copy's manual as a PDF, or a folder with its pages as images
  (`p01.jpg`, `p02.jpg` ...), and read it page by page, sharp, with zoom (arrow keys turn the pages). The manual is not included.

## What you need

- Windows 10 or 11, 64-bit, and a graphics card with Direct3D 11.
- About 3 GB of free disk space. 8 GB of memory or more is recommended.
- **Your own disc image of the original Xbox game**, `.iso` or `.xiso`:

| | |
|---|---|
| Game | **Unreal Championship** (Xbox, 2002), title ID `49470024` |
| Release | **USA, Europe** (En, Fr, De, Es, It) |
| Image | A full disc dump (about 7 GB), or a smaller `.xiso` with only the game's files |
| Does **not** work | *Unreal Championship 2: The Liandri Conflict*, other regional versions with a different program, zipped images |

The file name and folder do not matter: you pick the file yourself. The setup checks what is inside the image
before it starts, and tells you if it is not the right one.
Please do not ask for disc images here.

## Install

1. Download `UnrealChampionshipPC-1.0.5.zip` from [Releases](../../releases).
2. Extract the **whole** zip to a folder of its own (not `Program Files`).
3. Run **`Setup.exe`** and choose your disc image.
4. Wait: it copies the game's files, translates the game and compiles it on your PC. This takes from 10 to
   40 minutes, depending on the processor, and is done once. If you close it, it goes on where it stopped.
5. Done. From then on play with **`Unreal Championship.exe`**, which the setup creates next to `Setup.exe`:
   choose your settings and press **PLAY**.

There is nothing else to install: the compiler and the Python it uses come in the zip, inside `files`, and
are not added to Windows. Your disc image is only read; afterwards the game does not need it.

**"Windows protected your PC"** can show up because the program is not signed. Choose *More info* → *Run
anyway* if you downloaded it from this page; each release lists the zip's SHA-256 so you can check it.

To uninstall, delete the folder. Saves and settings are in `%LOCALAPPDATA%\xboxrecomp`.

## Controls

| Action | Mouse and keyboard |
|---|---|
| Move / dodge | W A S D / double tap |
| Aim | Mouse |
| Fire / alternate fire | Left / right click |
| Jump | Space |
| Weapon 1 to 10 | 1 2 3 4 5 6 7 8 9 0 |
| Next / previous weapon | Mouse wheel down / up |
| Use, activate switches | E |
| Throw weapon | G |
| Scoreboard | Tab |
| Stats | Q |
| Taunts / orders (orders in team games) | T |
| Start / menu | Enter or Esc |
| Menu buttons A / B / X / Y | Z / X / C / V (or Enter for A) |
| Free the mouse | F9 |
| Settings | F1 |
| Fullscreen | F11 or Alt+Enter |

Controllers use the buttons of the Xbox original.

The launcher works with a controller too: **LB / RB** change tab, the **D-pad** or left stick moves through the
options and changes them, **A** selects, **X** saves, **Y** resets, **START** plays. In the **MANUAL** tab the D-pad
turns the pages, the triggers or right stick zoom, the left stick moves the page, **X** changes the manual and **B** goes back. The keys of the actions can be changed in the
launcher's **Keys** tab (click an action, press its key), and the mouse sensitivity in **Controls**.
Unreal Championship has no crouch: its characters cannot crouch on the Xbox either.

## Split screen (2 to 4 players)

Start a match from **Instant Action**. Any other player presses **START** on their own controller, picks a
profile with **A** and presses fire to join: the screen splits in two, three or four. Each map allows its own
number of players, as on the Xbox. Every view is drawn at the resolution and filters set in the launcher.

To play with **mouse and keyboard as player 1** and friends on controllers, set *Controls → Split screen players*
to *Mouse + keyboard is player 1*: the controllers become players 2, 3 and 4.

Each player's controller can be set up in the launcher's **Pads** tab: pick the player, then click an action and
press the button you want for it on the controller (or press A on it). Invert look, swap sticks (left-handed) and
vibration are there too.

## LAN play

Turn on *Game → LAN play* in the launcher on each PC, allow the game in the Windows firewall (UDP 30740),
then use *System Link* in the game: one PC hosts and the others join. It also detects Tailscale, for networks
over the internet. It has been tested with two copies of the game on one PC; reports from real networks are welcome.

## Known issues

- Xbox Live is gone, so its menus do nothing.
- `DM-SG1` to `DM-SG3` are unfinished leftovers on the disc and do not load.
- The still picture behind *Press START* is how the original looks.

When you report a problem, say what you were doing and attach `files\play_log.txt` (or `files\build\setup_log.txt`
if the setup failed). Never attach files of the game.

## How it works

1. `tools/xiso.py` reads the disc image and copies its files.
2. [xboxrecomp](https://github.com/sp00nznet/xboxrecomp) finds the functions in `default.xbe` and translates each
   one to C (`scripts/prepare.py`).
3. Clang ([llvm-mingw](https://github.com/mstorsjo/llvm-mingw)) compiles that C together with a runtime that plays the
   part of the Xbox: kernel, graphics, sound, controllers and network (`scripts/build_clang.py`).
4. Setup, the launcher and the game use the project's logo (`tools/launcher/logo.ico`, GrabiSoft's own drawing).

### Building from source

```
git clone --recurse-submodules https://github.com/Grabisoft/UnrealChampionshipPC
cd UnrealChampionshipPC
Launcher.cmd
```

This way needs Git, Python 3.12 and Visual Studio 2022 with the C++ workload. `tools/release/make_release.py` puts
the release zip together. [STATUS.md](STATUS.md) is the engineering log: hooks, runtime patches and test tools.

## En español

**Unreal Championship** de la primera Xbox, funcionando como un programa nativo de Windows. No es un emulador y
**no incluye nada del juego**: hace falta tu propia imagen del disco, *Unreal Championship (USA, Europe)
(En,Fr,De,Es,It)*, en `.iso` o `.xiso`. El nombre del archivo y la carpeta no importan: el instalador revisa lo
que tiene adentro.

Pantalla dividida de 2 a 4 jugadores: en una partida de *Instant Action*, otro jugador aprieta **START** en su
control. Para jugar con mouse y teclado y que tus amigos usen los controles: *Controls → Split screen players*.
Los botones de cada jugador se configuran en la pestaña *Pads* del launcher.

1. Bajá el zip de [Releases](../../releases) y extraelo entero en una carpeta.
2. Ejecutá **`Setup.exe`** y elegí tu ISO.
3. Esperá entre 10 y 40 minutos: copia los archivos, traduce el juego y lo compila en tu PC. Es una sola vez.
4. Jugá con **`Unreal Championship.exe`**, que aparece al lado de `Setup.exe`.

No hay que instalar nada más. Si Windows avisa que protegió tu PC es porque el programa no está firmado: *Más
información* → *Ejecutar de todas formas*.

## Credits

Recomp by **GrabiSoft** · 2026 · [grabisoftnet.com](https://grabisoftnet.com)

- [xboxrecomp](https://github.com/sp00nznet/xboxrecomp) by sp00nznet: the recompiler and the runtime.
- [uc2-recomp](https://github.com/ClydeyEXE/uc2-recomp) by ClydeyEXE: the project skeleton and renderer this one started from.
- [CounterStrikeXB](https://github.com/dalves408/CounterStrikeXB) by dalves408: the System Link patches for the toolkit.
- [xemu](https://github.com/xemu-project/xemu): parts of the sound and graphics hardware emulation, and the reference to compare with.
- [llvm-mingw](https://github.com/mstorsjo/llvm-mingw), [Python](https://www.python.org) and [Capstone](https://www.capstone-engine.org).

Licenses in [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md).

Unreal Championship is © Epic Games, Digital Extremes and Infogrames/Atari. This is an unofficial, non-commercial fan
project, not affiliated with or endorsed by them or by Microsoft.
