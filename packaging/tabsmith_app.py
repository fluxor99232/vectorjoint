"""Entry point of the bundled app.

  Tabsmith.app                         -> the app
  Tabsmith.app/Contents/MacOS/Tabsmith cli design.step [--watch ...]
                                       -> the command line tool
"""
import sys

if len(sys.argv) > 1 and sys.argv[1] == "cli":
    from tabsmith.cli import main
    sys.exit(main(sys.argv[2:]))

from tabsmith.app.main import main

sys.exit(main())
