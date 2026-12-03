from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from rosetta.expressions import names_in
from rosetta.formatting import ValueFormat
from rosetta.profiling import LogicalType
from rosetta.query import QueryError, TableQuery, result_shape, validate_query

Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
OutputFormat = Literal["markdown", "pptx"]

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


_OLD_FORMULAS = {
    "pct_change": "({value} - {base}) / {base}",
    "difference": "{value} - {base}",
    "ratio": "{value} / {base}",
}


class Formula(_StrictModel):
    expression: str = Field(
        description="Arithmetic over other single-value metrics, e.g. '(revenue - cost) / revenue'."
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_operations(cls, data: Any) -> Any:
        if isinstance(data, dict) and "op" in data:
            template = _OLD_FORMULAS.get(str(data["op"]), "{value} ? {base}")
            hint = template.format(value=data.get("value", "value"), base=data.get("base", "base"))
            raise ValueError(f"formulas are now written as expressions: use expression: '{hint}'")
        return data

    @model_validator(mode="after")
    def _check_expression(self) -> Self:
        names_in(self.expression)
        return self

    @property
    def names(self) -> list[str]:
        return names_in(self.expression)


class Metric(_StrictModel):
    name: Identifier
    description: str = ""
    query: TableQuery | None = None
    formula: Formula | None = None
    format: ValueFormat | None = Field(
        default=None, description="Display format of a single value, e.g. percent_signed."
    )
    formats: dict[str, ValueFormat] = Field(
        default_factory=dict, description="Display format of table columns, by column name."
    )
    decimals: int | None = Field(
        default=None, ge=0, description="Digits after the decimal point of an unformatted value."
    )

    @model_validator(mode="after")
    def _check_source(self) -> Self:
        if (self.query is None) == (self.formula is None):
            raise ValueError(f"Metric '{self.name}' needs exactly one of 'query' or 'formula'")
        if self.format is not None and not self.is_scalar:
            raise ValueError(f"Metric '{self.name}': a format only applies to a single value")
        if self.decimals is not None and (self.format is not None or not self.is_scalar):
            raise ValueError(
                f"Metric '{self.name}': decimals only apply to a single value without a format"
            )
        if self.formats and self.is_scalar:
            raise ValueError(f"Metric '{self.name}': column formats only apply to a table")
        return self

    @property
    def is_scalar(self) -> bool:
        if self.query is None:
            return True
        return len(self.query.aggregations) == 1 and not self.query.group_by


def ordered_metrics(metrics: list[Metric]) -> list[Metric]:
    """Order metrics so that every formula comes after the metrics it reads."""
    by_name = {metric.name: metric for metric in metrics}
    ordered: list[Metric] = []
    done: set[str] = set()
    visiting: list[str] = []

    def visit(metric: Metric) -> None:
        if metric.name in done:
            return
        if metric.name in visiting:
            cycle = " -> ".join([*visiting[visiting.index(metric.name) :], metric.name])
            raise ValueError(f"Metrics form a cycle: {cycle}")
        visiting.append(metric.name)
        if metric.formula is not None:
            for name in metric.formula.names:
                if name in by_name:
                    visit(by_name[name])
        visiting.pop()
        done.add(metric.name)
        ordered.append(metric)

    for metric in metrics:
        visit(metric)
    return ordered


class _SlotBase(_StrictModel):
    id: Identifier
    target: str | None = Field(
        default=None, description="Location in the template, e.g. 'shape:KPI 1' in a slide."
    )


class ValueSlot(_SlotBase):
    kind: Literal["value"]
    metric: str
    format: ValueFormat | None = Field(default=None, description="Overrides the metric format.")
    label: str = ""


class TextSlot(_SlotBase):
    kind: Literal["text"]
    instructions: str
    metrics: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(
        default_factory=list, description="Roles of documents or images given as context."
    )
    max_chars: int | None = Field(default=None, ge=1)


class TableSlot(_SlotBase):
    kind: Literal["table"]
    metric: str
    formats: dict[str, ValueFormat] = Field(default_factory=dict)


class ChartSlot(_SlotBase):
    kind: Literal["chart"]
    metric: str
    chart: Literal["bar", "line", "pie"] = "bar"
    category_format: ValueFormat | None = None


class ImageSlot(_SlotBase):
    kind: Literal["image"]
    input: str


class StaticSlot(_SlotBase):
    kind: Literal["static"]
    text: str


Slot = Annotated[
    ValueSlot | TextSlot | TableSlot | ChartSlot | ImageSlot | StaticSlot,
    Field(discriminator="kind"),
]


class PageSpec(_StrictModel):
    title: str = ""
    slots: list[Slot] = Field(min_length=1)


class OutputSpec(_StrictModel):
    format: OutputFormat = "markdown"
    template: str | None = Field(
        default=None, description="Reference output used as a template, relative to the spec."
    )
    language: str = "en"
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    tone: str = ""
    pages: list[PageSpec] = Field(min_length=1)

    @property
    def slots(self) -> list[Slot]:
        return [slot for page in self.pages for slot in page.slots]


class TransformationSpec(_StrictModel):
    spec_version: Literal[2] = 2
    name: str
    description: str = ""
    inputs: list[InputContract] = Field(min_length=1)
    metrics: list[Metric] = Field(default_factory=list)
    output: OutputSpec

    @model_validator(mode="before")
    @classmethod
    def _reject_version_1(cls, data: Any) -> Any:
        if isinstance(data, dict):
            output = data.get("output")
            if data.get("spec_version") == 1 or (isinstance(output, dict) and "sections" in output):
                raise ValueError(
                    "spec_version 1 is no longer supported: replace output.sections with "
                    "output.pages and set spec_version: 2"
                )
        return data

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        problems = _duplicates("input role", [contract.role for contract in self.inputs])
        problems += _duplicates("metric name", [metric.name for metric in self.metrics])

        contracts = {contract.role: contract for contract in self.inputs}
        metrics = {metric.name: metric for metric in self.metrics}
        for metric in self.metrics:
            if metric.formula is not None:
                for operand in metric.formula.names:
                    if operand not in metrics:
                        problems.append(f"Metric '{metric.name}' uses unknown metric '{operand}'")
                    elif not metrics[operand].is_scalar:
                        problems.append(
                            f"Metric '{metric.name}' uses '{operand}', which is not a single value"
                        )
                continue
            assert metric.query is not None
            role = metric.query.root_table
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
                    frame = empty_frame(contract.columns)
                    if metric.query.source is not None:
                        frame = result_shape(frame, metric.query.source)
                    validate_query(frame, metric.query)
                except QueryError as error:
                    problems.append(f"Metric '{metric.name}': {error}")
        try:
            ordered_metrics(self.metrics)
        except ValueError as error:
            problems.append(str(error))

        problems += _duplicates("slot id", [slot.id for slot in self.output.slots])
        for page in self.output.pages:
            targets = [slot.target for slot in page.slots if slot.target is not None]
            problems += _duplicates("target", targets)
        for slot in self.output.slots:
            problems += _slot_problems(slot, metrics, contracts)
            if self.output.template is not None and slot.target is None:
                problems.append(
                    f"Slot '{slot.id}' needs a target because the output uses a template"
                )

        if problems:
            raise ValueError("\n".join(problems))
        return self


class SpecError(ValueError):
    pass


def save_spec(spec: TransformationSpec, path: Path) -> None:
    payload = {
        "spec_version": spec.spec_version,
        **spec.model_dump(mode="json", exclude_defaults=True),
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")


def load_spec(path: Path) -> TransformationSpec:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise SpecError(f"{path.name} is not valid YAML: {error}") from error
    if not isinstance(payload, dict):
        raise SpecError(f"{path.name} must contain a YAML mapping")
    try:
        return TransformationSpec.model_validate(payload)
    except ValidationError as error:
        raise SpecError(f"{path.name} is not a valid spec:\n{_describe(error)}") from error


def _describe(error: ValidationError) -> str:
    lines: list[str] = []
    for item in error.errors():
        message = item["msg"].removeprefix("Value error, ")
        location = ".".join(str(part) for part in item["loc"])
        lines.extend(
            f"- {location}: {line}" if location else f"- {line}" for line in message.splitlines()
        )
    return "\n".join(lines)


def empty_frame(columns: list[ColumnContract]) -> pd.DataFrame:
    """Zero-row frame typed like the contract, used to check queries without any data."""
    return pd.DataFrame(
        {column.name: pd.Series(dtype=_PANDAS_DTYPES[column.dtype]) for column in columns}
    )


def _slot_problems(
    slot: Slot, metrics: dict[str, Metric], contracts: dict[str, InputContract]
) -> list[str]:
    problems: list[str] = []
    if isinstance(slot, ValueSlot | TableSlot | ChartSlot):
        metric = metrics.get(slot.metric)
        if metric is None:
            problems.append(f"Slot '{slot.id}' uses unknown metric '{slot.metric}'")
        elif isinstance(slot, ValueSlot) and not metric.is_scalar:
            problems.append(
                f"Slot '{slot.id}' shows '{slot.metric}', which is not a single value; "
                "use a table or chart slot"
            )
        elif not isinstance(slot, ValueSlot) and metric.is_scalar:
            problems.append(
                f"Slot '{slot.id}' needs a table metric, but '{slot.metric}' is a single value"
            )
    elif isinstance(slot, ImageSlot):
        contract = contracts.get(slot.input)
        if contract is None:
            problems.append(f"Slot '{slot.id}' uses unknown input '{slot.input}'")
        elif contract.kind != "image":
            problems.append(
                f"Slot '{slot.id}' shows '{slot.input}', a {contract.kind}, not an image"
            )
    elif isinstance(slot, TextSlot):
        problems += [
            f"Slot '{slot.id}' uses unknown metric '{name}'"
            for name in slot.metrics
            if name not in metrics
        ]
        for role in slot.inputs:
            if role not in contracts:
                problems.append(f"Slot '{slot.id}' uses unknown input '{role}'")
            elif contracts[role].kind == "table":
                problems.append(
                    f"Slot '{slot.id}' lists table '{role}' as context; "
                    "tables are used through metrics"
                )
    return problems


def _duplicates(label: str, names: list[str]) -> list[str]:
    return [f"Duplicate {label} '{name}'" for name, count in Counter(names).items() if count > 1]
