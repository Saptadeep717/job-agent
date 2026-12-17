"""One name per technology: different spellings of the same stack are merged for display and
scoring ("nodejs" and "node.js" are one stack, "golang" and "go" are one stack).

Detection still searches for every spelling listed in the profile; only the recorded tag is merged.
"""

# spelling -> canonical name (lower-case). Add entries here when a profile lists two spellings.
STACK_ALIASES: dict[str, str] = {
    "nodejs": "node.js",
    "node": "node.js",
    "golang": "go",
    "reactjs": "react",
    "react.js": "react",
    "nextjs": "next.js",
    "vuejs": "vue",
    "vue.js": "vue",
    "expressjs": "express",
    "express.js": "express",
    "postgres": "postgresql",
    "k8s": "kubernetes",
    "ts": "typescript",
    "js": "javascript",
    "py": "python",
    "sklearn": "scikit-learn",
}


def canonical_stack(name: str) -> str:
    key = name.strip().lower()
    return STACK_ALIASES.get(key, key)


def canonical_stacks(names: list[str] | set[str]) -> list[str]:
    """Merged, de-duplicated and sorted."""
    return sorted({canonical_stack(n) for n in names})
