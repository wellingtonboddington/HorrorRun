"""PlatformIO pre-build script (also runnable by hand): embeds ../dashboard/index.html
into src/dashboard_html.h so the ESP32 serves the same page as the simulator."""
import os

try:
    Import("env")  # noqa: F821  (PlatformIO)
    HERE = env.subst("$PROJECT_DIR")  # noqa: F821
except NameError:
    HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

src = os.path.join(HERE, "..", "dashboard", "index.html")
dst = os.path.join(HERE, "src", "dashboard_html.h")
with open(src, "rb") as f:
    html = f.read()
out = ["// Generated from dashboard/index.html by tools/embed_dashboard.py - do not edit.",
       "#pragma once", "static const char DASHBOARD_HTML[] PROGMEM = R\"SSHTML(", html.decode("utf-8"), ")SSHTML\";", ""]
with open(dst, "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("embedded dashboard ->", dst)
