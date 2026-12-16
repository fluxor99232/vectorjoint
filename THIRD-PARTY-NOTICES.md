# Third-party software

VectorJoint itself is under the MIT license ([LICENSE](LICENSE)). The packaged app
(the macOS, Windows and Linux downloads) also contains the software below, each
under its own license. Their license texts are in the app's `licenses` folder:

* macOS: `VectorJoint.app/Contents/Resources/licenses`
* Windows: `_internal\licenses` in the program folder (installed for you alone:
  `%LOCALAPPDATA%\Programs\VectorJoint\_internal\licenses`)
* Linux: `_internal/licenses` in the AppImage or the `.tar.gz`

| Software | License | Source |
|---|---|---|
| [Qt](https://www.qt.io) 6 and [Qt for Python](https://doc.qt.io/qtforpython-6/) (PySide6, Shiboken6) | GNU LGPL v3 | https://code.qt.io, https://download.qt.io/official_releases/QtForPython/ |
| [Open CASCADE Technology](https://dev.opencascade.org) 8 | GNU LGPL v2.1 with the Open CASCADE exception | https://github.com/Open-Cascade-SAS/OCCT |
| [OCP](https://github.com/CadQuery/OCP) (Python bindings of Open CASCADE, `cadquery-ocp`) | Apache 2.0 | https://github.com/CadQuery/OCP |
| [VTK](https://vtk.org) (needed by OCP) | BSD 3-clause | https://gitlab.kitware.com/vtk/vtk |
| Libraries the OCP package bundles: FreeImage, FreeType, fontconfig, libpng, libjpeg, libtiff, libwebp, OpenJPEG, JasPer, LibRaw, JPEG XR, Little CMS, OpenEXR/IlmBase, fmt, bzip2, xz/liblzma, libuuid, GNU OpenMP runtime | their own open-source licenses (FreeImage Public License, FreeType License, LGPL v2.1 for LibRaw, GPL v3 with the GCC runtime exception for libgomp, and permissive licenses for the rest) | https://github.com/CadQuery/ocp-build-system, https://conda-forge.org |
| [ezdxf](https://ezdxf.mozman.at) | MIT | https://github.com/mozman/ezdxf |
| [NumPy](https://numpy.org) | BSD 3-clause (and bundled parts under BSD, MIT, zlib) | https://github.com/numpy/numpy |
| pyparsing, fontTools, typing_extensions (needed by ezdxf) | MIT / Python Software Foundation | https://pypi.org |
| [Python](https://www.python.org) | Python Software Foundation License | https://www.python.org |
| [PyInstaller](https://pyinstaller.org) bootloader | GPL v2 with the PyInstaller bootloader exception | https://github.com/pyinstaller/pyinstaller |

**LGPL libraries (Qt, Open CASCADE).** They are included unchanged, as separate
shared libraries, so you can replace them with your own builds of the same
versions. Their source code is at the addresses above; on request we provide the
exact versions used for a download.
