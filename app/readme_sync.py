import re
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import Project

README_PATH = Path(__file__).resolve().parent.parent / "README.md"


def parse_readme(text: str) -> dict:
    slug = None
    stack = None
    description = None

    for line in text.splitlines():
        m = re.match(r"^\*\*Slug:\*\*\s*(.+)$", line.strip())
        if m:
            slug = m.group(1).strip()
            continue
        m = re.match(r"^\*\*Stack:\*\*\s*(.+)$", line.strip())
        if m:
            stack = m.group(1).strip()

    lines = text.splitlines()
    i = 0
    while i < len(lines) and not lines[i].startswith("# "):
        i += 1
    i += 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    buf = []
    while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "**", "-", "*", "```")):
        buf.append(lines[i].strip())
        i += 1
    if buf:
        description = " ".join(buf)

    return {"slug": slug, "stack": stack, "description": description}


def sync_from_readme(db: Session, path: Path = README_PATH) -> None:
    if not path.exists():
        return
    meta = parse_readme(path.read_text(encoding="utf-8"))
    slug = meta.get("slug")
    if not slug:
        return
    project = db.query(Project).filter(Project.name == slug).one_or_none()
    if project is None:
        return
    changed = False
    if meta.get("stack") and project.stack != meta["stack"]:
        project.stack = meta["stack"]
        changed = True
    if meta.get("description") and project.description != meta["description"]:
        project.description = meta["description"]
        changed = True
    if changed:
        db.commit()
