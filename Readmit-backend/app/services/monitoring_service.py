from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone

from app.repositories.audit_repository import log_audit_event
from app.repositories.monitoring_repository import (
    count_monitoring_audit_events,
    count_prediction_results,
    query_prediction_results,
)
from app.schemas.monitoring import (
    DailyMonitoringPoint,
    ModelVersionCount,
    MonitoringPredictionItem,
    MonitoringPredictionsPage,
    MonitoringSummaryResponse,
    ScoreBin,
    ScoreSummary,
)

SCORE_BIN_EDGES: list[tuple[str, float, float]] = [
    ("0.0-0.2", 0.0, 0.2),
    ("0.2-0.4", 0.2, 0.4),
    ("0.4-0.6", 0.4, 0.6),
    ("0.6-0.8", 0.6, 0.8),
    ("0.8-1.0", 0.8, 1.0),
]

MONITORING_NOTICE = (
    "Operational statistics on synthetic-data prototype predictions only. "
    "Score distribution changes do not prove model drift or clinical degradation."
)


def parse_date_range(
    start_date: date | None,
    end_date: date | None,
) -> tuple[date, date, datetime, datetime]:
    """Resolve and validate [start_date, end_date] into UTC datetime bounds."""
    today = datetime.now(timezone.utc).date()
    resolved_end = end_date or today
    resolved_start = start_date or (resolved_end - timedelta(days=29))

    if resolved_start > resolved_end:
        raise ValueError("start_date must be on or before end_date.")

    start_dt = datetime.combine(resolved_start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(resolved_end, time.max, tzinfo=timezone.utc)
    return resolved_start, resolved_end, start_dt, end_dt


def _assign_bin(probability: float) -> str:
    if probability >= 0.8:
        return "0.8-1.0"
    for label, low, high in SCORE_BIN_EDGES[:-1]:
        if low <= probability < high:
            return label
    return "0.0-0.2"


def get_monitoring_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    model_name: str | None = None,
    actor_id: str | None = None,
) -> MonitoringSummaryResponse:
    """Compute operational monitoring statistics without storing or exposing PII."""
    s_date, e_date, start_dt, end_dt = parse_date_range(start_date, end_date)
    docs = query_prediction_results(start_dt, end_dt, model_name=model_name)
    prediction_failures, validation_failures = count_monitoring_audit_events(
        start_dt, end_dt
    )

    probabilities: list[float] = []
    bin_counts: dict[str, int] = {label: 0 for label, _, _ in SCORE_BIN_EDGES}
    model_counts: dict[tuple[str, str], int] = defaultdict(int)
    warning_counts: dict[str, int] = defaultdict(int)
    daily_probs: dict[str, list[float]] = defaultdict(list)
    daily_warnings: dict[str, int] = defaultdict(int)

    for doc in docs:
        raw_prob = doc.get("probability")
        if not isinstance(raw_prob, (int, float)):
            continue
        prob = float(raw_prob)
        if not (0.0 <= prob <= 1.0):
            continue

        probabilities.append(prob)
        bin_counts[_assign_bin(prob)] += 1

        m_name = str(doc.get("model_name") or "unknown")
        m_ver = str(doc.get("model_version") or "unversioned")
        model_counts[(m_name, m_ver)] += 1

        created_at = doc.get("created_at")
        day_key = (
            created_at.strftime("%Y-%m-%d")
            if isinstance(created_at, datetime)
            else "unknown"
        )
        daily_probs[day_key].append(prob)

        raw_warnings = doc.get("data_quality_warnings")
        if isinstance(raw_warnings, list):
            for warning in raw_warnings:
                warning_counts[str(warning)] += 1
                daily_warnings[day_key] += 1

    if probabilities:
        score_summary = ScoreSummary(
            min_probability=min(probabilities),
            max_probability=max(probabilities),
            mean_probability=sum(probabilities) / len(probabilities),
        )
    else:
        score_summary = ScoreSummary()

    score_bins = [
        ScoreBin(
            label=label,
            lower_bound=low,
            upper_bound=high,
            count=bin_counts[label],
        )
        for label, low, high in SCORE_BIN_EDGES
    ]

    models = [
        ModelVersionCount(
            model_name=m_name,
            model_version=m_ver,
            count=count,
        )
        for (m_name, m_ver), count in sorted(model_counts.items())
    ]

    daily_series = [
        DailyMonitoringPoint(
            date=day_key,
            prediction_count=len(probs),
            mean_probability=sum(probs) / len(probs) if probs else None,
            warning_count=daily_warnings.get(day_key, 0),
        )
        for day_key, probs in sorted(daily_probs.items())
    ]

    log_audit_event(
        event_type="monitoring_summary_viewed",
        resource_type="prediction_results",
        status="success",
        metadata={
            "actor_id": actor_id,
            "start_date": s_date.isoformat(),
            "end_date": e_date.isoformat(),
        },
    )

    return MonitoringSummaryResponse(
        start_date=s_date.isoformat(),
        end_date=e_date.isoformat(),
        model_name_filter=model_name,
        total_predictions=len(probabilities),
        prediction_failures=prediction_failures,
        validation_failures=validation_failures,
        data_quality_warning_counts=dict(sorted(warning_counts.items())),
        score_summary=score_summary,
        score_bins=score_bins,
        models=models,
        daily_series=daily_series,
        synthetic_data=True,
        notice=MONITORING_NOTICE,
    )


def get_monitoring_predictions(
    start_date: date | None = None,
    end_date: date | None = None,
    model_name: str | None = None,
    limit: int = 50,
    skip: int = 0,
    actor_id: str | None = None,
) -> MonitoringPredictionsPage:
    """Return paginated non-PII prediction monitoring records."""
    s_date, e_date, start_dt, end_dt = parse_date_range(start_date, end_date)
    total = count_prediction_results(start_dt, end_dt, model_name=model_name)
    docs = query_prediction_results(
        start_dt,
        end_dt,
        model_name=model_name,
        limit=limit,
        skip=skip,
    )

    items: list[MonitoringPredictionItem] = []
    for doc in docs:
        raw_prob = doc.get("probability")
        created_at = doc.get("created_at")
        if not isinstance(raw_prob, (int, float)) or not isinstance(created_at, datetime):
            continue
        raw_warnings = doc.get("data_quality_warnings")
        warnings = [str(w) for w in raw_warnings] if isinstance(raw_warnings, list) else []
        items.append(
            MonitoringPredictionItem(
                id=doc["id"],
                probability=float(raw_prob),
                model_name=str(doc.get("model_name") or "unknown"),
                model_version=str(doc.get("model_version") or "unversioned"),
                model_data_origin=str(doc.get("model_data_origin") or "synthetic"),
                data_quality_warnings=warnings,
                created_at=created_at,
            )
        )

    log_audit_event(
        event_type="monitoring_predictions_viewed",
        resource_type="prediction_results",
        status="success",
        metadata={
            "actor_id": actor_id,
            "start_date": s_date.isoformat(),
            "end_date": e_date.isoformat(),
            "limit": limit,
            "skip": skip,
        },
    )

    return MonitoringPredictionsPage(
        total=total,
        limit=limit,
        skip=skip,
        synthetic_data=True,
        notice=MONITORING_NOTICE,
        items=items,
    )
