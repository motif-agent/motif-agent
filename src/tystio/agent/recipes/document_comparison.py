from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from tystio.agent.blocks.document import ParsedDocument
from tystio.agent.blocks.extract import EntityType
from tystio.agent.blocks.repository.model import ModelProvider
from tystio.agent.blocks.repository.search import Document
from tystio.agent.kernel.values import json_value
from tystio.agent.recipes._fields import field_types, same_text
from tystio.agent.recipes.document_extraction import DocumentFields, extract_document
from tystio.agent.sdk import Context, block

__all__ = ["Comparison", "FieldComparison", "FieldStatus", "compare_documents"]

MODULE = "recipes/document_comparison.py"

type Source = str | Document | ParsedDocument
FieldStatus = Literal["same", "different", "only_left", "only_right", "missing"]


@dataclass(frozen=True)
class FieldComparison:
    field: str
    status: FieldStatus
    left: tuple[str, ...]
    right: tuple[str, ...]


@dataclass(frozen=True)
class Comparison:
    fields: tuple[FieldComparison, ...]
    left: DocumentFields
    right: DocumentFields

    @property
    def differences(self) -> tuple[FieldComparison, ...]:
        return tuple(field for field in self.fields if field.status != "same")

    @property
    def value(self) -> Any:
        return {
            "fields": json_value(self.fields),
            "entities": [*self.left.value["entities"], *self.right.value["entities"]],
        }

    @property
    def evidence(self) -> tuple[Any, ...]:
        return (*self.left.evidence, *self.right.evidence)


def status_of(left: Sequence[str], right: Sequence[str]) -> FieldStatus:
    if not left and not right:
        return "missing"
    if not right:
        return "only_left"
    if not left:
        return "only_right"
    same = {same_text(text) for text in left} == {same_text(text) for text in right}
    return "same" if same else "different"


@block(
    role="document_comparison",
    description="Read the same fields from two documents and say which ones differ",
)
async def compare_documents(
    ctx: Context,
    left: Source,
    right: Source,
    fields: Sequence[EntityType | str],
    *,
    model: ModelProvider | None = None,
    multiple: Sequence[str] = (),
    left_id: str = "left",
    right_id: str = "right",
    concurrency: int = 4,
    attempts: int = 2,
) -> Comparison:
    types = field_types(fields, MODULE)
    if left_id == right_id:
        raise ValueError(f"{MODULE}: left_id: must differ from right_id")
    read_left, read_right = await ctx.parallel(
        *(
            extract_document(
                ctx,
                source,
                types,
                model=model,
                required=(),
                multiple=multiple,
                document_id=identity,
                concurrency=concurrency,
                attempts=attempts,
            )
            for source, identity in ((left, left_id), (right, right_id))
        )
    )
    compared = tuple(
        FieldComparison(
            field.name,
            status_of(read_left.values[field.name], read_right.values[field.name]),
            read_left.values[field.name],
            read_right.values[field.name],
        )
        for field in types
    )
    ctx.annotate("documents", "different" if any(f.status != "same" for f in compared) else "same")
    return Comparison(compared, read_left, read_right)
