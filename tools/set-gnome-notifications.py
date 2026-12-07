#!/usr/bin/env python3
"""Turn off popups on the Ubuntu desktop: GNOME's notifications and the Software Updater window.

Usage: set-gnome-notifications.py   (as the person who uses OBS; no sudo)
A popup can land on top of OBS, or on a projector or the stream, mid-meeting, so these computers never show them.
- Notification banners and lock-screen notifications are turned off (gsettings), and so is each app's
  notifications (KNOWN_APPS and every app GNOME has seen), which keeps them out of the list under the clock too.
  An app GNOME hasn't seen before can still add to the list until the next run turns it off, and a notification
  that names no app (a bare notify-send) still goes in the list; neither pops up. This needs the user's desktop
  session (D-Bus); without one it is skipped and says so.
- Software Updater no longer opens by itself: update-notifier, which opens it, is kept from starting at login
  (a Hidden=true copy of its autostart entry in ~/.config/autostart). Takes effect at the next login. Software
  Updater can still be opened from the app menu.
- It adds itself to the user's login programs (~/.config/autostart/church-no-popups.desktop), so all of this is
  done again at every login.
setup-obs-flatpak.sh and obs-config-update.py run it too, so the popups are turned off again if someone turned them
on. (The popups that need root to turn off, Ubuntu release upgrade offers and crash reports, are kept off at
every boot by setup-obs-flatpak.sh's church-no-popups service.) Ubuntu only: the Windows setup doesn't do this.
"""

import ast
import os
import pathlib
import shutil
import subprocess

SCHEMA = "org.gnome.desktop.notifications"
SETTINGS = {"show-banners": "false", "show-in-lock-screen": "false"}
APP_SCHEMA = SCHEMA + ".application"
APP_PATH = "/org/gnome/desktop/notifications/application/{}/"
# Apps these computers run, turned off before they ever notify (GNOME's id: the .desktop file's name, lowercase,
# dots as dashes). Any other app GNOME has seen (its application-children list) is turned off too.
KNOWN_APPS = [
    "com-obsproject-studio",
    "zoom",
    "google-chrome",
    "com-google-chrome",
    "update-manager",
    "update-notifier",
    "org-gnome-settings",
    "gnome-initial-setup",
]
UPDATE_NOTIFIER = "update-notifier.desktop"
AUTOSTART = pathlib.Path.home() / ".config" / "autostart"


def write_if_changed(path, text):
    if not path.exists() or path.read_text(encoding="utf-8", errors="replace") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


# Notification banners (needs the desktop session: without one, gsettings changes a throwaway copy and says nothing).
if not shutil.which("gsettings"):
    pass  # not GNOME
elif not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
    print(
        "No desktop session; notification popups were not turned off (the next run from the desktop does it)."
    )
else:

    def gsettings(*args):
        return subprocess.run(
            ["gsettings", *args], capture_output=True, text=True, timeout=20, check=True
        ).stdout.strip()

    try:
        for key, value in SETTINGS.items():
            gsettings("set", SCHEMA, key, value)
        # Each app off (enable=false): its notifications don't pop up or go in the list under the clock.
        seen = gsettings("get", SCHEMA, "application-children")
        apps = ast.literal_eval(seen.removeprefix("@as ")) if seen else []
        apps += [a for a in KNOWN_APPS if a not in apps]
        for app in apps:
            gsettings("set", f"{APP_SCHEMA}:{APP_PATH.format(app)}", "enable", "false")
        gsettings("set", SCHEMA, "application-children", str(apps))
        print(f"GNOME notifications are off ({len(apps)} apps).")
    except (subprocess.SubprocessError, OSError, ValueError, SyntaxError):
        print(
            "Could not change GNOME's notification settings; notification popups were not turned off."
        )

# Software Updater: hide update-notifier's autostart entry for this user.
if pathlib.Path("/etc/xdg/autostart", UPDATE_NOTIFIER).exists():
    write_if_changed(
        AUTOSTART / UPDATE_NOTIFIER,
        "[Desktop Entry]\nType=Application\nName=Update Notifier\nExec=update-notifier\nHidden=true\n",
    )
    print("Software Updater won't open by itself (from the next login).")

# This script again at every login, so everything above is put back each time the computer is used.
write_if_changed(
    AUTOSTART / "church-no-popups.desktop",
    "[Desktop Entry]\nType=Application\nName=Church OBS: no popups\n"
    f'Exec=python3 -I "{pathlib.Path(__file__).resolve()}"\n'
    "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n",
)
