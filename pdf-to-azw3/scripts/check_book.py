# Run with: calibre-debug check_book.py book.epub
# Prints one JSON line: calibre's book-checker findings (level 2 = warning, 3+ = error).
import json
import sys

from calibre.ebooks.oeb.polish.check.main import run_checks
from calibre.ebooks.oeb.polish.container import get_container

container = get_container(sys.argv[1], tweak_mode=True)
items = [{'level': int(e.level), 'type': type(e).__name__, 'name': str(getattr(e, 'name', '')),
          'msg': str(e.msg)} for e in run_checks(container)]
print(json.dumps({'items': items}))
