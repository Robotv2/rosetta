import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from rosetta.contracts import (
    BoundInputs,
    InputContractError,
    bind_inputs,
    contract_from_profile,
)
from rosetta.naming import UniqueIds
from rosetta.output import OutputDocument
from rosetta.profiling import profile_document, profile_image, profile_table
from rosetta.sources import InputSet
from rosetta.spec import InputContract


class LearnError(ValueError):
    pass


@dataclass(frozen=True)
class Example:
    """One pair to learn from: the bound input files and the document made from them."""

    name: str
    bound: BoundInputs
    reference: OutputDocument


def draft_contracts(examples: Sequence[InputSet]) -> list[InputContract]:
    """Contracts drafted from the first example's files and checked against every example."""
    if not examples:
        raise LearnError("Learning needs at least one example")
    first = examples[0]
    roles = UniqueIds()
    sheets = Counter(table.source for table in first.tables)
    contracts: list[InputContract] = []
    for table in first.tables:
        name = role_name(table.source)
        if sheets[table.source] > 1 and table.sheet:
            name = f"{name} {table.sheet}"
        contracts.append(contract_from_profile(profile_table(table), roles.new(name)))
    for document in first.documents:
        role = roles.new(role_name(document.source))
        contracts.append(contract_from_profile(profile_document(document), role))
    for image in first.images:
        contracts.append(
            contract_from_profile(profile_image(image), roles.new(role_name(image.source)))
        )

    problems = []
    for number, example in enumerate(examples, start=1):
        try:
            bind_inputs(contracts, example)
        except InputContractError as error:
            problems += [f"example {number}: {violation}" for violation in error.violations]
    if problems:
        raise LearnError(
            "The examples do not share the same kind of files:\n"
            + "\n".join(f"- {problem}" for problem in problems)
        )
    return contracts


def role_name(path: Path) -> str:
    """Name a role after the stable words of a file name: 'board_memo_v2.docx' -> 'board_memo'."""
    words = [word for word in re.split(r"[^A-Za-z0-9]+", path.stem) if word]
    stable = [word for word in words if not any(char.isdigit() for char in word)]
    return "_".join(stable or words or ["input"])
