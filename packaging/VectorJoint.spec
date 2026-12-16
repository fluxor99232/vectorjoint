# PyInstaller spec for VectorJoint, on macOS, Windows and Linux. Build with
#   packaging/build_mac.sh, packaging/build_windows.ps1 or packaging/build_linux.sh
# (or: pyinstaller --noconfirm packaging/VectorJoint.spec)
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from vectorjoint import __version__  # noqa: E402

hidden = collect_submodules("OCP") + collect_submodules("vectorjoint") + collect_submodules("ezdxf")

# Qt modules we never use: keeps the bundle a lot smaller
EXCLUDES = [
    "tkinter", "matplotlib", "IPython", "pytest",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.Qt3DCore", "PySide6.QtMultimedia",
    "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtBluetooth",
    "PySide6.QtNetworkAuth", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner",
]

def bundled_distributions():
    """The packages in requirements.txt and everything they need (not the build tools)."""
    import re
    from importlib.metadata import PackageNotFoundError, distribution
    norm = lambda n: re.sub(r"[-_.]+", "-", n).lower()
    todo = [re.split(r"[<>=!~;\[ ]", line.strip())[0] for line in open(os.path.join(ROOT, "requirements.txt"))
            if line.strip() and not line.startswith("#")]
    seen = {}
    while todo:
        name = norm(todo.pop())
        if name in seen:
            continue
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue
        seen[name] = dist
        for req in dist.requires or []:
            if "extra ==" not in req:
                todo.append(re.split(r"[<>=!~;\[ (]", req.strip())[0])
    return seen


def license_datas():
    """LICENSE, THIRD-PARTY-NOTICES.md and the license files of every bundled package, into the
    app's `licenses` folder (the LGPL libraries' terms ask for their texts to come along)."""
    out = [(os.path.join(ROOT, "LICENSE"), "licenses"),
           (os.path.join(ROOT, "THIRD-PARTY-NOTICES.md"), "licenses"),
           (os.path.join(ROOT, "packaging", "licenses", "*.txt"), "licenses")]
    for name, dist in bundled_distributions().items():
        for f in dist.files or []:
            path = str(f).replace("\\", "/")
            if os.path.basename(path).upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")) \
                    or "/licenses/" in "/" + path:
                src = str(dist.locate_file(f))
                if os.path.isfile(src):
                    rel = os.path.dirname(path.split("licenses/", 1)[1]) if "licenses/" in path else ""
                    out.append((src, os.path.join("licenses", name, rel)))
    return out


a = Analysis(
    [os.path.join(ROOT, "packaging", "vectorjoint_app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(os.path.join(ROOT, "examples", "*.step"), "examples"),
           (os.path.join(ROOT, "vectorjoint", "app", "resources", "*.png"), os.path.join("vectorjoint", "app", "resources"))]
          + license_datas(),
    hiddenimports=hidden,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)

WINDOWS = sys.platform == "win32"
win_icon = None
if WINDOWS:
    # the designer's icon, every Windows size, made from the macOS iconset
    from PIL import Image
    win_icon = os.path.join(ROOT, "build", "VectorJoint.ico")
    os.makedirs(os.path.dirname(win_icon), exist_ok=True)
    Image.open(os.path.join(ROOT, "packaging", "AppIcon.iconset", "icon_256x256.png")).save(
        win_icon, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VectorJoint",
    console=False,
    argv_emulation=False,
    icon=win_icon,
    target_arch=os.environ.get("VECTORJOINT_ARCH") or None,
    codesign_identity=os.environ.get("VECTORJOINT_SIGN_ID") or None,
)
programs = [exe]
if WINDOWS:
    # a console twin for the command line (see vectorjoint_app.py), sharing every library
    programs.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="vectorjoint-cli",
                        console=True, icon=win_icon))
coll = COLLECT(*programs, a.binaries, a.datas, strip=False, upx=False, name="VectorJoint")

if sys.platform == "darwin":
    icon = os.path.join(ROOT, "packaging", "VectorJoint.icns")
    app = BUNDLE(
        coll,
        name="VectorJoint.app",
        icon=icon if os.path.exists(icon) else None,
        bundle_identifier="app.vectorjoint.VectorJoint",
        version=__version__,
        info_plist={
            "CFBundleName": "VectorJoint",
            "CFBundleDisplayName": "VectorJoint",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,   # follow dark mode
            "LSApplicationCategoryType": "public.app-category.graphics-design",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "VectorJoint Project",
                "CFBundleTypeRole": "Editor",
                "LSHandlerRank": "Owner",
                "LSItemContentTypes": ["app.vectorjoint.project"],
                "CFBundleTypeExtensions": ["vectorjoint"],
            }, {
                "CFBundleTypeName": "STEP 3D Model",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["org.iso.step", "public.data"],
                "CFBundleTypeExtensions": ["step", "stp", "STEP", "STP"],
            }],
            "UTExportedTypeDeclarations": [{
                "UTTypeIdentifier": "app.vectorjoint.project",
                "UTTypeDescription": "VectorJoint Project",
                "UTTypeConformsTo": ["public.json", "public.data"],
                "UTTypeTagSpecification": {"public.filename-extension": ["vectorjoint"]},
            }],
            "UTImportedTypeDeclarations": [{
                "UTTypeIdentifier": "org.iso.step",
                "UTTypeDescription": "STEP 3D Model",
                "UTTypeConformsTo": ["public.data", "public.3d-content"],
                "UTTypeTagSpecification": {"public.filename-extension": ["step", "stp"]},
            }],
        },
    )
