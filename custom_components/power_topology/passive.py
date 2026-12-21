"""Directional evidence from consecutive snapshots of reported watts."""

from __future__ import annotations

from datetime import datetime

from .evidence import EvidenceBook

MIN_STEP = 2.0
LARGE_STEP = 12.0
MIN_HEADROOM = 4.0


def observe(
    book: EvidenceBook,
    before: dict[str, float],
    after: dict[str, float],
    entities: dict[str, str],
    names: dict[str, str],
    now: datetime,
) -> int:
    """Compare net load changes, accounting for opposite and unmatched steps."""
    common = before.keys() & after.keys() & entities.keys()
    steps = {k: after[k] - before[k] for k in common if min(before[k], after[k]) >= 0}
    changes = 0
    for child, delta in steps.items():
        if abs(delta) < MIN_STEP:
            continue
        small = abs(delta) < LARGE_STEP
        # Ignore small fluctuations on larger, continuously varying loads.
        if small and max(before[child], after[child]) > 40:
            continue
        tolerance = max(0.5, abs(delta) * 0.20) if small else max(3, abs(delta) * 0.15)
        changes += 1
        matches = {}
        for parent, upstream in steps.items():
            # Never infer wiring between channels on the same physical device.
            if parent.partition(":")[0] == child.partition(":")[0]:
                continue
            # A larger baseline distinguishes the upstream load from a duplicate.
            if (
                min(before[parent] - before[child], after[parent] - after[child])
                < MIN_HEADROOM
            ):
                continue
            if abs(upstream - delta) <= tolerance:
                matches[parent] = upstream / delta
        if small and sum(abs(step - delta) <= tolerance for step in steps.values()) > 2:
            # Several identical small changes cannot localise the upstream meter.
            matches.clear()
        if len(matches) > 3:
            continue
        for rel in book.relations_for_child(child):
            parent = rel.parent_device_id
            if parent not in steps or parent in matches:
                continue
            # Modest unrelated movement can mask a real step. Only count clear misses.
            if (
                after[parent] + 3 < after[child]
                or abs(steps[parent] - delta) > abs(delta) * 0.5
            ):
                book.record_contradiction(
                    day=now.date(), observed_at=now.isoformat(), relation=rel
                )
        for parent, ratio in matches.items():
            rel = book.record_match(
                day=now.date(),
                observed_at=now.isoformat(),
                direction="on" if delta > 0 else "off",
                ratio=ratio,
                parent_device_id=parent,
                child_device_id=child,
                parent_entity_id=entities[parent],
                child_entity_id=entities[child],
                parent_name=names[parent],
                child_name=names[child],
            )
            if small:
                rel.daily[now.date().isoformat()].small_matches += 1
    return changes


def suggestions(book: EvidenceBook, entities: dict[str, str]) -> list[dict]:
    """Passive evidence alone never certifies wiring or direct ancestry."""
    results = []
    for rel in book.relationships.values():
        parent, child = rel.parent_device_id, rel.child_device_id
        if parent not in entities or child not in entities:
            continue
        matches, _, rises, falls, _, _ = rel.totals()
        small = sum(bucket.small_matches for bucket in rel.daily.values())
        if matches - small < 6 and (
            matches < 12 or min(rises, falls) < 4 or rel.support < 0.90
        ):
            continue
        reverse = book.get(child, parent)
        if (
            matches < 6
            or min(rises, falls) < 2
            or rel.support < 0.8
            or (reverse and reverse.matches >= 3 and reverse.support >= 0.75)
        ):
            continue
        results.append(
            {
                "parent_entity_id": entities[parent],
                "child_entity_id": entities[child],
                "matches": matches,
                "contradictions": rel.contradictions,
                "support_percent": round(100 * rel.support),
                "last_observed": rel.last_observed,
            }
        )
    return sorted(
        results, key=lambda x: (x["support_percent"], x["matches"]), reverse=True
    )[:10]
