"""Collect the licence texts of everything the packaged app ships into one file.

Usage: python packaging/make_notices.py build/THIRD_PARTY_LICENSES.txt
Run it in the environment used by PyInstaller, so the versions match the bundle.
"""
import re
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
# What the app imports; their dependencies are followed from here.
ROOTS = ["PySide6", "faster-whisper", "sounddevice", "numpy", "pynput", "nvidia-cublas-cu12", "nvidia-cudnn-cu12"]
NOT_SHIPPED = {"av"}  # replaced by runtime_no_av.py
QT = ("pyside6", "shiboken6")

MIT = """Permission is hereby granted, free of charge, to any person obtaining a copy of this software
and associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute,
sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""

PREAMBLE = """AVISO / NOTICE

Este programa inclui componentes de terceiros, cada um sob a própria licença, reproduzida abaixo.
O programa é fornecido "como está", sem garantias.
As bibliotecas da NVIDIA (CUDA, cuBLAS, cuDNN) pertencem à NVIDIA Corporation e só podem ser usadas
como parte deste programa: não é permitido redistribuí-las separadamente, modificá-las nem fazer
engenharia reversa nelas.

This program includes third-party components, each under its own licence, reproduced below.
It is provided "as is", without warranty.
The NVIDIA libraries (CUDA, cuBLAS, cuDNN) belong to NVIDIA Corporation and may only be used as part
of this program: you may not redistribute them separately, modify them or reverse engineer them.

Qt, PySide6 and pynput are used under the GNU LGPL version 3. You may replace them with your own
builds. Their source code is available at https://download.qt.io/official_releases/ (Qt and PySide6)
and https://pypi.org/project/pynput/ (pynput). Qt's own third-party notices:
https://doc.qt.io/qt-6/licenses-used-in-qt.html"""


def shipped_distributions():
    todo, found = list(ROOTS), {}
    while todo:
        name = canonicalize_name(todo.pop())
        if name in found or name in NOT_SHIPPED:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            if name in {canonicalize_name(root) for root in ROOTS}:
                raise  # building without it would silently drop its notice
            continue  # an optional or other-platform dependency
        found[name] = dist
        for line in dist.requires or []:
            requirement = Requirement(line)
            if not requirement.marker or requirement.marker.evaluate({"extra": ""}):
                todo.append(requirement.name)
    return dict(sorted(found.items()))


def licence_texts(dist):
    pattern = re.compile(r"(licen[cs]e|copying|notice)[^/]*$", re.I)
    for file in dist.files or []:
        name = str(file)
        if pattern.search(name) and not name.endswith((".py", ".pyc", ".pyi", ".qml")) and "Qt-Commercial" not in name:
            yield Path(file.locate()).read_text(encoding="utf-8", errors="replace")


def bundled_text(name):
    return (HERE / "licenses" / name).read_text(encoding="utf-8")


def build_notices() -> str:
    parts = [PREAMBLE]

    def section(title, text):
        parts.append(f"{'=' * 90}\n{title}\n{'=' * 90}\n\n{text.strip()}")

    section("Voice to Text (this program)", (HERE.parent / "LICENSE").read_text(encoding="utf-8"))

    for name, dist in shipped_distributions().items():
        title = f"{dist.metadata['Name']} {dist.version}"
        texts = list(licence_texts(dist))
        if name.startswith(QT):
            texts = ["GNU LGPL version 3; see the GNU licence texts at the end of this file."]
        elif name == "ctranslate2":
            texts = ["MIT License\n\nCopyright (c) 2018- SYSTRAN.\nCopyright (c) 2019- The OpenNMT Authors.\n\n" + MIT]
        elif name == "tokenizers" and not texts:
            texts = ["Apache License 2.0; see the text at the end of this file."]
        if not texts:
            raise SystemExit(f"No licence text for {title}: add it to packaging/make_notices.py")
        section(title, "\n\n".join(texts))

    python_licence = Path(sys.base_prefix, "LICENSE.txt")
    # Missing on some Linux layouts; a Windows release must not lose it silently.
    if python_licence.is_file() or sys.platform == "win32":
        section("Python", python_licence.read_text(encoding="utf-8", errors="replace"))
    section("Silero VAD (voice detection model)", "MIT License\n\nCopyright (c) 2020-present Silero Team\n\n" + MIT)
    section("PortAudio", "Copyright (c) 1999-2006 Ross Bencina and Phil Burk\n\n" + MIT)
    section("Intel OpenMP runtime (libiomp5md.dll)",
            "Copyright (c) Intel Corporation. Intel Simplified Software License (October 2022):\n"
            "https://www.intel.com/content/www/us/en/developer/articles/license/end-user-license-agreement.html\n"
            "Redistribution only in unmodified binary form, keeping this notice; no reverse engineering;\n"
            "Intel's name may not be used to endorse products. Provided without warranty.")
    for label, file in (("GNU LGPL 3", "LGPL-3.0.txt"), ("GNU GPL 3 (referenced by the LGPL)", "GPL-3.0.txt"),
                        ("Apache License 2.0", "Apache-2.0.txt")):
        section(label, bundled_text(file))
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build_notices(), encoding="utf-8-sig")  # the BOM makes Inno Setup read UTF-8
    print(f"Wrote {output}")
