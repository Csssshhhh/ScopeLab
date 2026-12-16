"""Build, smoke-test and archive a Windows x64 folder distribution."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path

from reports import VERSION


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    base = Path("dist")
    folder = base / "ScopeLab"
    if folder.exists():
        raise SystemExit(
            "dist/ScopeLab already exists. Preserve or rename it before building again."
        )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--name",
            "ScopeLab",
            "--windowed",
            "--onedir",
            "--noupx",
            "--icon",
            "docs/ScopeLab.ico",
            "--collect-data",
            "docx",
            "--exclude-module",
            "matplotlib",
            "--exclude-module",
            "tkinter",
            "--exclude-module",
            "IPython",
            "app.py",
        ],
        check=True,
    )
    dest = folder / "notices"
    shutil.copytree("notices", dest)
    shutil.copy2("LICENSE", folder)
    shutil.copy2("docs/QuickStart.txt", folder)
    shutil.copy2("example/demo.csv", folder)
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", dest / "Python.txt")
    for dep in (
        "numpy",
        "scipy",
        "pyinstaller",
        "python-docx",
        "lxml",
        "typing_extensions",
        "openpyxl",
        "et_xmlfile",
        "packaging",
    ):
        pkg = distribution(dep)
        for i, f in enumerate(pkg.files):
            if (
                "license" in f.name.lower()
                or "copying" in f.name.lower()
                or f.name == "NOTICE"
            ) and f.suffix not in (".py", ".pyc"):
                shutil.copy2(
                    f.locate(),
                    dest
                    / (dep + "-" + pkg.version + "-" + str(i) + "-" + f.name + ".txt"),
                )
    check = (base / "smoke").absolute()
    subprocess.run(
        [str((folder / "ScopeLab.exe").absolute()), "--smoke-test", str(check)],
        cwd=folder,
        check=True,
        timeout=120,
    )
    data = json.loads((check / "export/measurements.json").read_text(encoding="utf8"))
    assert len(data) == 2 and abs(data[0]["values"]["peak"] - 1000) < 1e-5
    for ext in ("pdf", "docx", "png", "svg"):
        assert (check / "export" / ("ScopeLab." + ext)).stat().st_size > 1000
    filename = base / f"ScopeLab-v{VERSION}-windows-x64.zip"
    with zipfile.ZipFile(filename, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in folder.rglob("*"):
            if f.is_file():
                z.write(f, f.relative_to(base))
    with zipfile.ZipFile(filename) as z:
        assert z.testzip() is None
    digest = hashlib.sha256(filename.read_bytes()).hexdigest()
    (base / "SHA256SUMS.txt").write_text(
        digest + "  " + filename.name + "\n", encoding="ascii"
    )
    print(filename, digest)


if __name__ == "__main__":
    main()
