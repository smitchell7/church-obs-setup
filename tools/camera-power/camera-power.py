#!/usr/bin/env python3
"""Camera Power: turn the PTZ cameras on or put them in standby, from an icon in the GNOME dock (Ubuntu).

The dock icon shows each camera's power at a glance, and is kept up to date while the app runs in the
background (it starts at login). Clicking the icon opens a small window with the controls.

  camera-power.py                 open the window (starting the app if it is not running)
  camera-power.py --background    start without a window, only keeping the dock icon up to date (login)
  camera-power.py --install       write the dock entry and the login entry for this user (no window, no sudo)

It finds out how many cameras there are by itself: two when the camera only two-camera buildings have (House
Left, 192.168.111.246) answers, otherwise one. Once two have been seen it keeps showing two, with House Left
as not answering, until House Left has been silent for 2 minutes and no camera is turning on or off; so a
camera that stops answering for a moment (while it starts up, say) doesn't change the layout.

The icon has one square per camera; with two cameras the left square is House Left and the right one House
Right, as seen from the pews looking at the pulpit:
  green with a power symbol      on
  red with a power symbol        standby (off)
  amber with a wheel             turning on or going into standby
  purple with a !                it didn't turn on (or go into standby) within 120 seconds of being asked, or
                                 the camera reported a power error
  white with a ?                 no answer from the camera (unplugged, off at the wall, or not on the network)
  grey with a ?                  looking for the cameras (one grey square until every address has been checked
                                 once, so the icon never shows one camera where there are two)

The cameras are asked over the network with VISCA (power inquiry 81 09 04 00 FF, on 81 01 04 00 02 FF, standby
81 01 04 00 03 FF) on TCP port 5678. Their addresses are in cameras.json, next to this file. OBS does not
need to be open.

GNOME's dock shows the icon named by the app's entry in ~/.local/share/applications, so a change of state is
shown by pointing that entry at another picture. The dock picks it up about 5 seconds later. A dock icon is a
still picture, so the wheel does not turn there; it does in the window.
"""

import hashlib
import json
import math
import os
import pathlib
import re
import socket
import sys
import threading
import time

APP_ID = "church.obs.CameraPower"
APP_NAME = "Camera Power"
HERE = pathlib.Path(__file__).resolve().parent
CAMERAS_FILE = HERE / "cameras.json"
HOME = pathlib.Path.home()
CONFIG = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
DATA = pathlib.Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
ICON_DIR = DATA / "church-camera-power" / "icons"
DESKTOP = DATA / "applications" / (APP_ID + ".desktop")
AUTOSTART = CONFIG / "autostart" / (APP_ID + ".desktop")

DEFAULT_PORT = 5678
TIMEOUT = 2.0  # seconds to wait for a camera's answer
POLL = 5  # seconds between checks
POLL_CHANGING = 2  # seconds between checks while a camera is turning on or off
CHANGE_LIMIT = 120  # seconds a camera may take to turn on or off before it counts as not having done it
DROP_AFTER = 120  # seconds House Left must be silent before the app goes back to showing one camera

POWER_INQ = bytes.fromhex("81090400ff")
ON, STANDBY = 0x02, 0x03
POWER_SET = {
    "on": bytes.fromhex("8101040002ff"),
    "standby": bytes.fromhex("8101040003ff"),
}
CODES = {ON: "on", STANDBY: "standby"}

# What each state looks like, in the icon and the window.
STATES = {
    "on": ("On", "#1f9d55"),
    "standby": ("Standby (off)", "#c0392b"),
    "starting": ("Turning on…", "#c98a00"),
    "stopping": ("Going into standby…", "#c98a00"),
    "noanswer": ("No answer", "#ffffff"),
    "error": ("Power error", "#8e44ad"),
    "unknown": ("Checking…", "#4a5260"),
    "failed": (
        "Didn't change",
        "#8e44ad",
    ),  # not on (or not in standby) 120 seconds after the command
}


# ---------------------------------------------------------------- cameras (VISCA over TCP)


def load_cameras():
    """{1: [camera, ...], 2: [camera, ...]}; each camera a dict with name, label, host and port"""
    with open(CAMERAS_FILE, encoding="utf-8-sig") as f:
        data = json.load(f)
    out = {}
    for count, key in ((1, "one camera"), (2, "two cameras")):
        out[count] = [
            dict(
                name=c.get("name", c["host"]),
                label=c.get("label", ""),
                host=c["host"],
                port=int(c.get("port", DEFAULT_PORT)),
            )
            for c in data[key]
        ]
    return out


class ViscaError(Exception):
    """The camera answered, but with a VISCA error (y0 6z ee FF)"""


def packets(sock, errors=False):
    """The camera's replies, one VISCA packet (ending in FF) at a time; an error reply raises ViscaError,
    or is passed on when errors is True"""
    buf = b""
    while True:
        while b"\xff" not in buf:
            chunk = sock.recv(64)
            if not chunk:
                raise ConnectionError("the camera closed the connection")
            buf += chunk
        end = buf.index(b"\xff") + 1
        packet, buf = buf[:end], buf[end:]
        if (
            len(packet) >= 3 and packet[1] & 0xF0 == 0x60 and not errors
        ):  # y0 6z ee FF: an error
            raise ViscaError("the camera answered with VISCA error " + packet.hex(" "))
        yield packet


def ask_power(cam):
    """ "on", "standby" or "error" (the camera's answer to the power inquiry); OSError if it doesn't answer,
    ViscaError if it answers with an error other than "command not executable"."""
    with socket.create_connection((cam["host"], cam["port"]), timeout=TIMEOUT) as sock:
        sock.settimeout(TIMEOUT)
        sock.sendall(POWER_INQ)
        for packet in packets(sock, errors=True):
            if (
                len(packet) == 4 and packet[1] == 0x50
            ):  # y0 50 0p FF: the inquiry's answer
                return CODES.get(packet[2], "error")
            if len(packet) >= 3 and packet[1] & 0xF0 == 0x60:  # y0 6z ee FF: an error
                if packet[2] == 0x41:
                    # "Command not executable": the Quail camera (and likely others) answers the power
                    # inquiry with this, never with "standby", the whole time it is in standby (tested
                    # 2026-12-06). It is there and answering, so it is in standby.
                    return "standby"
                raise ViscaError(
                    "the camera answered with VISCA error " + packet.hex(" ")
                )


def obs_running():
    """True when OBS is open on this computer (the Flatpak's process is called obs too)"""
    for proc in pathlib.Path("/proc").iterdir():
        if proc.name.isdigit():
            try:
                if (proc / "comm").read_text().strip() == "obs":
                    return True
            except OSError:
                pass
    return False


def set_power(cam, target):
    """Send the camera the command to turn on or go into standby; True once it has taken the command.
    OSError if it can't be reached, ViscaError if it refuses the command."""
    with socket.create_connection((cam["host"], cam["port"]), timeout=TIMEOUT) as sock:
        sock.settimeout(TIMEOUT)
        sock.sendall(POWER_SET[target])
        try:
            for packet in packets(sock, errors=True):
                if len(packet) == 3 and packet[1] & 0xF0 in (
                    0x40,
                    0x50,
                ):  # taken (4z) or done (5z)
                    return True
                if (
                    len(packet) >= 3 and packet[1] & 0xF0 == 0x60
                ):  # y0 6z ee FF: an error
                    if packet[2] == 0x41:
                        # "Command not executable": likely already in that state, so nothing to do. Not taken
                        # as a fault; the next check shows where the camera is.
                        return False
                    raise ViscaError(
                        "the camera answered with VISCA error " + packet.hex(" ")
                    )
        except socket.timeout:
            return False  # no acknowledgement; the next check shows whether it worked


# ---------------------------------------------------------------- files


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def exec_arg(path):
    """A path quoted for a .desktop file's Exec= line: the spec's quoting (a backslash before " ` $ and \\
    inside double quotes), then the string escape that doubles every backslash, and %% for a %"""
    quoted = '"' + re.sub(r'(["`$\\])', r"\\\1", str(path)) + '"'
    return quoted.replace("\\", "\\\\").replace("%", "%%")


def desktop_entry(icon, autostart=False):
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=" + APP_NAME,
        "Comment=Turn the PTZ cameras on or put them in standby, and see whether they are on",
        "Exec=python3 -I %s%s"
        % (
            exec_arg(pathlib.Path(__file__).resolve()),
            " --background" if autostart else "",
        ),
        "Icon=" + str(icon),
        "Terminal=false",
        "Categories=AudioVideo;",
        # true for the dock: GNOME then hands the click's activation token to the app, without which it opens
        # the window behind the one in front (OBS) and, with notifications off, says nothing. The login entry
        # opens no window, so it has no token to use.
        "StartupNotify=" + ("false" if autostart else "true"),
    ]
    if autostart:
        lines += ["NoDisplay=true", "X-GNOME-Autostart-enabled=true"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the icon


def power_symbol(cx, cy, r, colour, width):
    a = math.radians(40)
    x1, y1 = cx + r * math.sin(a), cy - r * math.cos(a)
    x2 = cx - r * math.sin(a)
    return (
        '<path d="M %.2f %.2f A %.2f %.2f 0 1 1 %.2f %.2f" fill="none" stroke="%s" stroke-width="%.2f" '
        'stroke-linecap="round"/><path d="M %.2f %.2f L %.2f %.2f" stroke="%s" stroke-width="%.2f" '
        'stroke-linecap="round"/>'
        % (
            x1,
            y1,
            r,
            r,
            x2,
            y1,
            colour,
            width,
            cx,
            cy - r - width / 2,
            cx,
            cy - width / 3,
            colour,
            width,
        )
    )


def wheel(cx, cy, r, width):
    return (
        '<circle cx="%.2f" cy="%.2f" r="%.2f" fill="none" stroke="#ffffff" stroke-opacity="0.3" '
        'stroke-width="%.2f"/><path d="M %.2f %.2f A %.2f %.2f 0 1 1 %.2f %.2f" fill="none" stroke="#ffffff" '
        'stroke-width="%.2f" stroke-linecap="round"/>'
        % (cx, cy, r, width, cx, cy - r, r, r, cx - r, cy, width)
    )


def tile(x, y, w, h, rx, state, label, big):
    """One camera's square"""
    fill = STATES[state][1]
    cx, cy = x + w / 2, y + h * (0.6 if label else 0.5)
    r = 13 if big else 8.5
    sw = 4.5 if big else 3.5
    ink = (
        "#1b2433" if state == "noanswer" else "#ffffff"
    )  # dark marks on the white "no answer" square
    out = [
        '<rect x="%g" y="%g" width="%g" height="%g" rx="%g" fill="%s"/>'
        % (x, y, w, h, rx, fill)
    ]
    if label:
        out.append(
            '<text x="%.2f" y="%.2f" font-family="Ubuntu, sans-serif" font-weight="bold" font-size="%g" '
            'fill="%s" fill-opacity="0.9" text-anchor="middle">%s</text>'
            % (cx, y + (13 if big else 15), 9 if big else 12, ink, label)
        )
    mark = (
        '<text x="%.2f" y="%.2f" font-family="Ubuntu, sans-serif" font-weight="bold" font-size="%g" '
        'fill="%s" text-anchor="middle">%%s</text>'
        % (cx, cy + (9 if big else 7), 26 if big else 20, ink)
    )
    if state in ("on", "standby"):
        out.append(power_symbol(cx, cy, r, ink, sw))
    elif state in ("starting", "stopping"):
        out.append(wheel(cx, cy, r, sw))
    elif state in ("failed", "error"):
        out.append(mark % "!")
    else:  # noanswer (dark ? on white) or unknown (white ? on grey)
        out.append(mark % "?")
    return "".join(out)


def icon_svg(cams, states):
    """The dock icon: one square per camera, House Left on the left"""
    if len(cams) == 1:
        body = tile(4, 4, 56, 56, 12, states[0], "CAMERA", True)
    else:
        body = tile(2, 4, 29, 56, 8, states[0], cams[0]["label"], False) + tile(
            33, 4, 29, 56, 8, states[1], cams[1]["label"], False
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">%s</svg>\n' % body
    )


def icon_file(cams, states):
    """The icon's file (written the first time it is needed); one file per look, so the dock reloads it"""
    svg = icon_svg(cams, states)
    # The name includes a fingerprint of the picture, so a changed design never reuses an old file.
    path = ICON_DIR / (
        "%d-%s-%s.svg"
        % (len(cams), "-".join(states), hashlib.sha1(svg.encode()).hexdigest()[:8])
    )
    if not path.exists():
        write_atomic(path, svg)
    return path


def install():
    """Write the dock entry and the login entry; no window"""
    icon = icon_file(load_cameras()[1], ["unknown"])
    write_atomic(DESKTOP, desktop_entry(icon))
    write_atomic(AUTOSTART, desktop_entry(icon, autostart=True))
    print("Camera Power: dock entry %s, login entry %s" % (DESKTOP, AUTOSTART))


# ---------------------------------------------------------------- the app


def run_app():
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gio, GLib, Gtk

    css = Gtk.CssProvider()
    css.load_from_data(b"""
        .cam-name { font-weight: bold; font-size: 1.1em; }
        .cam-host { opacity: 0.6; font-size: 0.85em; }
        .dot { border-radius: 999px; min-width: 14px; min-height: 14px; }
        .dot-on { background: #1f9d55; }
        .dot-standby { background: #c0392b; }
        .dot-noanswer { background: #ffffff; border: 2px solid #1b2433; }
        .dot-error, .dot-failed { background: #8e44ad; }
        .dot-unknown { background: #4a5260; }
        .help { opacity: 0.75; font-size: 0.9em; }
        .problem { color: #c0392b; }
    """)

    class Camera:
        """One camera on the network (one address): what it said, and any command under way"""

        def __init__(self, cam):
            self.cam = cam  # host and port (its name depends on whether one or two cameras are shown)
            self.reported = "unknown"  # what the camera last said: on, standby, error, noanswer, unknown
            self.target = None  # "on" or "standby" while a command is under way
            self.failed = None  # "on" or "standby": a command the camera hadn't carried out after CHANGE_LIMIT
            self.since = 0.0
            self.problem = ""

        @property
        def state(self):
            if self.target:
                return "starting" if self.target == "on" else "stopping"
            if self.failed:
                return "failed"
            return self.reported

    class App(Gtk.Application):
        def __init__(self):
            super().__init__(
                application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE
            )
            self.lock = threading.Lock()
            self.wake = threading.Event()
            self.window = None
            self.rows = []
            self.icon_path = None
            self.checked = None
            # The cameras as shown for one camera and for two, and one Camera per address across both.
            self.layouts = load_cameras()
            self.by_addr = {}
            for info in self.layouts[1] + self.layouts[2]:
                self.by_addr.setdefault((info["host"], info["port"]), Camera(info))
            one = {(c["host"], c["port"]) for c in self.layouts[1]}
            # The camera(s) only two-camera buildings have: House Left. When it answers, show two.
            self.extras = [
                (c["host"], c["port"])
                for c in self.layouts[2]
                if (c["host"], c["port"]) not in one
            ]
            self.count = 1
            self.extra_seen = 0.0
            self.scanned = False  # every address checked once: until then it isn't known whether there are 1 or 2

        def view(self):
            """[(Camera, how it is shown: name, label, host, port)] for the cameras shown now; none until every
            address has been checked once"""
            if not self.scanned:
                return []
            return [
                (self.by_addr[(i["host"], i["port"])], i)
                for i in self.layouts[self.count]
            ]

        # -- start up

        def do_startup(self):
            Gtk.Application.do_startup(self)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            self.hold()  # keep running with no window, to keep the dock icon up to date
            self.update_icon()  # grey ? until every address has answered or timed out, not what was shown before
            # Actions other programs can send: gapplication action church.obs.CameraPower turn-on -1
            # (the number is the camera: 0 the first, 1 the second, -1 all of them).
            for name, target in (("turn-on", "on"), ("standby", "standby")):
                action = Gio.SimpleAction.new(name, GLib.VariantType.new("i"))
                action.connect(
                    "activate",
                    lambda _a, n, t=target: self.command(
                        [
                            c
                            for c, _ in (
                                self.view()
                                if n.get_int32() < 0
                                else self.view()[n.get_int32() : n.get_int32() + 1]
                            )
                        ],
                        t,
                    ),
                )
                self.add_action(action)
            threading.Thread(target=self.poll_loop, daemon=True).start()

        def do_command_line(self, command_line):
            if "--background" not in command_line.get_arguments()[1:]:
                self.activate()
            return 0

        def do_activate(self):
            if not self.window:
                self.build_window()
            self.window.present()

        # -- cameras

        def check(self, cam):
            try:
                reported, problem = ask_power(cam.cam), ""
            except ViscaError as e:
                reported, problem = (
                    "error",
                    str(e),
                )  # it answered, so it is on the network
            except OSError as e:
                reported, problem = "noanswer", str(e) or "timed out"
            with self.lock:
                cam.reported = reported
                cam.problem = problem
                if cam.target and reported == cam.target:
                    cam.target = None
                elif cam.target and time.time() - cam.since > CHANGE_LIMIT:
                    cam.failed, cam.target = cam.target, None
                elif cam.failed and reported == cam.failed:
                    cam.failed = None  # it got there in the end

        def poll_loop(self):
            while True:
                cams = list(self.by_addr.values())
                # Every address at once, so one with nothing on it (House Left at Quail) doesn't hold up the rest.
                threads = [
                    threading.Thread(target=self.check, args=(c,), daemon=True)
                    for c in cams
                ]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                with self.lock:
                    now = time.time()
                    if any(self.by_addr[a].reported != "noanswer" for a in self.extras):
                        self.extra_seen, count = now, 2
                    elif self.count == 2 and (
                        now - self.extra_seen < DROP_AFTER
                        or any(c.target for c in cams)
                    ):
                        count = 2  # House Left has only just gone quiet, or a camera is changing: keep both
                    else:
                        count = 1
                    changed = count != self.count or not self.scanned
                    self.count, self.scanned = count, True
                self.checked = time.strftime("%H:%M:%S")
                GLib.idle_add(self.layout_changed if changed else self.refresh)
                changing = any(c.target for c in cams)
                self.wake.wait(POLL_CHANGING if changing else POLL)
                self.wake.clear()

        def command(self, cams, target):
            if target == "standby" and obs_running():
                # Never turn a camera off under OBS (the actions other programs send come here too).
                print(
                    "Camera Power: not putting %s into standby, because OBS is open"
                    % ", ".join(c.cam["host"] for c in cams),
                    file=sys.stderr,
                    flush=True,
                )
                self.refuse_standby(cams)
                return
            # Mark them as changing before anything is sent, so the buttons are greyed out at once and a second
            # click can't send the command again. A camera already there (one that is on, for Turn all on) is
            # left alone.
            with self.lock:
                cams = [c for c in cams if c.reported != target]
                for cam in cams:
                    cam.target, cam.since, cam.problem, cam.failed = (
                        target,
                        time.time(),
                        "",
                        None,
                    )
            self.refresh()

            def run():
                for cam in cams:
                    try:
                        set_power(cam.cam, target)
                    except ViscaError as e:
                        with self.lock:
                            cam.target, cam.reported, cam.problem = (
                                None,
                                "error",
                                str(e),
                            )
                    except OSError as e:
                        with self.lock:
                            cam.target, cam.reported, cam.problem = (
                                None,
                                "noanswer",
                                str(e) or "timed out",
                            )
                    GLib.idle_add(self.refresh)
                self.wake.set()

            threading.Thread(target=run, daemon=True).start()

        def toggle(self, cams):
            """The button: turn the camera(s) off if they are all on, else turn them on. Turning off is
            refused while OBS is open, and otherwise asks first."""
            with self.lock:
                target = "standby" if all(c.reported == "on" for c in cams) else "on"
            if target == "on" or obs_running():
                self.command(
                    cams, target
                )  # refuses standby while OBS is open, and says why
                return
            names = " and ".join(i["name"] for c, i in self.view() if c in cams)
            ask = Gtk.AlertDialog(
                message="Turn off %s?" % names,
                detail="The camera goes into standby and its picture stops. Turning it back on "
                "takes about 30 seconds.",
                buttons=["Cancel", "Turn off"],
                cancel_button=0,
                default_button=0,
            )

            def answered(dialog, result):
                try:
                    if dialog.choose_finish(result) == 1:
                        self.command(cams, "standby")
                except GLib.Error:
                    pass  # closed without choosing

            ask.choose(self.window, None, answered)

        def refuse_standby(self, cams):
            """Say, in the app's window, that the camera(s) can't be turned off while OBS is open: for the button
            and for a standby action sent by another program alike (a dialog, as notifications are off)"""
            names = (
                " and ".join(i["name"] for c, i in self.view() if c in cams)
                or "the camera"
            )
            self.activate()  # opens the window if it isn't open
            Gtk.AlertDialog(
                message="Close OBS first",
                detail="OBS is open, so %s can't be turned off from here: the stream would lose "
                "its picture. Close OBS, then turn the camera off." % names,
            ).show(self.window)

        # -- the dock icon

        def update_icon(self):
            with self.lock:
                view = self.view()
                infos = [i for _, i in view]
                states = [c.state for c, _ in view]
            if not view:  # still looking: one grey square with a ?
                infos, states = self.layouts[1], ["unknown"]
            path = icon_file(infos, states)
            if path != self.icon_path:
                self.icon_path = path
                write_atomic(DESKTOP, desktop_entry(path))

        # -- the window

        def build_window(self):
            win = Gtk.ApplicationWindow(application=self, title=APP_NAME)
            win.set_default_size(380, -1)
            win.set_hide_on_close(
                True
            )  # closing the window leaves the app running for the dock icon
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            for side in ("top", "bottom", "start", "end"):
                getattr(box, "set_margin_" + side)(18)
            win.set_child(box)

            self.found = Gtk.Label(xalign=0)
            self.found.add_css_class("cam-name")
            box.append(self.found)

            self.cam_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            box.append(self.cam_box)
            # One button for every camera: "Turn all off" when they are all on, else "Turn all on".
            self.all_row = Gtk.Button()
            self.all_row.connect(
                "clicked", lambda _b: self.toggle([c for c, _ in self.view()])
            )
            box.append(self.all_row)

            self.help = Gtk.Label(xalign=0, wrap=True, max_width_chars=44)
            self.help.add_css_class("help")
            box.append(self.help)

            # Where the cameras are on the network, for whoever is fixing a "No answer": the ones shown
            # (filled in by build_rows).
            self.notes = Gtk.Label(
                xalign=0,
                wrap=True,
                max_width_chars=44,
                selectable=True,
                use_markup=True,
            )
            self.notes.add_css_class("help")
            expander = Gtk.Expander(label="Camera addresses")
            expander.set_child(self.notes)
            box.append(expander)
            self.window = win
            self.build_rows()
            self.refresh()

        def layout_changed(self):
            """One camera found where there were two, or the other way round"""
            if self.window:
                self.build_rows()
            return self.refresh()

        def build_rows(self):
            child = self.cam_box.get_first_child()
            while child:
                self.cam_box.remove(child)
                child = self.cam_box.get_first_child()
            self.rows = []
            view = self.view()
            for cam, info in view:
                frame = Gtk.Frame()
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                for side in ("top", "bottom", "start", "end"):
                    getattr(inner, "set_margin_" + side)(12)
                frame.set_child(inner)
                head = Gtk.Box(spacing=8)
                name = Gtk.Label(label=info["name"], xalign=0)
                name.add_css_class("cam-name")
                host = Gtk.Label(label=info["host"], xalign=0, hexpand=True)
                host.add_css_class("cam-host")
                head.append(name)
                head.append(host)
                inner.append(head)
                status = Gtk.Box(spacing=8)
                dot = Gtk.Box(valign=Gtk.Align.CENTER)
                dot.add_css_class("dot")
                spinner = Gtk.Spinner()
                text = Gtk.Label(xalign=0)
                status.append(dot)
                status.append(spinner)
                status.append(text)
                inner.append(status)
                problem = Gtk.Label(xalign=0, wrap=True, max_width_chars=44)
                problem.add_css_class("problem")
                inner.append(problem)
                # One button: "Turn off" when the camera is on, else "Turn on".
                button = Gtk.Button()
                button.connect("clicked", lambda _b, c=cam: self.toggle([c]))
                inner.append(button)
                self.cam_box.append(frame)
                self.rows.append((cam, info, dot, spinner, text, problem, button))
            two = len(view) > 1
            self.all_row.set_visible(two)
            esc = GLib.markup_escape_text
            if not view:
                self.notes.set_label(esc("Looking for the cameras…"))
                return
            lines = [
                "<b>%s</b>"
                % esc(
                    "Two cameras (Independence)"
                    if two
                    else "One camera (Alkire and Quail)"
                )
            ]
            lines += [esc("%s: %s" % (i["name"], i["host"])) for _, i in view]
            lines += [
                "",
                esc(
                    "Each camera must be at its address, on port %d, for this app and for OBS to reach it. "
                    "The address is set on the camera itself. This app reads it from %s; if a camera's "
                    "address changes, change it there and in OBS (the PTZ device's settings)."
                    % (view[0][1]["port"], CAMERAS_FILE)
                ),
            ]
            self.notes.set_label("\n".join(lines))

        def refresh(self):
            self.update_icon()
            if not self.window:
                return False
            with self.lock:
                for cam, info, dot, spinner, text, problem, button in self.rows:
                    state = cam.state
                    changing = state in ("starting", "stopping")
                    for cls in list(dot.get_css_classes()):
                        if cls.startswith("dot-"):
                            dot.remove_css_class(cls)
                    dot.add_css_class("dot-" + state)
                    dot.set_visible(not changing)
                    spinner.set_visible(changing)
                    spinner.set_spinning(changing)
                    text.set_label(STATES[state][0])
                    if state == "failed":
                        now = {
                            "on": "still on",
                            "standby": "still in standby (off)",
                        }.get(cam.reported, "not answering")
                        did = "turn on" if cam.failed == "on" else "go into standby"
                        text.set_label("Didn't " + did)
                        problem.set_label(
                            "%s didn't %s within %d seconds. It is %s. Try again; if it still "
                            "doesn't, check that the camera has power and is on the network."
                            % (info["name"], did, CHANGE_LIMIT, now)
                        )
                    elif state == "error":
                        problem.set_label(
                            "%s answered, but with an error. Try again; if it keeps happening, "
                            "turn the camera off at the wall and back on."
                            % info["name"]
                        )
                        problem.set_tooltip_text(cam.problem)  # the camera's error code
                    elif state == "noanswer":
                        problem.set_label(
                            "Can't reach %s at %s. Check that it is plugged in and on the network."
                            % (info["name"], info["host"])
                        )
                        problem.set_tooltip_text(
                            cam.problem
                        )  # the technical reason, for whoever is fixing it
                    else:
                        problem.set_label("")
                    problem.set_visible(state in ("noanswer", "failed", "error"))
                    if changing:
                        button.set_label(
                            "Turning on…" if state == "starting" else "Turning off…"
                        )
                    else:
                        button.set_label(
                            "Turn off" if cam.reported == "on" else "Turn on"
                        )
                    button.set_sensitive(not changing)
                cams = [c for c, _ in self.view()]
                busy = any(c.target for c in cams)
                self.all_row.set_label(
                    "Turn all off"
                    if all(c.reported == "on" for c in cams)
                    else "Turn all on"
                )
                self.all_row.set_sensitive(not busy)
            two = self.count == 2
            if not self.scanned:
                self.found.set_label("Looking for cameras…")
                self.help.set_label(
                    "Checking every camera address; this takes up to %d seconds."
                    % TIMEOUT
                )
                return False
            else:
                self.found.set_label(
                    "2 cameras found (Independence)" if two else "1 camera found"
                )
            if two:
                extra = (
                    " Left and right are as seen from the pews, looking at the pulpit."
                )
            else:
                left = [
                    i for i in self.layouts[2] if (i["host"], i["port"]) in self.extras
                ]
                extra = "".join(
                    " Independence has two cameras: if this is Independence, %s (%s) isn't answering."
                    % (i["name"], i["host"])
                    for i in left
                )
            self.help.set_label(
                "A camera takes about 30 seconds to turn on.%s Checked %s."
                % (extra, self.checked or "…")
            )
            return False

    return App().run(sys.argv)


def main():
    args = sys.argv[1:]
    if "--install" in args:
        install()
        return 0
    return run_app()


if __name__ == "__main__":
    sys.exit(main())
