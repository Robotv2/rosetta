import re


class UniqueIds:
    """Turn free names like 'KPI 1' into unique identifiers usable as slot ids or roles."""

    def __init__(self) -> None:
        self._taken: set[str] = set()

    def new(self, name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "block"
        if not base[0].isalpha():
            base = f"block_{base}"
        candidate, number = base, 2
        while candidate in self._taken:
            candidate, number = f"{base}_{number}", number + 1
        self._taken.add(candidate)
        return candidate
