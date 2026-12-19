"""Decide which document versions to reuse, finish or retire from a full listing."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import chain
from typing import Literal

from src.chunker import ArticleParts


class StoreError(RuntimeError):
    """A store or document could not be verified."""


@dataclass(frozen=True, slots=True)
class StoredPart:
    name: str
    metadata: dict[str, str]
    state: Literal["active", "pending", "failed"]


@dataclass(slots=True)
class Version:
    source_url: str
    count: int
    parts: dict[int, StoredPart] = field(default_factory=dict)
    failed: list[StoredPart] = field(default_factory=list)

    @property
    def active(self) -> set[int]:
        return {i for i, part in self.parts.items() if part.state == "active"}

    @property
    def complete(self) -> bool:
        # Positions are unique and bounded by count when the inventory is built.
        return len(self.active) == self.count


type Inventory = dict[int, dict[str, Version]]


def group_parts(documents: Iterable[StoredPart]) -> Inventory:
    """Group validated parts by article, content hash and one-based position."""
    inventory: Inventory = {}
    names = set()
    for part in documents:
        fields = part.metadata
        article_id, index = int(fields["article_id"]), int(fields["chunk_index"])
        count, url = int(fields["chunk_count"]), fields["source_url"]
        versions = inventory.setdefault(article_id, {})
        version = versions.setdefault(fields["content_hash"], Version(url, count))
        if (
            part.name in names
            or not 1 <= index <= count
            or version.count != count
            or version.source_url != url
        ):
            raise StoreError(f"Inconsistent inventory for article {article_id}.")
        names.add(part.name)
        if part.state == "failed":
            # A failed attempt can coexist with a successful retry at the same position.
            version.failed.append(part)
        elif index in version.parts:
            raise StoreError(f"Duplicate document for article {article_id}, part {index}.")
        else:
            version.parts[index] = part
    return inventory


@dataclass(slots=True)
class SyncPlan:
    target: Version
    replacing: bool
    obsolete: list[StoredPart]

    @property
    def removable(self) -> list[StoredPart]:
        """Never retire the last good copy while the replacement is incomplete."""
        return self.obsolete if self.target.complete else []


def plan_sync(articles: list[ArticleParts], inventory: Inventory) -> dict[int, SyncPlan]:
    """Plan only IDs in this scan. A missing article never authorizes deletion."""
    plans = {}
    for article in articles:
        article_id = article.article_id
        if article_id in plans or not article.parts:
            raise StoreError(f"Duplicate or empty input for article {article_id}.")
        versions = inventory.get(article_id, {})
        target = versions.get(article.content_hash, Version(article.source_url, len(article.parts)))
        for part in chain(target.parts.values(), target.failed):
            index = int(part.metadata["chunk_index"])
            if index > len(article.parts) or part.metadata != article.metadata(index):
                raise StoreError(f"Conflicting metadata for article {article_id}, part {index}.")

        obsolete = list(target.failed)
        replacing = False
        for digest, version in versions.items():
            if digest != article.content_hash:
                replacing |= version.complete
                obsolete.extend(version.parts.values())
                obsolete.extend(version.failed)
        plans[article_id] = SyncPlan(target, replacing, obsolete)
    return plans
