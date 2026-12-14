# PyInstaller spec for Tabsmith. Build with packaging/build_mac.sh (macOS) or
#   pyinstaller --noconfirm packaging/Tabsmith.spec
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from tabsmith import __version__  # noqa: E402

hidden = collect_submodules("OCP") + collect_submodules("tabsmith") + collect_submodules("ezdxf")

# Qt modules we never use: keeps the bundle a lot smaller
EXCLUDES = [
    "tkinter", "matplotlib", "IPython", "pytest",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.Qt3DCore", "PySide6.QtMultimedia",
    "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtBluetooth",
    "PySide6.QtNetworkAuth", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner",
]

a = Analysis(
    [os.path.join(ROOT, "packaging", "tabsmith_app.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(os.path.join(ROOT, "examples", "*.step"), "examples")],
    hiddenimports=hidden,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Tabsmith",
    console=False,
    argv_emulation=False,
    target_arch=os.environ.get("TABSMITH_ARCH") or None,
    codesign_identity=os.environ.get("TABSMITH_SIGN_ID") or None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Tabsmith")

if sys.platform == "darwin":
    icon = os.path.join(ROOT, "packaging", "Tabsmith.icns")
    app = BUNDLE(
        coll,
        name="Tabsmith.app",
        icon=icon if os.path.exists(icon) else None,
        bundle_identifier="app.tabsmith.Tabsmith",
        version=__version__,
        info_plist={
            "CFBundleName": "Tabsmith",
            "CFBundleDisplayName": "Tabsmith",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,   # follow dark mode
            "LSApplicationCategoryType": "public.app-category.graphics-design",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "Tabsmith Project",
                "CFBundleTypeRole": "Editor",
                "LSHandlerRank": "Owner",
                "LSItemContentTypes": ["app.tabsmith.project"],
                "CFBundleTypeExtensions": ["tabsmith"],
            }, {
                "CFBundleTypeName": "STEP 3D Model",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["org.iso.step", "public.data"],
                "CFBundleTypeExtensions": ["step", "stp", "STEP", "STP"],
            }],
            "UTExportedTypeDeclarations": [{
                "UTTypeIdentifier": "app.tabsmith.project",
                "UTTypeDescription": "Tabsmith Project",
                "UTTypeConformsTo": ["public.json", "public.data"],
                "UTTypeTagSpecification": {"public.filename-extension": ["tabsmith"]},
            }],
            "UTImportedTypeDeclarations": [{
                "UTTypeIdentifier": "org.iso.step",
                "UTTypeDescription": "STEP 3D Model",
                "UTTypeConformsTo": ["public.data", "public.3d-content"],
                "UTTypeTagSpecification": {"public.filename-extension": ["step", "stp"]},
            }],
        },
    )
