# -*- mode: python ; coding: utf-8 -*-
"""Run on Windows: python -m PyInstaller --clean --noconfirm PriceWise.spec."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

if sys.platform != "win32":
    raise SystemExit("Build PriceWise.exe on Windows or use the Windows GitHub Actions workflow.")

project_root = Path(SPECPATH)
package_root = project_root / "pricewise"
datas = [
    (str(package_root / "templates"), "pricewise/templates"),
    (str(package_root / "static"), "pricewise/static"),
]
datas += collect_data_files("certifi")
datas += collect_data_files("babel")
datas += copy_metadata("APScheduler")
hiddenimports = collect_submodules("apscheduler") + [
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.pysqlite",
    "authlib.integrations.flask_client",
]

analysis = Analysis(
    [str(project_root / "launcher.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "playwright", "pypdf", "IPython"],
    noarchive=False,
)
python_archive = PYZ(analysis.pure)
executable = EXE(
    python_archive,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="PriceWise",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    icon=str(package_root / "static" / "favicon.ico"),
)
