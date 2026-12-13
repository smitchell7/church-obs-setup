# OBS Configuration

This folder holds every OBS scene collection, one folder each, and the OBS window layout (`obs-layout.ini`). The setup scripts and the collections update install all of them, then ask which collection OBS opens on:

| # | Folder | Name in OBS | For |
|---|---|---|----|
| 1 | `sacrament-alkire-and-quail` | Sacrament - Alkire and Quail Building | Weekly sacrament meetings |
| 2 | `sacrament-independence` | Sacrament - Independence Building | Weekly sacrament meetings |
| 3 | `stake-meeting-alkire-and-quail-single-camera` | Stake Meeting - Alkire and Quail Building - Single Camera | Stake broadcasts, run on its own |
| 4 | `stake-meeting-alkire-and-quail-two-cameras` | Stake Meeting - Alkire and Quail Building - Two Cameras | Stake broadcasts with a second, movable camera |
| 5 | `stake-meeting-independence` | Stake Meeting - Independence Building | Stake broadcasts |

Any of them can be opened later from OBS's **Scene Collection** menu. All of them open on Full Room Prelude - P3 (Left Full Room Prelude - P3 in the Independence collections), so the prelude music plays from the start.

The control laptop's collection (**Stake Meeting - Independence Building - Control**) is no longer installed. It is kept, with its `monitor.html`, on the [`scene-collection-archive` branch](https://github.com/harmanmj/church-obs-setup/tree/scene-collection-archive/stake-meeting-independence-control) of harmanmj/church-obs-setup. Computers set up before then still list it in OBS; it is safe to remove it (**Scene Collection** menu, open it, then **Remove**).

## What every collection has

- **Preset scenes** are named with the camera preset they recall: Pulpit - P0, Chorister - P1, Rostrum - P2, Full Room - P3, Piano - P4, Speaker Close-up - P5, Piano and Pulpit - P6, Organ - P7, Choir - P8. Picking one moves the camera to that preset. The positions themselves are saved in the camera, not in these files. The Two Cameras and Independence stake collections have scenes only for P0 to P3; other positions are set as needed with the PTZ Controls dock, where all nine presets are still listed as a starting point.
- **Camera** scenes (Stake Meeting only) show the camera without recalling a preset, so it stays where it is and you steer it with the PTZ Controls dock.
- **Sacrament** plays the sacrament graphic and music, with no microphone. Changing to it switches the Zoom audio from the microphone to the music, and changing back switches it again.
- **Prelude** scenes show a photo of the building and play the prelude music, with no microphone, like Sacrament, with a welcome ("Welcome to Sacrament Meeting" in the Sacrament collections, "Welcome" in the Stake Meeting ones) and "The Broadcast will begin shortly" (Prelude Title and Prelude Subtitle, styled like the Sacrament text). The Alkire and Quail collections have one for each building (Prelude - Alkire, Prelude - Quail): pick the one for the building you are in. The photos are in `images/` in this repo, and the music is the prelude playlist, built from `audio/prelude-playlist.txt` like the sacrament playlist. The setup script and the OBS Configuration Reset button put both in `~/Documents/sacrament/`. Until hymns are listed in `audio/prelude-playlist.txt`, the prelude scenes are silent.
- **Full Room Prelude - P3 and Full Room Meeting - P3** both recall the Full Room preset. Full Room Prelude plays the prelude music instead of the microphone, so the music can keep playing over the room camera. Full Room Meeting has the microphone, like the other camera scenes. Change to it (or any other camera scene) when the meeting starts.
- **Sound** comes from the "USB Audio" source (the Sound Blaster where there is one) in every scene except Sacrament, the Prelude scenes and Full Room Prelude. It starts at -8 dB with four notch filters (hum, squeal and two tones). The cameras' own audio isn't used.

## Alkire and Quail Building

One camera, at 192.168.111.245. Its video comes into OBS over NDI. Audio Comes in VIA USB Audio Card. In the Sacrament and Single Camera collections the camera's NDI source (PTZ Camera - NDI) has **Timeout: Clear/reset the last received content (3sec)**, so when the camera goes into standby the scenes go black instead of holding its last picture.

**Sacrament - Alkire and Quail Building**
- Scenes: Prelude - Alkire, Prelude - Quail, Pulpit - P0, Chorister - P1, Rostrum - P2, Full Room Meeting - P3, Full Room Prelude - P3, P4 to P8, Sacrament.
- Multiview: Prelude - Alkire, Prelude - Quail, Pulpit - P0 and Sacrament.

**Stake Meeting - Alkire and Quail Building - Single Camera**
- Scenes: Prelude - Alkire, Prelude - Quail, Camera, Pulpit - P0, Chorister - P1, Rostrum - P2, Full Room Meeting - P3, Full Room Prelude - P3, P4 to P8, Sacrament, Lower Thirds - Lyrics, Lower Thirds - Speakers. No Lower Thirds - Camera (or Video Overlay keyer): with one camera there is nothing to put in the corner.
- Multiview: Prelude - Alkire, Prelude - Quail, Camera, Sacrament and the two Lower Thirds.
- This collection used to be called **Stake Meeting - Alkire and Quail Building** (folder `stake-meeting-alkire-and-quail`). Computers set up before the rename still list the old one in OBS as well; it is safe to remove it (**Scene Collection** menu, open the old one, then **Remove**).

**Stake Meeting - Alkire and Quail Building - Two Cameras**
For a stake meeting with a second, **movable** PTZ camera on a stand, placed wherever the meeting needs it, as well as the mounted camera.
- Scenes: Prelude - Alkire, Prelude - Quail, Mounted Camera, Movable Camera, Pulpit - P0, Chorister - P1, Rostrum - P2, Full Room Meeting - P3, Full Room Prelude - P3, Sacrament, Lower Thirds - Lyrics, Lower Thirds - Speakers, Lower Thirds - Camera. Mounted Camera is the Single Camera collection's Camera scene; the P0 to P3 presets and Lower Thirds - Camera use the mounted camera.
- **Movable Camera** shows the movable camera, steered with the PTZ Controls dock. It has no preset scenes, because the camera points somewhere different each time it's moved.
- Multiview: Prelude - Alkire, Prelude - Quail, Mounted Camera, Movable Camera, Sacrament and the three Lower Thirds.
- Both cameras' NDI sources have **Timeout: Clear/reset the last received content (3sec)**, so a camera in standby shows black instead of its last picture.

**Setting up the movable camera** (once per computer; a collections update keeps both choices):
1. Double-click **Movable Camera - NDI** (in the Movable Camera scene) and pick the camera under **Source name**.
2. In the PTZ Controls dock, select **Movable PTZ Camera**, open its settings (the gear) and type the camera's IP address. Give the camera a fixed address (or a DHCP reservation) if you can; if its address changes, type the new one here.

## Independence Building (Stake Center)

Two cameras, House Left and House Right. Their video comes into the OBS computer through USB video capture devices, not NDI:

| Source | Device | Camera's PTZ address |
|---|---|---|
| **House Left - USB3.0 Video** | USB HDMI capture device (shows as "USB3.0 Video") | 192.168.111.246 |
| **House Right - ATEM Mini** | Blackmagic ATEM Mini (shows as "Blackmagic Design") | 192.168.111.245 |

The preset scenes come as a Left and a Right version ("Left Pulpit - P0", "Right Pulpit - P0", ...). PTZ presets still move the cameras over the network, so the cameras must stay on the network as well as being plugged into the capture devices.

**After setup, pick the capture devices.** The setup scripts can't choose them. On each computer, plug in both devices, open OBS, double-click each source above and pick its **Device**. Do it in each Independence collection. A collections update keeps the devices you picked.

**Sacrament - Independence Building**
- Scenes: Prelude, Left and Right P0 to P8 (with Full Room Meeting - P3 and Full Room Prelude - P3 for each side in place of Full Room - P3), Sacrament.
- **Prelude** shows the Independence photo (`Prelude - Independence.jpg`) and plays the prelude music.
- Multiview: Prelude, Left Pulpit - P0, Right Pulpit - P0 and Sacrament.

**Stake Meeting - Independence Building**
- Scenes: Prelude, Left Camera, Right Camera, Left and Right Pulpit - P0, Chorister - P1, Rostrum - P2, Full Room Meeting - P3 and Full Room Prelude - P3, Sacrament, Blackmagic, Lower Thirds - Lyrics, Lower Thirds - Speakers, Lower Thirds - Camera.
- **Blackmagic** shows the House Right - ATEM Mini source full screen with sound from "USB Audio". Use it for whatever the ATEM Mini is switched to, such as the Rostrum HDMI or video from the work room.
- **Prelude** shows the Independence photo with "Welcome" (Prelude Title; the rest of the wording is still to be decided, and goes in this collection file so a collections update keeps it) and plays the prelude music.
- Multiview: Prelude, Left Camera, Right Camera, Sacrament, Blackmagic and the three Lower Thirds.
- This is the "main OBS" that the control laptop watches.

## Lower thirds (Stake Meeting collections)

- **Lower Thirds - Lyrics** and **Lower Thirds - Speakers** each hold a full-screen browser source, **Lower Thirds - Lyrics (Browser)** and **Lower Thirds - Speakers (Browser)**, showing the lyrics and speaker pages of obs-station-control on the same computer (`http://127.0.0.1:8080/static/lyrics.html` and `.../speaker.html`). obs-station-control isn't currently installed by the Ubutnu setup script and will need installed manually; until it is installed and running on port 8080 these scenes are blank.
- The **Lyrics** and **Speakers** downstream keyers show them over the program. Speakers hides itself after 20 seconds.
- **Lower Thirds - Camera** (Two Cameras and Independence) puts the camera (Mounted Camera; Left Camera in Independence) at 25% in the bottom-right corner, shown by the **Video Overlay** keyer.
- The Lower thirds scenes aren't meant for weekly use, but they're ready in the stake meeting collectighly 10 Mbit/s), and about 13 ms of OBS time. Lower `FPS` to 5 if the main OBS drops frames.

## Window layout (`obs-layout.ini`)

The OBS window layout that setup and the collections update install, captured from the Ubuntu test VM: Scenes, Sources, Audio Mixer, PTZ Controls, Controls and Transitions docked, side docks and the vertical mixer. Downstream Keyer and Stats are closed; open Downstream Keyer from the **Docks** menu to use the lower thirds.

It sets the docks, not the window's position or size, so OBS stays on whichever screen it was on, at the size it was, on each computer (some have more than one screen). Every setup and update puts the layout back, so docks closed or moved by accident are fixed. Both also turn Studio Mode off every time. To change the layout: arrange OBS, close it, and copy the same lines from `[BasicWindow]` in OBS's `user.ini` into this file.
