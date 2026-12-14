import sys

if len(sys.argv) > 1 and not sys.argv[1].startswith("-psn"):
    from .cli import main
else:
    from .app.main import main
sys.exit(main())
