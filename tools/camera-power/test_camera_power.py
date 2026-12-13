#!/usr/bin/env python3
"""Tests for Camera Power's camera talk (reading the cameras' VISCA replies) and its dock entry, with made-up
replies instead of real cameras. Needs no camera, network or desktop:

  python3 -m unittest discover -s tools/camera-power -v
"""

import importlib.util
import pathlib
import socket
import unittest
from unittest import mock

_spec = importlib.util.spec_from_file_location(
    "camera_power", pathlib.Path(__file__).with_name("camera-power.py")
)
cp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp)

CAM = dict(
    host="192.0.2.1", port=5678
)  # never contacted: the connection is replaced below


class FakeSocket:
    """Hands out the given chunks of bytes, one per recv(), then a closed connection (or a timeout)"""

    def __init__(self, *chunks, then_timeout=False):
        self.chunks = [bytes.fromhex(c) for c in chunks]
        self.then_timeout = then_timeout
        self.sent = b""

    def recv(self, _n):
        if self.chunks:
            return self.chunks.pop(0)
        if self.then_timeout:
            raise socket.timeout("timed out")
        return b""

    def sendall(self, data):
        self.sent += data

    def settimeout(self, _t):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def camera(*chunks, **kw):
    """Make the next connection a FakeSocket with these replies"""
    sock = FakeSocket(*chunks, **kw)
    return mock.patch.object(cp.socket, "create_connection", return_value=sock), sock


class Packets(unittest.TestCase):
    def test_split_and_joined(self):
        # One reply split over two reads, then two replies in one read.
        replies = cp.packets(FakeSocket("9050", "02ff", "9041ff9051ff"), errors=True)
        self.assertEqual(
            [next(replies).hex() for _ in range(3)], ["905002ff", "9041ff", "9051ff"]
        )

    def test_error_raises(self):
        with self.assertRaises(cp.ViscaError):
            list(cp.packets(FakeSocket("906002ff")))

    def test_error_passed_on(self):
        self.assertEqual(
            next(cp.packets(FakeSocket("906041ff"), errors=True)).hex(), "906041ff"
        )

    def test_closed(self):
        with self.assertRaises(ConnectionError):
            list(cp.packets(FakeSocket("9050")))


class AskPower(unittest.TestCase):
    def ask(self, *chunks, **kw):
        patch, sock = camera(*chunks, **kw)
        with patch:
            result = cp.ask_power(CAM)
        self.assertEqual(sock.sent, cp.POWER_INQ)
        return result

    def test_on(self):
        self.assertEqual(self.ask("905002ff"), "on")

    def test_standby(self):
        self.assertEqual(self.ask("905003ff"), "standby")

    def test_power_error_code(self):
        self.assertEqual(self.ask("905004ff"), "error")

    def test_reply_in_pieces(self):
        self.assertEqual(self.ask("90", "50", "02", "ff"), "on")

    def test_command_not_executable_is_standby(self):
        # The Quail camera's answer the whole time it is in standby (tested 2026-12-06).
        self.assertEqual(self.ask("906041ff"), "standby")

    def test_other_error(self):
        with self.assertRaises(cp.ViscaError):
            self.ask("906002ff")

    def test_other_error_is_not_no_answer(self):
        # An error reply means the camera is there; it must not be shown as "No answer".
        self.assertFalse(issubclass(cp.ViscaError, OSError))

    def test_closed_without_answer(self):
        with self.assertRaises(OSError):
            self.ask()

    def test_silent(self):
        with self.assertRaises(OSError):
            self.ask(then_timeout=True)


class SetPower(unittest.TestCase):
    def send(self, target, *chunks, **kw):
        patch, sock = camera(*chunks, **kw)
        with patch:
            result = cp.set_power(CAM, target)
        self.assertEqual(sock.sent, cp.POWER_SET[target])
        return result

    def test_taken(self):
        self.assertTrue(self.send("on", "9042ff", "9052ff"))

    def test_done_only(self):
        self.assertTrue(self.send("standby", "9051ff"))

    def test_no_acknowledgement(self):
        self.assertFalse(self.send("on", then_timeout=True))

    def test_command_not_executable_is_nothing_to_do(self):
        self.assertFalse(self.send("on", "906041ff"))

    def test_other_error(self):
        with self.assertRaises(cp.ViscaError):
            self.send("standby", "906002ff")


class DesktopEntry(unittest.TestCase):
    def test_plain_path(self):
        self.assertEqual(
            cp.exec_arg("/home/b/church-obs-setup/tools/camera-power/camera-power.py"),
            '"/home/b/church-obs-setup/tools/camera-power/camera-power.py"',
        )

    def test_odd_path(self):
        # The spec's quoting (\" \$ \` \\), then the string escape that doubles backslashes, then %%.
        self.assertEqual(
            cp.exec_arg('/h/50%"x$y`z\\w.py'), r'"/h/50%%\\"x\\$y\\`z\\\\w.py"'
        )

    def test_entries(self):
        dock = cp.desktop_entry("/i.svg")
        login = cp.desktop_entry("/i.svg", autostart=True)
        self.assertIn("Exec=python3 -I ", dock)
        self.assertNotIn("--background", dock)
        self.assertIn("StartupNotify=true", dock)
        self.assertIn("--background", login)
        self.assertIn("NoDisplay=true", login)


class Icon(unittest.TestCase):
    def test_every_state_draws(self):
        cams = cp.load_cameras()
        for state in cp.STATES:
            self.assertIn("<svg", cp.icon_svg(cams[1], [state]))
            self.assertIn("<svg", cp.icon_svg(cams[2], [state, "on"]))


if __name__ == "__main__":
    unittest.main()
