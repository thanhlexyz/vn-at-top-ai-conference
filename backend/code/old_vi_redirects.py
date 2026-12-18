import html
import shutil
import sys
from pathlib import Path

public = Path(sys.argv[1])
base = sys.argv[2].rstrip("/") + "/"
made = 0
for page in (public / "vi").rglob("index.html"):
    rel = page.parent.relative_to(public / "vi")
    old = public / rel / "index.html"
    if str(rel) == "." or old.exists():
        continue
    url = html.escape(f"{base}vi/{rel.as_posix()}/")
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(f'<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>{url}</title>'
                   f'<link rel="canonical" href="{url}"><meta name="robots" content="noindex">'
                   f'<meta http-equiv="refresh" content="0; url={url}"></head><body><a href="{url}">{url}</a></body></html>\n',
                   encoding="utf-8")
    made += 1
if (public / "en" / "llms.txt").exists():
    shutil.copy(public / "en" / "llms.txt", public / "llms.txt")
print(f"{made} redirects from old Vietnamese addresses", file=sys.stderr)
