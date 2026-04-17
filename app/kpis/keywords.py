"""Keyword → category inference table.

Evaluation is TOP-TO-BOTTOM, first match wins. Declared order is part of the
contract — reordering requires re-running the migration and re-verifying tests.
Follow the order from the user spec verbatim:

    backend → frontend → testing → debug → docs → devops → refactor → meetings

Rationale: domain nouns (backend/frontend) precede action verbs (debug/refactor)
so "refactor the api client" classifies as backend (via 'api') rather than
refactor. This is a deliberate bias toward stable domain labels.
"""

from __future__ import annotations

# (category, keyword_tuple) — order significant, first-match-wins.
KEYWORD_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("backend",  ("api", "endpoint", "model", "db", "sql")),
    ("frontend", ("ui", "css", "component", "template")),
    ("testing",  ("test", "pytest", "coverage")),
    ("debug",    ("bug", "fix", "error")),
    # "doc" bare was dropped: substring-collides with "docker" (devops).
    # Kept "docs" and "documentation" which do NOT collide.
    ("docs",     ("readme", "docs", "documentation")),
    ("devops",   ("deploy", "docker", "ci")),
    ("refactor", ("refactor", "cleanup")),
    ("meetings", ("meeting", "call", "sync")),
]


def infer_category(text: str | None) -> str:
    """Return the first category whose keyword appears in lowercased `text`.

    Returns 'other' on empty/None input or when no keyword matches. Matching is
    case-insensitive substring; word-boundary is intentionally NOT enforced so
    "fixtures" matches "fix" — crude but predictable at migration time.
    """
    if not text:
        return "other"
    lowered = text.lower()
    for category, keywords in KEYWORD_RULES:
        for kw in keywords:
            if kw in lowered:
                return category
    return "other"
