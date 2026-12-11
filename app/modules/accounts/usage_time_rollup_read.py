"""Read-side partition/merge primitives for the time-axis usage rollups.

The switched read paths (dashboard buckets/activity/top-error, quota-planner
demand bins, api-key trends) serve folded history from the rollup tables and
only the un-folded tail from raw ``request_logs``. This module owns the ONE
partitioning rule they all share, so the boundary arithmetic cannot drift
apart across consumers:

- The rollup segment covers whole grid buckets inside ``[since, until)`` that
  lie below the hourly watermark: ``[ceil_grid(since), min(W, floor_grid(
  until)))``. The watermark is always hour-aligned (and 3600 % 900 == 0), so
  a folded bucket is never split between the rollup segment and the raw tail.
- The raw windows are the exact complement: a partial leading bucket
  ``[since, ceil_grid(since))`` and the tail ``[hi, until)`` (which for a
  fully historical window is a partial trailing bucket). Both are always
  served from raw — if retention has already pruned them, the loss is a
  deterministic ≤1-bucket undercount per unaligned edge, documented as out
  of parity scope (sub-bucket boundary contributions cannot be represented
  in the rollup grid; serving the whole edge bucket instead would
  over-count).
- Rollup rows and the watermark are read in ONE statement (state LEFT JOIN
  rollup, inherited from ``RequestUsageTimeRollupRepository``): a fold slice
  committing between the rollup read and the raw-tail read can never drop or
  double-count the just-folded window, because raw rows are never deleted by
  the fold and the tail window is derived from the watermark generation the
  rollup rows came from.
- With no state row or an epoch watermark (pre-backfill, or after the
  operator escape hatch reset) the rollup segment is empty and the raw
  windows collapse to the full ``[since, until)`` — the readers degrade to
  the exact legacy behaviour with no kill switch.

The conversation-presence primitives at the bottom follow the same
partitioning rule but resolve it INSIDE one statement (the watermark read
from the state row as a scalar subquery in both UNION branches) instead of
returning raw windows: distinct conversation counts must merge folded ids
and raw-tail ids in a single snapshot, and the raw complement is phrased as
two constant ranges ``requested_at < ceil_grid(since) OR requested_at >=
greatest(ceil_grid(since), least(W, floor_grid(until)))`` — an exact
complement of the folded buckets for any watermark position that the
planner serves from the ``requested_at`` index, degrading to the full
window when the watermark is at the epoch or the state row is missing
(``coalesce(W, ceil_grid(since))``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Integer,
    Select,
    and_,
    case,
    cast,
    func,
    literal,
    or_,
    select,
    union_all,
)
from sqlalchemy import cast as sa_cast
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnExpressionArgument
from sqlalchemy.sql.elements import SQLCoreOperations
from sqlalchemy.sql.selectable import CompoundSelect

from app.core.usage.logs import NON_ERROR_STATUSES
from app.db.models import (
    AccountUsageRollupState,
    ApiKey,
    RequestConversationHourlyRollup,
    RequestDemandQuarterRollup,
    RequestLog,
    RequestUsageHourlyRollup,
)
from app.modules.accounts.usage_time_rollup import (
    _STATE_ROW_ID,
    DIMENSION_SENTINEL,
    HOURLY_BUCKET_SECONDS,
    QUARTER_SLOT_SECONDS,
    WARMUP_REQUEST_KINDS,
    HourlyErrorRollupRow,
    HourlyUsageRollupRow,
    QuarterDemandRollupRow,
    RequestUsageTimeRollupRepository,
    _requested_at_epoch_bucket_expr,
    conversation_id_expr,
    epoch_seconds,
)
from app.modules.quota_planner.logic import (
    DEMAND_CACHED_INPUT_TOKEN_WEIGHT,
    DEMAND_OUTPUT_TOKEN_WEIGHT,
    DEMAND_TOKENS_PER_UNIT,
    DEMAND_UNITS_PER_COST_USD,
    DEMAND_UNITS_PER_REQUEST,
)

_EPOCH = datetime(1970, 1, 1)

# A raw request_logs window: half-open [start, end), end=None meaning +inf.
RawWindow = tuple[datetime, datetime | None]


def epoch_to_datetime(epoch: int) -> datetime:
    """Unix epoch seconds to the naive-UTC datetime domain of requested_at."""
    return _EPOCH + timedelta(seconds=epoch)


def floor_to_grid(value: datetime, grid_seconds: int) -> datetime:
    return epoch_to_datetime(epoch_seconds(value) // grid_seconds * grid_seconds)


def ceil_to_grid(value: datetime, grid_seconds: int) -> datetime:
    floored = floor_to_grid(value, grid_seconds)
    return floored if floored == value else floored + timedelta(seconds=grid_seconds)


def _partition_raw_windows(
    since: datetime,
    until: datetime | None,
    watermark: datetime | None,
    grid_seconds: int,
) -> tuple[int | None, list[RawWindow]]:
    """Split ``[since, until)`` into the folded bound and raw complement.

    Returns ``(folded_until_epoch, raw_windows)``: rollup rows with
    ``epoch < folded_until_epoch`` are authoritative (``None`` = use no
    rollup rows), everything else must come from raw.
    """
    if watermark is None:
        return None, [(since, until)]
    lo = ceil_to_grid(since, grid_seconds)
    hi = watermark if until is None else min(watermark, floor_to_grid(until, grid_seconds))
    if hi <= lo:
        return None, [(since, until)]
    raw_windows: list[RawWindow] = []
    if since < lo:
        raw_windows.append((since, lo))
    if until is None or hi < until:
        raw_windows.append((hi, until))
    return epoch_seconds(hi), raw_windows


async def _read_window(reader, epoch_attr: str, since: datetime, until: datetime | None, grid_seconds: int, filters):
    lo_epoch = epoch_seconds(ceil_to_grid(since, grid_seconds))
    until_epoch = None if until is None else epoch_seconds(floor_to_grid(until, grid_seconds))
    rows, watermark = await reader(since_epoch=lo_epoch, until_epoch=until_epoch, filters=filters)
    folded_until_epoch, raw_windows = _partition_raw_windows(since, until, watermark, grid_seconds)
    if folded_until_epoch is None:
        return [], raw_windows
    return [row for row in rows if getattr(row, epoch_attr) < folded_until_epoch], raw_windows


async def read_hourly_window(
    session: AsyncSession,
    since: datetime,
    until: datetime | None = None,
    *,
    filters: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[HourlyUsageRollupRow], list[RawWindow]]:
    repo = RequestUsageTimeRollupRepository(session)
    return await _read_window(repo.read_hourly, "bucket_epoch", since, until, HOURLY_BUCKET_SECONDS, filters)


async def read_errors_window(
    session: AsyncSession,
    since: datetime,
    until: datetime | None = None,
    *,
    filters: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[HourlyErrorRollupRow], list[RawWindow]]:
    repo = RequestUsageTimeRollupRepository(session)
    return await _read_window(repo.read_errors, "bucket_epoch", since, until, HOURLY_BUCKET_SECONDS, filters)


async def read_demand_window(
    session: AsyncSession,
    since: datetime,
    until: datetime | None = None,
    *,
    filters: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[QuarterDemandRollupRow], list[RawWindow]]:
    repo = RequestUsageTimeRollupRepository(session)
    return await _read_window(repo.read_demand, "slot_epoch", since, until, QUARTER_SLOT_SECONDS, filters)


async def sum_demand_window(
    session: AsyncSession,
    since: datetime,
    until: datetime | None = None,
    *,
    filters: Sequence[ColumnElement[bool]] = (),
) -> tuple[int, list[RawWindow]]:
    """Watermark-consistent SUM(request_count) over the demand rollup.

    Same partitioning rule as the row readers, aggregated in SQL so counting
    a long window does not materialize every demand-grain row. The watermark
    and the folded sum come from ONE statement (state LEFT JOIN demand, with
    the slot upper bound expressed against the state row's own watermark
    epoch), so an escape-hatch reset committing concurrently can never pair
    an old watermark with already-truncated rollups. With no watermark the
    sum is 0 and the raw windows cover the full range — the caller degrades
    to the exact legacy raw read.
    """
    lo_epoch = epoch_seconds(ceil_to_grid(since, QUARTER_SLOT_SECONDS))
    if session.get_bind().dialect.name == "postgresql":
        watermark_epoch = sa_cast(func.extract("epoch", AccountUsageRollupState.hourly_folded_through), BigInteger)
    else:
        watermark_epoch = sa_cast(func.strftime("%s", AccountUsageRollupState.hourly_folded_through), Integer)
    join_conditions = [
        *filters,
        RequestDemandQuarterRollup.slot_epoch >= lo_epoch,
        RequestDemandQuarterRollup.slot_epoch < watermark_epoch,
    ]
    if until is not None:
        join_conditions.append(
            RequestDemandQuarterRollup.slot_epoch < epoch_seconds(floor_to_grid(until, QUARTER_SLOT_SECONDS))
        )
    stmt = (
        select(
            AccountUsageRollupState.hourly_folded_through,
            func.coalesce(func.sum(RequestDemandQuarterRollup.request_count), 0),
        )
        .select_from(AccountUsageRollupState)
        .outerjoin(RequestDemandQuarterRollup, and_(*join_conditions))
        .where(AccountUsageRollupState.id == _STATE_ROW_ID)
        .group_by(AccountUsageRollupState.hourly_folded_through)
    )
    row = (await session.execute(stmt)).first()
    if row is None:
        return 0, [(since, until)]
    watermark, folded_total = row[0], int(row[1])
    folded_until_epoch, raw_windows = _partition_raw_windows(since, until, watermark, QUARTER_SLOT_SECONDS)
    if folded_until_epoch is None:
        return 0, raw_windows
    return folded_total, raw_windows


@dataclass(frozen=True, slots=True)
class DemandSlotUnitsRow:
    """Demand units already summed per ``(slot_epoch, request_kind)``."""

    slot_epoch: int
    request_kind: str
    demand_units: float


def demand_units_sql_expr(
    *,
    dialect: str,
    input_tokens: ColumnExpressionArgument[Any],
    cached_input_tokens: ColumnExpressionArgument[Any],
    output_tokens: ColumnExpressionArgument[Any],
    cost_usd: ColumnExpressionArgument[Any],
    request_count: ColumnExpressionArgument[Any],
) -> ColumnElement[Any]:
    """``_bin_demand_units`` compiled to SQL for ONE legacy-grain row.

    ``max(token_units, cost_units, request_units)`` per row, with the same
    ``max(0, ·)`` clamps; callers SUM this over the rows of a slot. Postgres
    spells the scalar maximum ``GREATEST``; SQLite's multi-argument ``MAX``
    is the scalar form.
    """
    scalar_max = func.greatest if dialect == "postgresql" else func.max
    zero = literal(0)
    token_units = (
        scalar_max(input_tokens, zero)
        + DEMAND_CACHED_INPUT_TOKEN_WEIGHT * scalar_max(cached_input_tokens, zero)
        + DEMAND_OUTPUT_TOKEN_WEIGHT * scalar_max(output_tokens, zero)
    ) / DEMAND_TOKENS_PER_UNIT
    cost_units = scalar_max(cost_usd, literal(0.0)) * DEMAND_UNITS_PER_COST_USD
    request_units = scalar_max(request_count, zero) * DEMAND_UNITS_PER_REQUEST
    return scalar_max(token_units, cost_units, request_units)


async def read_demand_slot_units_window(
    session: AsyncSession,
    since: datetime,
    until: datetime | None = None,
    *,
    filters: Sequence[ColumnElement[bool]] = (),
) -> tuple[list[DemandSlotUnitsRow], list[RawWindow]]:
    """Watermark-consistent per-slot demand units over the demand rollup.

    Same partitioning rule as ``read_demand_window`` but reduced in SQL: the
    per-row ``_bin_demand_units`` max is applied at the rollup's legacy grain
    and summed per ``(slot_epoch, request_kind)`` before crossing the wire,
    so a 28-day planning window returns a few thousand rows instead of one
    row per (account, key, model, effort, kind, status) grain. Watermark and
    folded rows come from ONE statement (state LEFT JOIN demand bounded by
    the state row's own watermark epoch), exactly like ``sum_demand_window``.
    """
    lo_epoch = epoch_seconds(ceil_to_grid(since, QUARTER_SLOT_SECONDS))
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        watermark_epoch = sa_cast(func.extract("epoch", AccountUsageRollupState.hourly_folded_through), BigInteger)
    else:
        watermark_epoch = sa_cast(func.strftime("%s", AccountUsageRollupState.hourly_folded_through), Integer)
    join_conditions = [
        *filters,
        RequestDemandQuarterRollup.slot_epoch >= lo_epoch,
        RequestDemandQuarterRollup.slot_epoch < watermark_epoch,
    ]
    if until is not None:
        join_conditions.append(
            RequestDemandQuarterRollup.slot_epoch < epoch_seconds(floor_to_grid(until, QUARTER_SLOT_SECONDS))
        )
    units_expr = demand_units_sql_expr(
        dialect=dialect,
        input_tokens=RequestDemandQuarterRollup.input_tokens,
        cached_input_tokens=RequestDemandQuarterRollup.cached_input_tokens,
        output_tokens=RequestDemandQuarterRollup.output_or_reasoning_tokens,
        cost_usd=RequestDemandQuarterRollup.cost_usd,
        request_count=RequestDemandQuarterRollup.request_count,
    )
    stmt = (
        select(
            AccountUsageRollupState.hourly_folded_through,
            RequestDemandQuarterRollup.slot_epoch,
            RequestDemandQuarterRollup.request_kind,
            func.sum(units_expr),
        )
        .select_from(AccountUsageRollupState)
        .outerjoin(RequestDemandQuarterRollup, and_(*join_conditions))
        .where(AccountUsageRollupState.id == _STATE_ROW_ID)
        .group_by(
            AccountUsageRollupState.hourly_folded_through,
            RequestDemandQuarterRollup.slot_epoch,
            RequestDemandQuarterRollup.request_kind,
        )
        .order_by(RequestDemandQuarterRollup.slot_epoch)
    )
    rows = (await session.execute(stmt)).all()
    if not rows:
        return [], [(since, until)]
    watermark = rows[0][0]
    folded_until_epoch, raw_windows = _partition_raw_windows(since, until, watermark, QUARTER_SLOT_SECONDS)
    if folded_until_epoch is None:
        return [], raw_windows
    return [
        DemandSlotUnitsRow(slot_epoch=int(row[1]), request_kind=row[2], demand_units=float(row[3] or 0.0))
        for row in rows
        if row[1] is not None
    ], raw_windows


def raw_windows_clause(windows: Sequence[RawWindow]) -> ColumnElement[bool]:
    """OR of half-open requested_at windows; callers skip raw entirely when
    ``windows`` is empty instead of emitting a degenerate clause."""
    clauses: list[ColumnElement[bool]] = []
    for start, end in windows:
        if end is None:
            clauses.append(RequestLog.requested_at >= start)
        else:
            clauses.append(and_(RequestLog.requested_at >= start, RequestLog.requested_at < end))
    if not clauses:
        raise ValueError("raw_windows_clause requires at least one window")
    return or_(*clauses)


# --- Conversation presence primitives -------------------------------------
#
# Distinct conversation counts are not additive across the fold boundary, so
# the conversation readers merge the folded ids and the raw-tail ids inside
# ONE statement. The watermark is read from the state row as an uncorrelated
# scalar subquery in both UNION branches: the statement still has a single
# snapshot (a concurrent fold slice or an operator escape-hatch reset can
# never split the watermark generation between the folded segment and the
# raw complement), while the planner evaluates the subquery once and can use
# it as a constant bound on `requested_at` (PostgreSQL InitPlan parameter,
# SQLite scalar subquery), so the raw branch is a bounded index range instead
# of a per-row filter over a joined column. `request_count` rides along for
# the additive conversation-request totals (each raw row contributes 1).


def _watermark_subquery(column: SQLCoreOperations[datetime]) -> ColumnElement:
    """Read a rollup watermark column (naive-UTC), NULL when the state row is
    missing, as a scalar subquery evaluated once per statement."""
    return select(column).where(AccountUsageRollupState.id == _STATE_ROW_ID).scalar_subquery()


def _watermark_epoch_subquery(session: AsyncSession, column: SQLCoreOperations[datetime]) -> ColumnElement:
    """Epoch seconds of a whole-hour rollup watermark, dialect-split like the bucket expressions."""
    if session.get_bind().dialect.name == "postgresql":
        epoch = cast(func.floor(func.extract("epoch", column)), BigInteger)
    else:
        epoch = cast(func.strftime("%s", column), Integer)
    return select(epoch).where(AccountUsageRollupState.id == _STATE_ROW_ID).scalar_subquery()


def _least_fn(session: AsyncSession):
    # SQLite's two-argument min() scalar function is its least().
    return func.least if session.get_bind().dialect.name == "postgresql" else func.min


def _greatest_fn(session: AsyncSession):
    # SQLite's two-argument max() scalar function is its greatest().
    return func.greatest if session.get_bind().dialect.name == "postgresql" else func.max


def _tail_start(
    session: AsyncSession,
    column: SQLCoreOperations[datetime],
    lo: datetime,
    hi: datetime | None,
) -> ColumnElement:
    """Start of the un-folded raw tail, ``greatest(lo, least(coalesce(W, lo),
    hi))``: the watermark clamped into the folded range ``[lo, hi)``.

    ``W`` is the uncorrelated scalar subquery of the state row and ``lo``/``hi``
    are literals, so the whole expression is a statement constant (PostgreSQL
    InitPlan parameter). A NULL watermark (state row missing) coalesces to
    ``lo`` and an epoch watermark clamps to ``lo``: either way the tail starts
    at ``lo`` and the raw complement degrades to the caller's full window,
    exactly like the legacy raw read.
    """
    watermark = func.coalesce(_watermark_subquery(column), lo)
    clamped = watermark if hi is None else _least_fn(session)(watermark, hi)
    return _greatest_fn(session)(lo, clamped)


def _conversation_folded_select(
    session: AsyncSession,
    since: datetime,
    until: datetime | None,
    *,
    include_deleted: bool,
    display_bucket_seconds: int | None,
) -> Select:
    rollup = RequestConversationHourlyRollup
    # `bucket_epoch < NULL` is never true, so a missing state row yields an
    # empty folded segment (the raw branch then covers the whole window).
    conditions: list[ColumnElement[bool]] = [
        rollup.bucket_epoch >= epoch_seconds(ceil_to_grid(since, HOURLY_BUCKET_SECONDS)),
        rollup.bucket_epoch < _watermark_epoch_subquery(session, AccountUsageRollupState.conversation_folded_through),
    ]
    if until is not None:
        conditions.append(rollup.bucket_epoch < epoch_seconds(floor_to_grid(until, HOURLY_BUCKET_SECONDS)))
    if not include_deleted:
        conditions.append(rollup.is_deleted.is_(False))
    columns: list = [rollup.conversation_id.label("cid"), rollup.request_count.label("request_count")]
    if display_bucket_seconds is not None:
        # Dialect-split integer flooring: SQLAlchemy renders `/` as true
        # division (NUMERIC on PostgreSQL, where a bigint cast then ROUNDS),
        # so mirror the raw readers' bucket arithmetic instead.
        if session.get_bind().dialect.name == "postgresql":
            display = cast(
                func.floor(rollup.bucket_epoch / display_bucket_seconds) * display_bucket_seconds, BigInteger
            )
        else:
            display = cast(rollup.bucket_epoch / display_bucket_seconds, Integer) * display_bucket_seconds
        columns.insert(0, display.label("bucket_epoch"))
    return select(*columns).where(and_(*conditions))


def _conversation_raw_complement_clause(
    session: AsyncSession, lo: datetime, hi: datetime | None
) -> ColumnElement[bool]:
    """Rows NOT covered by the folded segment ``[lo, min(W, hi))``: below the
    ceil-grid start, or at/above the tail start.

    Both bounds are statement constants (``lo``/``hi`` literals, ``W`` an
    uncorrelated scalar subquery), so PostgreSQL plans the OR as a BitmapOr of
    two index ranges on ``requested_at`` — never a per-row test of a joined
    column. The constant bounds are load-bearing: PostgreSQL applies an OR
    whose bounds come from a joined row as a per-row filter instead.
    """
    return or_(
        RequestLog.requested_at < lo,
        RequestLog.requested_at >= _tail_start(session, AccountUsageRollupState.conversation_folded_through, lo, hi),
    )


def _conversation_raw_select(
    session: AsyncSession,
    since: datetime,
    until: datetime | None,
    *,
    raw_conditions: Sequence[ColumnElement[bool]],
    display_bucket_seconds: int | None,
) -> Select:
    lo = ceil_to_grid(since, HOURLY_BUCKET_SECONDS)
    hi = None if until is None else floor_to_grid(until, HOURLY_BUCKET_SECONDS)
    conditions: list[ColumnElement[bool]] = [
        RequestLog.requested_at >= since,
        _conversation_raw_complement_clause(session, lo, hi),
        conversation_id_expr().is_not(None),
        *raw_conditions,
    ]
    if until is not None:
        conditions.append(RequestLog.requested_at < until)
    columns: list = [conversation_id_expr().label("cid"), literal(1).label("request_count")]
    if display_bucket_seconds is not None:
        columns.insert(0, _requested_at_epoch_bucket_expr(session, display_bucket_seconds).label("bucket_epoch"))
    return select(*columns).select_from(RequestLog).where(and_(*conditions))


def conversation_presence_union(
    session: AsyncSession,
    since: datetime,
    until: datetime | None = None,
    *,
    include_deleted: bool,
    raw_conditions: Sequence[ColumnElement[bool]] = (),
    display_bucket_seconds: int | None = None,
) -> CompoundSelect:
    """UNION ALL of ``(bucket_epoch?, cid, request_count)`` rows: the folded
    presence inside ``[since, until)`` plus its exact raw complement.

    ``raw_conditions`` MUST be the caller's legacy row filter minus the
    window and the non-empty-conversation predicate (both owned here);
    ``include_deleted`` mirrors whether that filter keeps soft-deleted rows.
    Callers count ``DISTINCT cid`` (dedup across the fold boundary) and/or
    ``SUM(request_count)`` over the union. ``display_bucket_seconds`` (a
    whole multiple of the rollup hour) adds the display-bucket column for
    per-bucket grouping.
    """
    return union_all(
        _conversation_folded_select(
            session, since, until, include_deleted=include_deleted, display_bucket_seconds=display_bucket_seconds
        ),
        _conversation_raw_select(
            session, since, until, raw_conditions=raw_conditions, display_bucket_seconds=display_bucket_seconds
        ),
    )


async def earliest_hourly_bucket_at(session: AsyncSession) -> datetime | None:
    """Hour-precision earliest countable activity according to the rollups
    (warmup kinds excluded, mirroring the raw earliest-activity filter).
    Used as a fallback when retention has pruned raw below the watermark."""
    stmt = select(func.min(RequestUsageHourlyRollup.bucket_epoch)).where(
        RequestUsageHourlyRollup.request_kind.not_in(WARMUP_REQUEST_KINDS)
    )
    earliest = (await session.execute(stmt)).scalar_one_or_none()
    return None if earliest is None else epoch_to_datetime(int(earliest))


@dataclass(frozen=True, slots=True)
class ApiKeyUsageAggregateRow:
    api_key_id: str
    name: str
    request_count: int
    error_count: int
    total_tokens: int
    cached_input_tokens: int
    last_request_at: datetime


def _normalize_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _decode_non_null_dimension_expr(column: SQLCoreOperations[str]) -> ColumnElement[str]:
    """SQL inverse of :func:`_dimension_expr` for non-NULL rollup rows (``column != DIMENSION_SENTINEL``)."""
    return case(
        (func.substr(column, 1, 1) == DIMENSION_SENTINEL, func.substr(column, 2)),
        else_=column,
    )


def _api_key_usage_raw_select(
    session: AsyncSession,
    start_bound: datetime | ColumnElement,
    end_bound: datetime | ColumnElement,
) -> Select:
    output_or_reasoning = func.coalesce(RequestLog.output_tokens, RequestLog.reasoning_tokens, 0)
    total_tokens_expr = cast(func.coalesce(RequestLog.input_tokens, 0), BigInteger) + cast(
        output_or_reasoning, BigInteger
    )
    error_expr = case((RequestLog.status.not_in(NON_ERROR_STATUSES), 1), else_=0)
    least = _least_fn(session)
    greatest = _greatest_fn(session)
    cached_clamped = case(
        (RequestLog.cached_input_tokens.is_(None), 0),
        (RequestLog.input_tokens.is_(None), greatest(0, RequestLog.cached_input_tokens)),
        else_=greatest(0, least(RequestLog.cached_input_tokens, RequestLog.input_tokens)),
    )
    return (
        select(
            RequestLog.api_key_id.label("api_key_id"),
            cast(func.count(RequestLog.id), BigInteger).label("request_count"),
            cast(func.coalesce(func.sum(error_expr), 0), BigInteger).label("error_count"),
            cast(func.coalesce(func.sum(total_tokens_expr), 0), BigInteger).label("total_tokens"),
            cast(func.coalesce(func.sum(cached_clamped), 0), BigInteger).label("cached_input_tokens"),
        )
        .select_from(RequestLog)
        .where(
            RequestLog.requested_at >= start_bound,
            RequestLog.requested_at < end_bound,
            RequestLog.deleted_at.is_(None),
            RequestLog.api_key_id.is_not(None),
            RequestLog.request_kind.not_in(WARMUP_REQUEST_KINDS),
        )
        .group_by(RequestLog.api_key_id)
    )


def build_api_key_usage_window_stmt(
    session: AsyncSession,
    since: datetime,
    until: datetime,
    *,
    limit: int = 25,
) -> Select:
    """Build ONE watermark-consistent SQLAlchemy statement aggregating active API-key usage in ``[since, until)``.

    When whole hourly buckets fit inside ``[since, until)`` (``lo < hi``), the
    statement unions the folded hourly rollup segment with up to two strictly
    disjoint raw time-range branches (leading partial hour ``[since, lo)`` if
    ``since < lo`` and trailing unfolded tail ``[tail_start, until)``).
    Splitting the two raw edges avoids an ``OR`` predicate that can push SQLite
    after ``ANALYZE`` onto an unbounded ``api_key_id`` index scan across full
    30-day history.
    """
    since_naive = _normalize_naive_utc(since)
    until_naive = _normalize_naive_utc(until)
    lo = ceil_to_grid(since_naive, HOURLY_BUCKET_SECONDS)
    hi = floor_to_grid(until_naive, HOURLY_BUCKET_SECONDS)

    if hi <= lo:
        combined = _api_key_usage_raw_select(session, since_naive, until_naive).subquery("api_key_usage_union")
    else:
        rollup = RequestUsageHourlyRollup
        folded_select = (
            select(
                _decode_non_null_dimension_expr(rollup.api_key_id).label("api_key_id"),
                cast(func.coalesce(func.sum(rollup.request_count), 0), BigInteger).label("request_count"),
                cast(func.coalesce(func.sum(rollup.error_count), 0), BigInteger).label("error_count"),
                cast(
                    func.coalesce(func.sum(rollup.input_tokens + rollup.output_or_reasoning_tokens), 0),
                    BigInteger,
                ).label("total_tokens"),
                cast(func.coalesce(func.sum(rollup.cached_input_tokens_clamped), 0), BigInteger).label(
                    "cached_input_tokens"
                ),
            )
            .select_from(rollup)
            .where(
                rollup.bucket_epoch >= epoch_seconds(lo),
                rollup.bucket_epoch < _watermark_epoch_subquery(session, AccountUsageRollupState.hourly_folded_through),
                rollup.bucket_epoch < epoch_seconds(hi),
                rollup.request_kind.not_in(WARMUP_REQUEST_KINDS),
                rollup.is_deleted.is_(False),
                rollup.api_key_id != DIMENSION_SENTINEL,
            )
            .group_by(rollup.api_key_id)
        )
        branches: list[Select] = [folded_select]
        if since_naive < lo:
            branches.append(_api_key_usage_raw_select(session, since_naive, lo))
        branches.append(
            _api_key_usage_raw_select(
                session,
                _tail_start(session, AccountUsageRollupState.hourly_folded_through, lo, hi),
                until_naive,
            )
        )
        combined = union_all(*branches).subquery("api_key_usage_union")

    aggregated = (
        select(
            combined.c.api_key_id.label("api_key_id"),
            func.coalesce(func.sum(combined.c.request_count), 0).label("request_count"),
            func.coalesce(func.sum(combined.c.error_count), 0).label("error_count"),
            cast(
                _greatest_fn(session)(literal(0), func.coalesce(func.sum(combined.c.total_tokens), 0)),
                BigInteger,
            ).label("total_tokens"),
            func.coalesce(func.sum(combined.c.cached_input_tokens), 0).label("cached_input_tokens"),
        )
        .group_by(combined.c.api_key_id)
        .having(func.coalesce(func.sum(combined.c.request_count), 0) > 0)
        .subquery("api_key_usage_totals")
    )
    key_name = func.coalesce(func.nullif(ApiKey.name, ""), "(unnamed)")
    # Latest qualifying raw request per key (served by idx_logs_api_key_time). Folding keeps raw rows,
    # but an account deletion can remove them before rollups finalize: such keys have no timestamp.
    last_request_at = (
        select(RequestLog.requested_at)
        .where(
            RequestLog.api_key_id == aggregated.c.api_key_id,
            RequestLog.requested_at >= since_naive,
            RequestLog.requested_at < until_naive,
            RequestLog.deleted_at.is_(None),
            RequestLog.request_kind.not_in(WARMUP_REQUEST_KINDS),
        )
        .order_by(RequestLog.requested_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    # MATERIALIZED so the eligibility filter and the ordering reuse one lookup per key.
    candidates = (
        select(
            aggregated.c.api_key_id,
            key_name.label("name"),
            aggregated.c.request_count,
            aggregated.c.error_count,
            aggregated.c.total_tokens,
            aggregated.c.cached_input_tokens,
            last_request_at.label("last_request_at"),
        )
        .select_from(aggregated.join(ApiKey, ApiKey.id == aggregated.c.api_key_id))
        .cte("api_key_usage_candidates")
        .prefix_with("MATERIALIZED")
    )
    return (
        select(
            candidates.c.api_key_id,
            candidates.c.name,
            candidates.c.request_count,
            candidates.c.error_count,
            candidates.c.total_tokens,
            candidates.c.cached_input_tokens,
            candidates.c.last_request_at,
            func.count().over().label("used_key_count"),
        )
        .where(candidates.c.last_request_at.is_not(None))
        .order_by(
            candidates.c.last_request_at.desc(),
            candidates.c.request_count.desc(),
            candidates.c.total_tokens.desc(),
            candidates.c.api_key_id.asc(),
        )
        .limit(limit)
    )


async def aggregate_api_key_usage_window(
    session: AsyncSession,
    since: datetime,
    until: datetime,
    *,
    limit: int = 25,
) -> tuple[int, list[ApiKeyUsageAggregateRow]]:
    if _normalize_naive_utc(until) <= _normalize_naive_utc(since) or limit <= 0:
        return 0, []
    stmt = build_api_key_usage_window_stmt(session, since, until, limit=limit)
    rows = (await session.execute(stmt)).all()
    if not rows:
        return 0, []
    used_key_count = int(rows[0].used_key_count)
    return used_key_count, [
        ApiKeyUsageAggregateRow(
            api_key_id=str(row.api_key_id),
            name=str(row.name),
            request_count=int(row.request_count),
            error_count=int(row.error_count),
            total_tokens=int(row.total_tokens),
            cached_input_tokens=int(row.cached_input_tokens),
            last_request_at=row.last_request_at,
        )
        for row in rows
    ]
