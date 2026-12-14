# PyInstaller spec for DecaLove desktop: one folder, one binary for both processes.
# The window runs ``DecaLove``; it starts the engine sidecar as ``DecaLove --engine``.
# Build from the repository root:  pyinstaller packaging/decalove.spec --noconfirm
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "desktop" / "__init__.py").read_text()).group(1)
sys.path[:0] = [str(ROOT), str(ROOT / "api")]

hidden = (collect_submodules("engine") + collect_submodules("desktop") + collect_submodules("shared")
          + collect_submodules("app.agents") + collect_submodules("app.content") + collect_submodules("app.llm")
          + ["keyring.backends.macOS", "keyring.backends.Windows", "keyring.backends.SecretService",
             "keyring.backends.kwallet", "keyring.backends.chainer", "keyring.backends.fail"])
hidden = [name for name in hidden if ".tests" not in name]

excludes = [
    "tkinter", "torch", "torchvision", "diffusers", "transformers", "accelerate", "safetensors",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtPdf",
    "PySide6.Qt3DCore", "PySide6.QtQuick3D", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtGraphs", "PySide6.QtLocation", "PySide6.QtBluetooth", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "pytest", "_pytest",
]

icon = None
if sys.platform == "win32" and (ROOT / "game" / "windows_icon.ico").exists():
    icon = str(ROOT / "game" / "windows_icon.ico")

a = Analysis(
    [str(ROOT / "desktop" / "__main__.py")],
    pathex=[str(ROOT), str(ROOT / "api")],
    binaries=[],
    # locales/ is read at run time by shared.i18n (sys._MEIPASS/locales when frozen).
    datas=[(str(ROOT / "locales"), "locales")]
    + ([(str(ROOT / "LICENSE"), ".")] if (ROOT / "LICENSE").exists() else []),
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="DecaLove",
    console=False,  # no terminal window; the engine's stdio is a pipe from the window
    icon=icon,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="DecaLove", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="DecaLove.app",
        bundle_identifier="app.decalove.desktop",
        info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": VERSION,
                    "LSApplicationCategoryType": "public.app-category.games"},
    )
