"""Admit typed result sections and next actions with the generated Reader decision."""

from collections.abc import Collection
from typing import NamedTuple

from .reader_policy import DELIVERABLE


class Product(NamedTuple):
    """Opaque local identities. The section can be its exact public text."""

    result: str
    source: str
    section: str


def handoff(chosen: list[Product], shown: list[Product], pending: bool,
            offers: Collection[str], next_step: str | None) -> bool:
    """Keep order and multiplicity. A suggestion grants no authority to act."""
    return DELIVERABLE[chosen == shown, pending, next_step is not None,
                       next_step is not None and next_step in offers]
