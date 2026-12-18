"""One entry point for Windows, macOS and Linux.

    python run.py dashboard     live simulated shelf in your browser (no compiler needed)
    python run.py viewer        open the offline replay of a simulated day
    python run.py test          run the test suite
    python run.py quick         100-run Monte Carlo + figures + report (~5 min)
    python run.py reproduce     everything: tests, scenarios, 1,000-run Monte Carlo, figures, report, viewer
    python run.py report        rebuild results/REPORT.md from the stored results
    python run.py camera        camera vs weight vs both, 100 days (add --full for 1,000)
    python run.py multiday      5 days in a row from one calibration: weight, camera, both + expiry dates
                                (40 shelves; add --full for 200)
"""
import os
import subprocess
import sys
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(*args):
    print(">", " ".join(args), flush=True)
    subprocess.check_call([PY, *args], cwd=HERE)


def has_compiler():
    try:
        from core import cbinding  # noqa: F401
        sys.path.insert(0, HERE)
        cbinding.build()
        return True
    except Exception as e:  # no g++/clang++: the C++ core cannot be built
        print("NOTE: C++ core not available (" + str(e) + ").\n"
              "      The dashboard and viewer still work. Monte Carlo needs g++ or clang++ (see README).")
        return False


def main():
    sys.path.insert(0, HERE)
    os.chdir(HERE)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "dashboard":
        run("-m", "dashboard.server", *sys.argv[2:])
    elif cmd == "viewer":
        p = os.path.join(HERE, "viewer", "sim_viewer.html")
        if not os.path.exists(p):
            run("-m", "experiments.make_viewer")
        webbrowser.open("file://" + p)
        print("Opened", p)
    elif cmd == "test":
        run("-m", "pytest", "-q")
    elif cmd == "camera":
        if not has_compiler():
            sys.exit(1)
        run("-m", "experiments.camera_study", *([] if "--full" in sys.argv else ["--quick"]))
        run("-m", "experiments.figures")
        run("-m", "experiments.make_report")
    elif cmd == "multiday":
        if not has_compiler():
            sys.exit(1)
        run("-m", "experiments.multiday", *([] if "--full" in sys.argv else ["--quick"]))
        run("-m", "experiments.figures")
        run("-m", "experiments.make_report")
    elif cmd == "report":
        run("-m", "experiments.figures")
        run("-m", "experiments.make_report")
    elif cmd in ("quick", "reproduce"):
        if not has_compiler():
            sys.exit(1)
        run("-m", "pytest", "-q")
        if cmd == "reproduce":
            run("-m", "experiments.run_scenarios", "10")
            run("-m", "experiments.run_all")
            run("-m", "experiments.camera_study")
            run("-m", "experiments.multiday")
        else:
            run("-m", "experiments.run_all", "--quick")
            run("-m", "experiments.camera_study", "--quick")
            run("-m", "experiments.multiday", "--quick")
        run("-m", "experiments.figures")
        run("-m", "experiments.make_report")
        if cmd == "reproduce":
            run("-m", "experiments.make_viewer")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
