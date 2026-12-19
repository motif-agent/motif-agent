from collections.abc import Sequence

from tystio.agent.blocks.citations import comparable_text
from tystio.agent.blocks.common import comparable
from tystio.agent.blocks.extract import EntityType
from tystio.agent.blocks.extract.service import has_unique_names


def field_types(fields: Sequence[EntityType | str], module: str) -> tuple[EntityType, ...]:
    if isinstance(fields, str):
        raise ValueError(f"{module}: fields: must be a sequence of fields, not one string")
    types = tuple(EntityType(field) if isinstance(field, str) else field for field in fields)
    if not all(isinstance(field, EntityType) for field in types):
        raise ValueError(f"{module}: fields: every field must be an EntityType or a name")
    if not types or not has_unique_names(types):
        raise ValueError(f"{module}: fields: give at least one field and unique names")
    return types


def same_text(text: str) -> str:
    return comparable(comparable_text(text))
