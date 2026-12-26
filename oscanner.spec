# Build with build.bat. Makes one file, Oscanner.exe, that asks for administrator rights like the game.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

a = Analysis(
    ["launch.py"],
    datas=[("oscanner/data", "oscanner/data"), ("licenses", "licenses"),
           *collect_data_files("rapidocr_onnxruntime")],
    hiddenimports=[*collect_submodules("oscanner"), *collect_submodules("rapidocr_onnxruntime"),
                   "mss.windows"],
    excludes=["pytest", "_pytest", "xdist", "matplotlib", "IPython", "setuptools", "pip"],
)
a.binaries = [b for b in a.binaries if "opencv_videoio" not in b[0]]  # video files are never read
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, name="Oscanner", console=False,
          uac_admin=True, upx=False)
