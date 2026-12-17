# Packages Datum into one folder: pyinstaller packaging/datum.spec
import os
import shutil
import subprocess
import sys

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

a = Analysis(
    ["start.py"],
    pathex=[SPECPATH + "/.."],
    # OpenCascade's modules all live inside one big file, so they have to be named.
    hiddenimports=collect_submodules("OCP") + ["datum.selftest"],
    binaries=collect_dynamic_libs("lib3mf"),
    datas=[("../datum/icon.png", "datum")] + collect_data_files("build123d") + copy_metadata("build123d"),
    excludes=["tkinter", "matplotlib", "jedi", "pytest"],
)
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    exclude_binaries=True,
    name="Datum",
    console=False,
    icon=os.path.join(SPECPATH, "datum.ico"),
)
COLLECT(exe, a.binaries, a.datas, name="Datum")

# The licences go next to the program, where people can find them.
folder = os.path.join(DISTPATH, "Datum")
shutil.copy(os.path.join(SPECPATH, "..", "LICENSE"), os.path.join(folder, "LICENSE.txt"))
subprocess.run(
    [
        sys.executable,
        os.path.join(SPECPATH, "notices.py"),
        os.path.join(folder, "THIRD-PARTY-LICENSES.txt"),
    ],
    check=True,
)
