# PyInstaller spec kept aligned with the Windows CI packaging contract.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

repo_root = Path(SPECPATH).resolve().parent.parent
native_root = repo_root / "native" / "bin"
tesseract_root = repo_root / "release" / "tesseract"
third_party_root = repo_root / "third_party"

binaries = []
for dll_name in ("manisha_native.dll", "manisha_policy.dll"):
    dll_path = native_root / dll_name
    if dll_path.is_file():
        binaries.append((str(dll_path), "native"))

datas = []
if tesseract_root.is_dir():
    datas.append((str(tesseract_root), "tesseract"))
if third_party_root.is_dir():
    datas.append((str(third_party_root), "third_party"))

hiddenimports = (\n    collect_submodules("openpyxl")\n    + collect_submodules("cv2")\n    + collect_submodules("uiautomation")\n)
a = Analysis(
    [str(repo_root / "manisha" / "__main__.py")],
    pathex=[str(repo_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="MANISHA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
