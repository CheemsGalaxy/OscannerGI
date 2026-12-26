# Used by build.bat. Both forms ask for administrator rights, like the game.
# Default: one portable file. With ONEDIR=1: a folder for the installer, which starts faster.
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

UNUSED = ("opencv_videoio", "_avif", "_webp", "_imagingft", os.path.join("_tcl_data", "tzdata"),
          os.path.join("_tcl_data", "msgs"), os.path.join("_tk_data", "msgs"),
          os.path.join("_tk_data", "images"))

a = Analysis(
    ["launch.py"],
    datas=[("oscanner/data", "oscanner/data"), ("licenses", "licenses"), ("LICENSE", "."),
           *collect_data_files("rapidocr_onnxruntime")],
    hiddenimports=[*collect_submodules("oscanner"), *collect_submodules("rapidocr_onnxruntime"),
                   "mss.windows"],
    excludes=["pytest", "_pytest", "xdist", "matplotlib", "IPython", "setuptools", "pip"],
)
a.binaries = [f for f in a.binaries if not any(name in f[0] for name in UNUSED)]
a.datas = [f for f in a.datas if not any(name in f[0] for name in UNUSED)]
options = dict(name="Oscanner", console=False, uac_admin=True, upx=False)
if os.environ.get("ONEDIR"):
    exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, **options)
    COLLECT(exe, a.binaries, a.datas, name="Oscanner", upx=False)
else:
    exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, **options)
