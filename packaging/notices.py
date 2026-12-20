"""Writes the licences of everything packed into Datum to one text file.

    python packaging/notices.py <output file>
"""

import importlib.metadata as metadata
import re
import sys
from pathlib import Path

from packaging.requirements import Requirement

HERE = Path(__file__).parent
START = ["build123d", "PySide6-Essentials", "cadquery-ocp-novtk", "planegcs"]

INTRO = """\
THIRD-PARTY SOFTWARE IN DATUM

Datum itself is under the MIT licence (see LICENSE.txt). It includes the free
software below, which belongs to its own authors.

Qt and PySide6 (windows, menus and buttons)
    Copyright The Qt Company Ltd. and other contributors.
    Used under the GNU Lesser General Public License, version 3.
    Source: https://download.qt.io/official_releases/

Open CASCADE Technology (the exact geometry and the 3D view)
    Copyright Open Cascade SAS.
    GNU Lesser General Public License, version 2.1, with the Open CASCADE
    exception. Source and exception: https://github.com/Open-Cascade-SAS/OCCT

OCP, the Python connection to Open CASCADE
    Apache License 2.0. Source: https://github.com/CadQuery/OCP

planegcs, the sketch solver (keeps a sketch's rules true)
    FreeCAD's PlaneGCS solver, packaged for Python by the planegcs contributors.
    GNU Lesser General Public License, version 2.1 or later.
    Source: https://github.com/spookylukey/planegcs and https://github.com/FreeCAD/FreeCAD
    It's built with Eigen (Mozilla Public License 2.0, https://eigen.tuxfamily.org)
    and Boost (Boost Software License 1.0, https://www.boost.org).

Qt, Open CASCADE and planegcs are separate library files in Datum's _internal
folder. You may replace them with your own compatible versions.

Open CASCADE brings some libraries of its own, including:
    FreeImage (FreeImage Public License, https://freeimage.sourceforge.io)
    FreeType (FreeType License; portions of this software are copyright The
    FreeType Project, https://freetype.org)
    LibRaw (LGPL 2.1 or CDDL 1.0, https://www.libraw.org)
    OpenEXR and Imath (BSD), OpenJPEG (BSD), libjpeg (this software is based
    in part on the work of the Independent JPEG Group), libpng, libtiff,
    libwebp (BSD), Little CMS (MIT), zlib, zstd (BSD), XZ Utils (0BSD)

Python is under the PSF licence: https://docs.python.org/3/license.html
PyInstaller's starter program is under the GPL with an exception that allows
its use in any program: https://pyinstaller.org/en/stable/license.html
"""


def packages() -> dict:
    found = {}

    def add(name):
        dist = metadata.distribution(name)
        if dist.metadata["Name"] in found:
            return
        found[dist.metadata["Name"]] = dist
        for text in dist.requires or []:
            need = Requirement(text)
            if need.marker is None or need.marker.evaluate({"extra": ""}):
                add(need.name)

    for name in START:
        add(name)
    return found


def texts(dist) -> list[str]:
    names = re.compile(r"(^|/)(licen[cs]e|copying|notice)[^/]*$|/licenses/", re.I)
    files = [f for f in dist.files or [] if names.search(f.as_posix())]
    files = [f for f in files if f.suffix not in (".py", ".pyc")]
    return [f.locate().read_text(encoding="utf-8", errors="replace") for f in files]


def main(target) -> None:
    line = "=" * 78
    parts = [INTRO]
    for name, dist in sorted(packages().items(), key=lambda p: p[0].lower()):
        body = "\n\n".join(t.strip() for t in texts(dist))
        if not body:
            # These three are described in the introduction instead.
            if not name.lower().startswith(("pyside6", "shiboken6", "cadquery-ocp")):
                raise SystemExit(f"No licence text found for {name}")
            continue
        parts.append(f"{line}\n{name} {dist.version}\n{line}\n\n{body}\n")
    for path in sorted((HERE / "licenses").glob("*.txt")):
        parts.append(f"{line}\n{path.stem}\n{line}\n\n{path.read_text(encoding='utf-8')}")
    Path(target).write_text("\n\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
