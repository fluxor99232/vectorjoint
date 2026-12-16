"""``python -m vectorjoint design.step`` runs the command line tool,
``python -m vectorjoint`` with no arguments opens the app."""
import sys

args = [a for a in sys.argv[1:] if not a.startswith("-psn")]
if args:
    from .cli import main
    sys.exit(main(args))
from .app.main import main
sys.exit(main())
