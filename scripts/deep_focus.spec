# PyInstaller build description. Run through scripts/build.ps1.
import os
import sys
from pathlib import Path

# Conda-based interpreters keep libffi and friends outside the default search path.
conda_libraries = Path(sys.base_prefix) / "Library" / "bin"
if conda_libraries.is_dir():
    os.environ["PATH"] = f"{conda_libraries}{os.pathsep}{os.environ['PATH']}"

ROOT = Path(SPECPATH).parent
PACKAGE = ROOT / "src" / "deep_focus"

analysis = Analysis(
    [str(ROOT / "scripts" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(PACKAGE / "rendering" / "shaders"), "deep_focus/rendering/shaders")],
    excludes=[
        "tkinter", "unittest", "pydoc", "test", "ssl", "_ssl", "lzma", "_lzma", "bz2", "_bz2",
        "_hashlib", "sqlite3", "PySide6.QtNetwork", "PySide6.QtQml",
        "PySide6.QtQuick", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPdf",
    ],
)

# Qt pieces pulled in by dependency scanning that the application never loads.
UNUSED = (
    "opengl32sw.dll", "Qt6Quick", "Qt6Qml", "Qt6Network", "Qt6Pdf", "Qt6VirtualKeyboard",
    "Qt6OpenGL", "qtvirtualkeyboard", "translations", "qdirect2d", "qminimal", "qoffscreen",
    "networkinformation", "tls",
)  # fmt: skip
analysis.binaries = [b for b in analysis.binaries if not any(u in b[0] for u in UNUSED)]
analysis.datas = [d for d in analysis.datas if not any(u in d[0] for u in UNUSED)]

executable = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="DeepFocus",
    console=False,
    icon=str(PACKAGE / "resources" / "icons" / "deep_focus.ico"),
    upx=False,
)
COLLECT(executable, analysis.binaries, analysis.datas, name="DeepFocus", upx=False)
