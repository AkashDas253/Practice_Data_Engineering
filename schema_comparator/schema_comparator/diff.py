from dataclasses import dataclass
from difflib import SequenceMatcher

from schema_comparator.models import Column, Schema
from schema_comparator.typemap import is_narrowing

TABLE_ADDED = "TABLE_ADDED"
TABLE_DROPPED = "TABLE_DROPPED"
TABLE_RENAMED = "TABLE_RENAMED"
COLUMN_ADDED = "COLUMN_ADDED"
COLUMN_DROPPED = "COLUMN_DROPPED"
COLUMN_RENAMED = "COLUMN_RENAMED"
TYPE_CHANGED = "TYPE_CHANGED"
TYPE_DETAIL_CHANGED = "TYPE_DETAIL_CHANGED"
NULLABILITY_CHANGED = "NULLABILITY_CHANGED"
KEY_CHANGED = "KEY_CHANGED"

RENAME_THRESHOLD = 0.6
TABLE_RENAME_THRESHOLD = 0.8


@dataclass(frozen=True)
class Change:
    kind: str
    table: str
    column: str | None
    old: str | None
    new: str | None
    breaking: bool
    message: str


def diff_schemas(old: Schema, new: Schema) -> list[Change]:
    """List every structural change needed to turn `old` into `new`."""
    renames, dropped, added = _match_table_renames(old, new)
    changes = []
    for old_table, new_table in renames:
        changes.append(
            Change(
                TABLE_RENAMED, old_table, None, old_table, new_table, True,
                f"Table `{old_table}` was probably renamed to `{new_table}`",
            )
        )
        changes += _diff_table(new_table, old[old_table], new[new_table])
    changes += [
        Change(TABLE_DROPPED, table, None, None, None, True, f"Table `{table}` was removed") for table in dropped
    ]
    changes += [
        Change(TABLE_ADDED, table, None, None, None, False, f"Table `{table}` was added") for table in added
    ]
    for table in sorted(old.keys() & new.keys()):
        changes += _diff_table(table, old[table], new[table])
    return changes


def _signature(columns: list[Column]) -> set[tuple[str, str]]:
    return {(c.name, c.norm_type) for c in columns}


def _match_table_renames(old: Schema, new: Schema):
    dropped = sorted(old.keys() - new.keys())
    added = sorted(new.keys() - old.keys())
    candidates = []
    for d in dropped:
        for a in added:
            sig_d, sig_a = _signature(old[d]), _signature(new[a])
            if min(len(sig_d), len(sig_a)) >= 2:
                candidates.append((len(sig_d & sig_a) / len(sig_d | sig_a), d, a))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    pairs, used_dropped, used_added = [], set(), set()
    for score, d, a in candidates:
        if score < TABLE_RENAME_THRESHOLD:
            break
        if d in used_dropped or a in used_added:
            continue
        pairs.append((d, a))
        used_dropped.add(d)
        used_added.add(a)
    return (
        pairs,
        [t for t in dropped if t not in used_dropped],
        [t for t in added if t not in used_added],
    )


def _diff_table(table: str, old_columns: list[Column], new_columns: list[Column]) -> list[Change]:
    old_by_name = {c.name: c for c in old_columns}
    new_by_name = {c.name: c for c in new_columns}
    dropped = [c for c in old_columns if c.name not in new_by_name]
    added = [c for c in new_columns if c.name not in old_by_name]
    renames, dropped, added = _match_renames(dropped, added)

    changes = []
    for old_col, new_col in renames:
        changes.append(
            Change(
                COLUMN_RENAMED, table, old_col.name, old_col.name, new_col.name, True,
                f"Column `{table}.{old_col.name}` was probably renamed to `{new_col.name}`",
            )
        )
        changes += _diff_column(old_col, new_col)
    for col in dropped:
        changes.append(
            Change(COLUMN_DROPPED, table, col.name, col.raw_type, None, True, f"Column `{table}.{col.name}` was removed")
        )
    for col in added:
        required = "" if col.nullable else " and is required"
        changes.append(
            Change(
                COLUMN_ADDED, table, col.name, None, col.raw_type, not col.nullable,
                f"Column `{table}.{col.name}` ({col.raw_type or 'untyped'}) was added{required}",
            )
        )
    for new_col in new_columns:
        old_col = old_by_name.get(new_col.name)
        if old_col is not None:
            changes += _diff_column(old_col, new_col)
    return changes


def _match_renames(dropped: list[Column], added: list[Column]):
    candidates = sorted(
        (
            (SequenceMatcher(None, d.name, a.name).ratio(), d, a)
            for d in dropped
            for a in added
            if d.norm_type == a.norm_type
        ),
        key=lambda item: -item[0],
    )
    pairs, used_dropped, used_added = [], set(), set()
    for score, d, a in candidates:
        if score < RENAME_THRESHOLD:
            break
        if d.name in used_dropped or a.name in used_added:
            continue
        pairs.append((d, a))
        used_dropped.add(d.name)
        used_added.add(a.name)
    return (
        pairs,
        [c for c in dropped if c.name not in used_dropped],
        [c for c in added if c.name not in used_added],
    )


def _diff_column(old: Column, new: Column) -> list[Change]:
    ref = f"{new.table}.{new.name}"
    changes = []
    if old.raw_type != new.raw_type:
        if old.norm_type != new.norm_type:
            changes.append(
                Change(
                    TYPE_CHANGED, new.table, new.name, old.raw_type, new.raw_type, True,
                    f"Column `{ref}` changed type from {old.raw_type or 'untyped'} to {new.raw_type or 'untyped'}",
                )
            )
        else:
            narrowed = is_narrowing(old.raw_type, new.raw_type)
            verb = "was narrowed" if narrowed else "type definition changed"
            changes.append(
                Change(
                    TYPE_DETAIL_CHANGED, new.table, new.name, old.raw_type, new.raw_type, narrowed,
                    f"Column `{ref}` {verb} from {old.raw_type} to {new.raw_type}",
                )
            )
    if old.nullable != new.nullable:
        message = (
            f"Column `{ref}` is now required (cannot be empty)"
            if not new.nullable
            else f"Column `{ref}` now allows empty values"
        )
        changes.append(
            Change(
                NULLABILITY_CHANGED, new.table, new.name,
                "nullable" if old.nullable else "required",
                "nullable" if new.nullable else "required",
                not new.nullable, message,
            )
        )
    if old.is_key != new.is_key:
        message = (
            f"Column `{ref}` is now part of the primary key"
            if new.is_key
            else f"Column `{ref}` is no longer part of the primary key"
        )
        changes.append(
            Change(
                KEY_CHANGED, new.table, new.name,
                "key" if old.is_key else "not key",
                "key" if new.is_key else "not key",
                True, message,
            )
        )
    return changes
