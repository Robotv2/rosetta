from collections import Counter
from typing import Annotated, Literal, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from rosetta.profiling import LogicalType
from rosetta.query import QueryError, TableQuery, validate_query

Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]

_PANDAS_DTYPES: dict[LogicalType, str] = {
    "boolean": "bool",
    "integer": "int64",
    "float": "float64",
    "date": "datetime64[ns]",
    "string": "object",
}


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ColumnContract(_StrictModel):
    name: str
    dtype: LogicalType
    required: bool = True


class _InputContractBase(_StrictModel):
    role: Identifier
    description: str = ""
    file_pattern: str = Field(description="Glob matched against file names, ignoring case.")


class TableInput(_InputContractBase):
    kind: Literal["table"]
    sheet: str | None = None
    columns: list[ColumnContract] = Field(default_factory=list)


class DocumentInput(_InputContractBase):
    kind: Literal["document"]


class ImageInput(_InputContractBase):
    kind: Literal["image"]


InputContract = Annotated[TableInput | DocumentInput | ImageInput, Field(discriminator="kind")]


class Metric(_StrictModel):
    name: Identifier
    description: str = ""
    query: TableQuery


class Section(_StrictModel):
    title: str
    instructions: str
    metrics: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(
        default_factory=list, description="Roles of documents or images given as context."
    )


class OutputSpec(_StrictModel):
    format: Literal["markdown"] = "markdown"
    language: str = "en"
    tone: str = ""
    sections: list[Section] = Field(min_length=1)


class TransformationSpec(_StrictModel):
    spec_version: Literal[1] = 1
    name: str
    description: str = ""
    inputs: list[InputContract] = Field(min_length=1)
    metrics: list[Metric] = Field(default_factory=list)
    output: OutputSpec

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        problems = _duplicates("input role", [contract.role for contract in self.inputs])
        problems += _duplicates("metric name", [metric.name for metric in self.metrics])

        contracts = {contract.role: contract for contract in self.inputs}
        for metric in self.metrics:
            role = metric.query.table
            contract = contracts.get(role)
            if contract is None:
                problems.append(f"Metric '{metric.name}' reads unknown input '{role}'")
            elif not isinstance(contract, TableInput):
                problems.append(
                    f"Metric '{metric.name}' reads '{role}', a {contract.kind}; "
                    "metrics can only read tables"
                )
            elif contract.columns:
                try:
                    validate_query(empty_frame(contract.columns), metric.query)
                except QueryError as error:
                    problems.append(f"Metric '{metric.name}': {error}")

        metric_names = {metric.name for metric in self.metrics}
        for section in self.output.sections:
            for name in section.metrics:
                if name not in metric_names:
                    problems.append(f"Section '{section.title}' uses unknown metric '{name}'")
            for role in section.inputs:
                if role not in contracts:
                    problems.append(f"Section '{section.title}' uses unknown input '{role}'")
                elif contracts[role].kind == "table":
                    problems.append(
                        f"Section '{section.title}' lists table '{role}' as context; "
                        "tables are used through metrics"
                    )

        if problems:
            raise ValueError("\n".join(problems))
        return self


def empty_frame(columns: list[ColumnContract]) -> pd.DataFrame:
    """Zero-row frame typed like the contract, used to check queries without any data."""
    return pd.DataFrame(
        {column.name: pd.Series(dtype=_PANDAS_DTYPES[column.dtype]) for column in columns}
    )


def _duplicates(label: str, names: list[str]) -> list[str]:
    return [f"Duplicate {label} '{name}'" for name, count in Counter(names).items() if count > 1]
