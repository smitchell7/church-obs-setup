"""Checks for the notch filters on "USB Audio" (tools/hum-notch-vst/ and the scene collections).

Run from the repo root, on Ubuntu or Windows, with no extra packages:

    python3 -m unittest discover tests

What it checks:
- build.sh and build-windows.ps1 build the same notches, with the same settings and unique plug-in IDs.
- Every VST filter in a scene collection has a plug-in that build.sh builds, and a prebuilt Windows DLL.
- Every collection with notch filters has the same set, including HumComb, Notch8016 and the QuietExpander (off).
- The notch design (the same maths as tone_notch_vst.c and hum_comb_vst.c) removes its tones and leaves the
  rest alone.
- With gcc, clang or cc on the PATH (Ubuntu has gcc after setup), it builds the real plug-ins from
  tone_notch_vst.c and hum_comb_vst.c and measures them; on Windows it uses the committed DLLs. Without a
  compiler (or a DLL) those tests are skipped.
"""

import ctypes
import json
import math
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
VST = REPO / "tools" / "hum-notch-vst"
COLLECTIONS = sorted((REPO / "obs-configuration").glob("*/*.json"))
RATE = 48000.0

# The filters every collection with notches has on "USB Audio", in order (issue #33 added Notch8016 and the
# QuietExpander; HumComb follows HumNotch for the odd harmonics of a harsh 60 Hz buzz).
EXPECTED_FILTERS = [
    "HumNotch",
    "HumComb",
    "SquealNotch",
    "Notch6381",
    "Notch13623",
    "Notch8016",
    "QuietExpander",
]

# The plug-ins built from their own source file (not tone_notch_vst.c), by both build scripts.
OWN_SOURCE = {"HumNotch": "hum_notch_vst.c", "HumComb": "hum_comb_vst.c"}


def linux_builds():
    """{plugin name: {NOTCH_HZ, NOTCH_Q, NOTCH_NAME, NOTCH_ID}} for the tone notches in build.sh."""
    text = (
        (VST / "build.sh")
        .read_text(encoding="utf-8")
        .replace("\\\r\n", " ")
        .replace("\\\n", " ")
    )
    builds = {}
    for line in text.splitlines():
        out = re.search(
            r'-o "\$HOME/\.vst/([^"]+)\.so" "\$HERE/tone_notch_vst\.c"', line
        )
        if out:
            builds[out.group(1)] = dict(
                re.findall(r"-D(NOTCH_\w+)=('[^']*'|\S+)", line)
            )
    for d in builds.values():
        d["NOTCH_NAME"] = d["NOTCH_NAME"].strip("'")
    return builds


def windows_builds():
    """The same, from build-windows.ps1."""
    text = (VST / "build-windows.ps1").read_text(encoding="utf-8")
    builds = {}
    for name, defines in re.findall(
        r"^Build '(\w+)' 'tone_notch_vst\.c' @\((.*)\)\s*$", text, re.M
    ):
        builds[name] = dict(d.split("=", 1) for d in re.findall(r"'([^']*)'", defines))
    return builds


def c_define(source, name):
    """A number #defined in one of the plug-in sources, e.g. c_define("hum_comb_vst.c", "WIDTH_HZ")."""
    m = re.search(
        rf"^#define {name} ([0-9.]+)", (VST / source).read_text(encoding="utf-8"), re.M
    )
    return float(m.group(1))


def hum_comb_notches():
    """[(frequency, q)] for every notch in hum_comb_vst.c, as its set_rate() works them out."""
    hum, first, count, width = (
        c_define("hum_comb_vst.c", n)
        for n in ("HUM_HZ", "FIRST_HARMONIC", "NOTCHES", "WIDTH_HZ")
    )
    return [
        (hum * (first + 2 * n), hum * (first + 2 * n) / width)
        for n in range(int(count))
    ]


def usb_audio_filters(path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    for source in doc["sources"]:
        if source["name"] == "USB Audio":
            return source.get("filters", [])
    return []


def notch_coeffs(hz, q, rate=RATE):
    """The RBJ notch from set_rate() in tone_notch_vst.c: (b0, b1, b2, a1, a2)."""
    w = 2 * math.pi * hz / rate
    alpha = math.sin(w) / (2 * q)
    a0 = 1 + alpha
    return (
        1 / a0,
        -2 * math.cos(w) / a0,
        1 / a0,
        -2 * math.cos(w) / a0,
        (1 - alpha) / a0,
    )


def chain_gain_db(notches, hz):
    return sum(gain_db(notch_coeffs(f, q), hz) for f, q in notches)


def gain_db(coeffs, hz, rate=RATE):
    b0, b1, b2, a1, a2 = coeffs
    z = complex(
        math.cos(2 * math.pi * hz / rate), -math.sin(2 * math.pi * hz / rate)
    )  # z^-1
    h = (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z)
    return 20 * math.log10(max(abs(h), 1e-12))


class BuildScripts(unittest.TestCase):
    def test_linux_and_windows_build_the_same_notches(self):
        self.assertEqual(linux_builds(), windows_builds())

    def test_notch_8016_is_built(self):
        b = linux_builds()["Notch8016"]
        self.assertEqual(float(b["NOTCH_HZ"]), 8016.0)
        self.assertEqual(float(b["NOTCH_Q"]), 12.0)

    def test_plugins_with_their_own_source_are_built_by_both_scripts(self):
        sh = (VST / "build.sh").read_text(encoding="utf-8")
        ps1 = (VST / "build-windows.ps1").read_text(encoding="utf-8")
        for name, source in OWN_SOURCE.items():
            with self.subTest(plugin=name):
                self.assertIn(f'-o "$HOME/.vst/{name}.so" "$HERE/{source}"', sh)
                self.assertIn(f"Build '{name}' '{source}' @()", ps1)

    def test_plugin_ids_are_unique(self):
        ids = [b["NOTCH_ID"].lower() for b in linux_builds().values()]
        # HumNotch and HumComb are built from their own sources, each with its own ID.
        for source in OWN_SOURCE.values():
            own = re.search(
                r"uniqueID\s*=\s*(0x[0-9a-fA-F]+)",
                (VST / source).read_text(encoding="utf-8"),
            )
            ids.append(own.group(1).lower())
        self.assertEqual(len(ids), len(set(ids)), ids)


class Collections(unittest.TestCase):
    def test_every_vst_filter_has_a_linux_build(self):
        built = set(linux_builds()) | set(OWN_SOURCE)
        for path in COLLECTIONS:
            for f in usb_audio_filters(path):
                if f["id"] == "vst_filter":
                    plugin = pathlib.PurePosixPath(f["settings"]["plugin_path"])
                    with self.subTest(collection=path.name, filter=f["name"]):
                        self.assertEqual(str(plugin.parent), "@HOME@/.vst")
                        self.assertIn(plugin.stem, built)
                        self.assertEqual(plugin.stem, f["name"])

    def test_every_vst_filter_has_a_windows_dll(self):
        # The DLLs are prebuilt by build-windows.ps1 (needs clang) and committed; without one, that filter
        # silently doesn't load on Windows.
        missing = sorted(
            {
                pathlib.PurePosixPath(f["settings"]["plugin_path"]).stem + ".dll"
                for path in COLLECTIONS
                for f in usb_audio_filters(path)
                if f["id"] == "vst_filter"
            }
            - {p.name for p in (VST / "windows").glob("*.dll")}
        )
        self.assertEqual(
            missing,
            [],
            "run tools/hum-notch-vst/build-windows.ps1 and commit the new DLLs",
        )

    def test_collections_with_notches_have_the_full_set(self):
        checked = 0
        for path in COLLECTIONS:
            names = [f["name"] for f in usb_audio_filters(path)]
            if not names:
                continue  # the Control collection has no USB Audio filters
            checked += 1
            with self.subTest(collection=path.name):
                self.assertEqual(names, EXPECTED_FILTERS)
        self.assertGreaterEqual(checked, 4)

    def test_filter_uuids_are_unique(self):
        for path in COLLECTIONS:
            uuids = [f["uuid"] for f in usb_audio_filters(path)]
            with self.subTest(collection=path.name):
                self.assertEqual(len(uuids), len(set(uuids)))

    def test_quiet_expander_is_off_and_gentle(self):
        for path in COLLECTIONS:
            for f in usb_audio_filters(path):
                if f["name"] != "QuietExpander":
                    continue
                s = f["settings"]
                with self.subTest(collection=path.name):
                    self.assertEqual(f["id"], "expander_filter")
                    # Off by default: turn it on with the eye icon after checking it at a rehearsal.
                    self.assertFalse(f["enabled"])
                    self.assertEqual(
                        s["ratio"], 2.0
                    )  # gentle: nothing is cut off completely
                    # Filters run before the -8 dB fader. The quiet-room noise is about -60 to -52 dB at the
                    # filter and the music about -27 to -17 dB, so the threshold has to sit between them.
                    self.assertGreater(s["threshold"], -52.0)
                    self.assertLess(s["threshold"], -35.0)
                    self.assertGreaterEqual(
                        s["release_time"], 500
                    )  # slow, so reverb tails aren't chopped


class NotchDesign(unittest.TestCase):
    """The filter maths from tone_notch_vst.c, at OBS's 48 kHz."""

    def test_notch_8016_removes_the_whine(self):
        c = notch_coeffs(8016.0, 12.0)
        # The whine is about 30 dB above the room; the notch must take out more than that, even if the tone
        # wanders by a few Hz.
        for hz in (8010.0, 8016.0, 8022.0):
            self.assertLess(gain_db(c, hz), -30.0, hz)

    def test_notch_8016_leaves_music_alone(self):
        c = notch_coeffs(8016.0, 12.0)
        for hz in (100, 440, 1000, 2000, 4000, 6000, 10000, 12000, 16000):
            self.assertGreater(gain_db(c, hz), -1.0, hz)

    def test_notch_8016_is_narrow(self):
        c = notch_coeffs(8016.0, 12.0)
        # -3 dB points about 8016/12 = 670 Hz apart: a thin slice, not the 2.5 kHz the SquealNotch takes.
        lo = next(hz for hz in range(7000, 8016) if gain_db(c, hz) < -3)
        hi = next(hz for hz in range(9000, 8016, -1) if gain_db(c, hz) < -3)
        self.assertLess(hi - lo, 800)

    def test_squeal_notch_misses_8016(self):
        # Why Notch8016 is needed: the old SquealNotch only takes about 4 dB off the whine.
        self.assertGreater(gain_db(notch_coeffs(10000.0, 4.0), 8016.0), -6.0)


class HumCombDesign(unittest.TestCase):
    """The filter maths from hum_comb_vst.c, at OBS's 48 kHz."""

    def test_covers_the_odd_harmonics_above_hum_notch(self):
        # HumNotch has 60, 120, 180 and 240 Hz; HumComb carries on with 300, 420 ... 2340 Hz.
        self.assertEqual(
            [round(f) for f, _ in hum_comb_notches()], list(range(300, 2341, 120))
        )

    def test_removes_the_buzz(self):
        notches = hum_comb_notches()
        for f, _ in notches:
            with self.subTest(hz=f):
                self.assertLess(chain_gain_db(notches, f), -40.0)
                # The mains frequency wanders by a few hundredths of a hertz; the notches still bite.
                for drift in (-0.02, 0.02):
                    self.assertLess(
                        chain_gain_db(notches, f * (60.0 + drift) / 60.0), -6.0
                    )

    def test_leaves_music_alone(self):
        notches = hum_comb_notches()
        # Halfway between the notches (the even harmonics, 60 Hz from the nearest notch), and away from them.
        for hz in [120.0 * k for k in range(3, 20)] + [
            50.0,
            100.0,
            250.0,
            2500.0,
            4000.0,
            10000.0,
        ]:
            with self.subTest(hz=hz):
                self.assertGreater(chain_gain_db(notches, hz), -0.5)

    def test_takes_only_a_thin_slice(self):
        # Every notch is 4 Hz wide: under 5% of 20 Hz to 3 kHz loses more than 3 dB.
        notches = hum_comb_notches()
        grid = [20.0 + i * 0.25 for i in range(int((3000 - 20) / 0.25))]
        lost = sum(chain_gain_db(notches, hz) < -3.0 for hz in grid) / len(grid)
        self.assertLess(lost, 0.05)


def find_compiler():
    for cc in ("gcc", "clang", "cc"):
        if shutil.which(cc):
            return cc
    return None


def run_sine(lib, hz, frames=48000):
    """Runs a sine through a VST plug-in library and returns the gain in dB (after the filter settles)."""
    Dispatcher = ctypes.CFUNCTYPE(
        ctypes.c_ssize_t,
        ctypes.c_void_p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_ssize_t,
        ctypes.c_void_p,
        ctypes.c_float,
    )
    Process = ctypes.CFUNCTYPE(
        None,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_float)),
        ctypes.POINTER(ctypes.POINTER(ctypes.c_float)),
        ctypes.c_int32,
    )

    class AEffect(ctypes.Structure):
        _fields_ = [
            ("magic", ctypes.c_int32),
            ("dispatcher", Dispatcher),
            ("process", ctypes.c_void_p),
            ("setParameter", ctypes.c_void_p),
            ("getParameter", ctypes.c_void_p),
            ("ints", ctypes.c_int32 * 5),
            ("resvd", ctypes.c_ssize_t * 2),
            ("ints2", ctypes.c_int32 * 3),
            ("ioRatio", ctypes.c_float),
            ("object", ctypes.c_void_p),
            ("user", ctypes.c_void_p),
            ("uniqueID", ctypes.c_int32),
            ("version", ctypes.c_int32),
            ("processReplacing", Process),
        ]

    main = lib.VSTPluginMain
    main.restype = ctypes.POINTER(AEffect)
    main.argtypes = [ctypes.c_void_p]
    eff = main(None)
    assert eff.contents.magic == 0x56737450
    eff.contents.dispatcher(eff, 10, 0, 0, None, RATE)  # effSetSampleRate
    buf = [
        (ctypes.c_float * frames)(
            *(math.sin(2 * math.pi * hz * i / RATE) for i in range(frames))
        )
        for _ in range(2)
    ]
    out = [(ctypes.c_float * frames)() for _ in range(2)]
    ins = (ctypes.POINTER(ctypes.c_float) * 2)(
        *(ctypes.cast(b, ctypes.POINTER(ctypes.c_float)) for b in buf)
    )
    outs = (ctypes.POINTER(ctypes.c_float) * 2)(
        *(ctypes.cast(b, ctypes.POINTER(ctypes.c_float)) for b in out)
    )
    eff.contents.processReplacing(eff, ins, outs, frames)
    eff.contents.dispatcher(eff, 1, 0, 0, None, 0.0)  # effClose
    tail = slice(frames // 2, frames)  # skip the filter settling in
    rms = lambda xs: math.sqrt(sum(x * x for x in xs) / len(xs))  # noqa: E731
    return 20 * math.log10(max(rms(out[0][tail]), 1e-9) / rms(buf[0][tail]))


WINDOWS_DLL = VST / "windows" / "Notch8016.dll"


@unittest.skipUnless(
    WINDOWS_DLL.exists() if sys.platform == "win32" else find_compiler(),
    "Windows: no Notch8016.dll; elsewhere: no C compiler (gcc, clang or cc) on the PATH",
)
class RealPlugin(unittest.TestCase):
    """Runs audio through the real Notch8016: on Windows the committed DLL, elsewhere a fresh build of
    tone_notch_vst.c with build.sh's settings."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = None
        if sys.platform == "win32":
            cls.lib = ctypes.CDLL(str(WINDOWS_DLL))
            return
        b = linux_builds()["Notch8016"]
        cls.tmp = tempfile.TemporaryDirectory()
        so = pathlib.Path(cls.tmp.name) / "Notch8016.so"
        defines = [f"-DNOTCH_{k[6:]}={v}" for k, v in b.items()]
        subprocess.run(
            [
                find_compiler(),
                "-O2",
                "-fPIC",
                "-shared",
                *defines,
                "-o",
                str(so),
                str(VST / "tone_notch_vst.c"),
                "-lm",
            ],
            check=True,
        )
        cls.lib = ctypes.CDLL(str(so))

    @classmethod
    def tearDownClass(cls):
        if cls.tmp:
            cls.tmp.cleanup()

    def test_real_plugin_removes_8016(self):
        self.assertLess(run_sine(self.lib, 8016.0), -30.0)

    def test_real_plugin_leaves_music_alone(self):
        for hz in (440.0, 2000.0, 12000.0):
            self.assertGreater(run_sine(self.lib, hz), -1.0, hz)


HUM_COMB_DLL = VST / "windows" / "HumComb.dll"


@unittest.skipUnless(
    HUM_COMB_DLL.exists() if sys.platform == "win32" else find_compiler(),
    "Windows: no HumComb.dll; elsewhere: no C compiler (gcc, clang or cc) on the PATH",
)
class RealHumComb(unittest.TestCase):
    """Runs audio through the real HumComb: on Windows the committed DLL, elsewhere a fresh build of
    hum_comb_vst.c."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = None
        if sys.platform == "win32":
            cls.lib = ctypes.CDLL(str(HUM_COMB_DLL))
            return
        cls.tmp = tempfile.TemporaryDirectory()
        so = pathlib.Path(cls.tmp.name) / "HumComb.so"
        subprocess.run(
            [
                find_compiler(),
                "-O2",
                "-fPIC",
                "-shared",
                "-o",
                str(so),
                str(VST / "hum_comb_vst.c"),
                "-lm",
            ],
            check=True,
        )
        cls.lib = ctypes.CDLL(str(so))

    @classmethod
    def tearDownClass(cls):
        if cls.tmp:
            cls.tmp.cleanup()

    def test_real_plugin_removes_the_buzz(self):
        for hz in (300.0, 420.0, 900.0, 2340.0):
            with self.subTest(hz=hz):
                self.assertLess(run_sine(self.lib, hz, frames=96000), -30.0)

    def test_real_plugin_leaves_music_alone(self):
        for hz in (240.0, 360.0, 1000.0, 2500.0):
            with self.subTest(hz=hz):
                self.assertGreater(run_sine(self.lib, hz), -0.5)


if __name__ == "__main__":
    unittest.main()
