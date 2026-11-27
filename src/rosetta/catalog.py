from collections.abc import Iterable
from pathlib import Path
from typing import Self

from rosetta.profiling import TableProfile, profile_table
from rosetta.readers import Table, read_tables


class UnknownTableError(ValueError):
    pass


class TableCatalog:
    def __init__(self, tables: Iterable[Table]) -> None:
        self._tables: dict[str, Table] = {}
        for table in tables:
            if table.name in self._tables:
                raise ValueError(f"Two tables are named '{table.name}'")
            self._tables[table.name] = table

    @classmethod
    def from_paths(cls, paths: Iterable[Path]) -> Self:
        return cls(table for path in paths for table in read_tables(path))

    def __len__(self) -> int:
        return len(self._tables)

    def __contains__(self, name: object) -> bool:
        return name in self._tables

    def names(self) -> list[str]:
        return list(self._tables)

    def get(self, name: str) -> Table:
        try:
            return self._tables[name]
        except KeyError:
            available = ", ".join(self._tables) or "none"
            raise UnknownTableError(
                f"Unknown table '{name}'. Available tables: {available}"
            ) from None

    def profiles(self, sample_rows: int = 5) -> list[TableProfile]:
        return [profile_table(table, sample_rows) for table in self._tables.values()]
