"""Entry point of the packaged app.

  VectorJoint (.app on macOS, .exe on Windows, AppImage on Linux)   -> the app
  VectorJoint cli design.step [--watch ...]                         -> the command line tool
  vectorjoint-cli.exe design.step [...]   (Windows: a console program next to VectorJoint.exe,
                                           since a windowed .exe can't print to the console)
"""
import os
import sys

if os.path.basename(sys.executable).lower().startswith("vectorjoint-cli"):
    from vectorjoint.cli import main
    sys.exit(main(sys.argv[1:]))

if len(sys.argv) > 1 and sys.argv[1] == "cli":
    from vectorjoint.cli import main
    sys.exit(main(sys.argv[2:]))

from vectorjoint.app.main import main

sys.exit(main())
