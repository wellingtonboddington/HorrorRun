"""The firmware must compile against the shared core.  The real ESP32 build needs
PlatformIO; here we syntax-check main.cpp with host stubs of the Arduino API."""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.skipif(not shutil.which("g++"), reason="no g++")
@pytest.mark.parametrize("wokwi", [False, True])
def test_firmware_syntax(wokwi):
    fw = os.path.join(ROOT, "firmware")
    subprocess.check_call(["python3", "tools/embed_dashboard.py"], cwd=fw)
    subprocess.check_call(["python3", "tools/gen_core_params.py"], cwd=fw)
    cmd = ["g++", "-std=c++17", "-fsyntax-only", "-Wall", "-Werror=return-type", "-I", "../tests/firmware_stub", "-I",
           "../core_c", "-I", "src", "src/main.cpp", "src/slotcore_unity.cpp"] + (["-DWOKWI=1"] if wokwi else [])
    r = subprocess.run(cmd, cwd=fw, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_core_params_header_matches_config():
    from core.settings import core_section
    c = core_section()
    h = open(os.path.join(ROOT, "firmware", "src", "core_params.h")).read()
    for k in ("window_s", "stable_s", "after_s", "var_k", "shift_h"):
        m = re.search(r"/\* %s \*/ ([0-9.]+)" % k, h)
        assert m and float(m.group(1)) == float(c[k]), k


def test_pins_are_safe_for_wroom32():
    h = open(os.path.join(ROOT, "firmware", "src", "config.h")).read()
    dt = [int(x) for x in re.search(r"PIN_DT\[N_SLOTS\] = \{([^}]*)\}", h).group(1).split(",")]
    sck = [int(x) for x in re.search(r"PIN_SCK\[N_SLOTS\] = \{([^}]*)\}", h).group(1).split(",")]
    assert dt == [16, 18, 25, 32] and sck == [17, 19, 26, 33]
    for p in dt + sck:
        assert p not in (0, 2, 5, 12, 15) and not 6 <= p <= 11
