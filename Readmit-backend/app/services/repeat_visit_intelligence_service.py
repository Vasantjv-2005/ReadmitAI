from datetime import date, datetime

from fastapi import HTTPException, status

from app.repositories.audit_repository import log_audit_event
from app.repositories.repeat_visit_repository import (
    fetch_all_visits_grouped_by_patient,
    fetch_interventions_for_patients,
    fetch_latest_predictions_for_patients,
    fetch_patient_names_map,
    fetch_patient_journey_sources,
)
from app.schemas.repeat_visit_intelligence import (
    ConditionFrequencyItem,
    ConditionPatternReport,
    InterventionGapItem,
    InterventionGapReport,
    JourneyEvent,
    PatientDrilldownRow,
    PatternObservation,
    PredictionHistoryItem,
    PredictionHistoryReport,
    RepeatVisitAnalyticsOverviewResponse,
    RepeatVisitIntelligenceResponse,
    RepeatVisitStatistics,
    VisitReadmissionDetail,
)
from app.services.prediction_service import MODEL_NAME, MODEL_VERSION

QUALIFYING_INPATIENT_STATUSES = {"admitted", "discharged"}


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _iso_str(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _risk_category(probability: float) -> str:
    if probability >= 0.50:
        return "high"
    if probability >= 0.30:
        return "moderate"
    return "normal"


def _classify_visits(
    visits: list[dict],
    readmission_window_days: int = 30,
) -> tuple[list[VisitReadmissionDetail], list[int]]:
    """
    Deterministically classify each visit using qualifying inpatient discharge/admission rules.
    Returns (visit_classifications, positive_visit_intervals_in_days).
    """
    ordered = sorted(
        visits,
        key=lambda v: (str(v.get("visit_date") or ""), int(v.get("visit_number") or 0)),
    )
    details: list[VisitReadmissionDetail] = []
    intervals: list[int] = []
    last_inpatient_visit: dict | None = None

    for idx, v in enumerate(ordered):
        v_date_str = str(v.get("visit_date") or "")
        v_date = _parse_date(v_date_str)
        v_status = str(v.get("admission_status") or "admitted")

        days_since_prev_visit: int | None = None
        if idx > 0:
            prev_date = _parse_date(str(ordered[idx - 1].get("visit_date") or ""))
            if v_date and prev_date:
                days_since_prev_visit = (v_date - prev_date).days
                if days_since_prev_visit >= 0:
                    intervals.append(days_since_prev_visit)

        days_since_prev_discharge: int | None = None
        if idx == 0:
            classification = "index_visit"
            reason = "First recorded hospital encounter in patient_visits."
        elif v_status not in QUALIFYING_INPATIENT_STATUSES:
            classification = "not_qualifying_encounter"
            reason = (
                f"Encounter type '{v_status.replace('_', ' ')}' is excluded from inpatient "
                "readmission counts."
            )
        elif last_inpatient_visit is None:
            classification = "not_qualifying_encounter"
            reason = "No prior qualifying inpatient admission exists for readmission comparison."
        else:
            prev_dis_str = last_inpatient_visit.get("discharge_date")
            prev_dis_date = _parse_date(prev_dis_str)
            if prev_dis_date is None or v_date is None:
                classification = "undetermined_missing_dates"
                reason = "Prior inpatient discharge_date or current visit_date is missing."
            else:
                days_since_prev_discharge = (v_date - prev_dis_date).days
                if 0 <= days_since_prev_discharge <= readmission_window_days:
                    classification = "readmission_30d"
                    reason = (
                        f"Qualifying inpatient admission {days_since_prev_discharge} days after "
                        f"prior inpatient discharge ({prev_dis_str})."
                    )
                else:
                    classification = "outside_window"
                    reason = (
                        f"Qualifying inpatient admission occurred {days_since_prev_discharge} days "
                        f"after prior discharge (outside {readmission_window_days}-day window)."
                    )

        if v_status in QUALIFYING_INPATIENT_STATUSES:
            last_inpatient_visit = v

        details.append(
            VisitReadmissionDetail(
                visit_id=v["visit_id"],
                visit_number=int(v["visit_number"]),
                visit_date=v_date_str,
                discharge_date=v.get("discharge_date"),
                admission_status=v_status,
                disease_type=v.get("disease_type"),
                department=v.get("department"),
                days_since_previous_visit=days_since_prev_visit,
                days_since_previous_discharge=days_since_prev_discharge,
                readmission_classification=classification,
                classification_reason=reason,
            )
        )

    return details, intervals


def _analyze_conditions(patient_id: str, visits: list[dict]) -> ConditionPatternReport:
    ordered = sorted(
        visits,
        key=lambda v: (str(v.get("visit_date") or ""), int(v.get("visit_number") or 0)),
    )
    grouped: dict[str, dict] = {}
    sequence: list[dict] = []

    for v in ordered:
        cond = (v.get("disease_type") or "").strip()
        if not cond:
            continue
        sequence.append(
            {
                "visit_id": v["visit_id"],
                "visit_number": int(v["visit_number"]),
                "visit_date": v["visit_date"],
                "condition": cond,
            }
        )
        entry = grouped.setdefault(
            cond,
            {
                "condition": cond,
                "visit_count": 0,
                "visit_ids": [],
                "first_recorded_date": v["visit_date"],
                "latest_recorded_date": v["visit_date"],
            },
        )
        entry["visit_count"] += 1
        entry["visit_ids"].append(v["visit_id"])
        entry["latest_recorded_date"] = v["visit_date"]

    items = [
        ConditionFrequencyItem(
            **entry,
            is_recurring=entry["visit_count"] >= 2,
        )
        for entry in sorted(
            grouped.values(),
            key=lambda x: (-x["visit_count"], x["condition"]),
        )
    ]

    return ConditionPatternReport(
        patient_id=patient_id,
        distinct_conditions=len(items),
        recurring_conditions_count=sum(1 for item in items if item.is_recurring),
        conditions=items,
        condition_sequence=sequence,
        notice=(
            "Condition frequencies reflect recorded synthetic disease_type fields only "
            "and are not medical diagnoses."
        ),
    )


def _analyze_intervention_gaps(
    patient_id: str,
    visits: list[dict],
    interventions: list[dict],
) -> InterventionGapReport:
    ordered_visits = sorted(
        visits,
        key=lambda v: (str(v.get("visit_date") or ""), int(v.get("visit_number") or 0)),
    )
    gaps: list[InterventionGapItem] = []
    pending_count = 0
    completed_count = 0
    missing_outcome_count = 0
    pending_before_visit = 0
    completed_before_visit = 0

    for item in interventions:
        i_status = str(item.get("status") or "pending")
        i_outcome = item.get("outcome")
        created_str = _iso_str(item.get("created_at"))
        created_date = _parse_date(created_str[:10])
        comp_date_str = item.get("completion_date")
        comp_date = _parse_date(comp_date_str)

        if i_status in {"pending", "in_progress", "unreachable"}:
            pending_count += 1
        elif i_status == "completed":
            completed_count += 1

        if i_status != "cancelled" and not i_outcome:
            missing_outcome_count += 1

        subsequent = None
        if created_date is not None:
            for v in ordered_visits:
                vd = _parse_date(v.get("visit_date"))
                if vd is not None and vd >= created_date:
                    subsequent = v
                    break

        if i_status in {"pending", "in_progress", "unreachable"} and subsequent is not None:
            gap_cat = "pending_before_subsequent_visit"
            pending_before_visit += 1
            obs = (
                f"Observed care coordination gap: intervention remained '{i_status.replace('_', ' ')}' "
                f"when Visit #{subsequent['visit_number']} occurred on {subsequent['visit_date']}."
            )
        elif i_status == "completed" and subsequent is not None and comp_date and _parse_date(subsequent["visit_date"]) and comp_date <= _parse_date(subsequent["visit_date"]):
            gap_cat = "completed_before_subsequent_visit"
            completed_before_visit += 1
            obs = (
                f"Intervention completed on {comp_date_str} prior to Visit #{subsequent['visit_number']} "
                f"on {subsequent['visit_date']}."
            )
        elif i_status != "cancelled" and not i_outcome:
            gap_cat = "missing_outcome"
            obs = "Follow-up completion outcome not recorded."
        elif subsequent is not None:
            gap_cat = "assigned_before_subsequent_visit"
            obs = (
                f"Intervention assigned prior to Visit #{subsequent['visit_number']} "
                f"on {subsequent['visit_date']}."
            )
        elif i_status in {"pending", "in_progress", "unreachable"}:
            gap_cat = "active_or_pending"
            obs = f"Intervention currently {i_status.replace('_', ' ')}."
        else:
            gap_cat = "completed_with_outcome"
            obs = "Intervention completed with recorded outcome."

        gaps.append(
            InterventionGapItem(
                intervention_id=str(item.get("id") or ""),
                intervention_type=str(item.get("intervention_type") or "care_follow_up"),
                status=i_status,
                outcome=i_outcome,
                created_at=created_str,
                completion_date=comp_date_str,
                gap_category=gap_cat,
                subsequent_visit_id=subsequent["visit_id"] if subsequent else None,
                subsequent_visit_date=subsequent["visit_date"] if subsequent else None,
                observation=obs,
            )
        )

    return InterventionGapReport(
        patient_id=patient_id,
        total_interventions=len(interventions),
        pending_count=pending_count,
        completed_count=completed_count,
        missing_outcome_count=missing_outcome_count,
        pending_before_subsequent_visit_count=pending_before_visit,
        completed_before_subsequent_visit_count=completed_before_visit,
        gaps=gaps,
        notice=(
            "Observed care coordination timing only. A pending intervention before a subsequent "
            "visit does not establish causality."
        ),
    )


def _analyze_predictions(
    patient_id: str,
    predictions: list[dict],
) -> PredictionHistoryReport:
    ordered = sorted(predictions, key=lambda p: _iso_str(p.get("created_at")))
    items: list[PredictionHistoryItem] = []
    prev_prob: float | None = None
    prev_cat: str | None = None
    category_changes = 0

    for p in ordered:
        prob = float(p["probability"])
        cat = _risk_category(prob)
        if prev_prob is None:
            change_label = "baseline"
        else:
            diff_pct = round((prob - prev_prob) * 100)
            if diff_pct > 0:
                change_label = f"increased (+{diff_pct}%)"
            elif diff_pct < 0:
                change_label = f"decreased ({diff_pct}%)"
            else:
                change_label = "unchanged (0%)"

        if prev_cat is not None and cat != prev_cat:
            category_changes += 1

        items.append(
            PredictionHistoryItem(
                prediction_id=str(p["id"]),
                visit_id=p.get("visit_id"),
                probability=prob,
                risk_category=cat,
                risk_change_from_previous=change_label,
                model_name=str(p.get("model_name") or MODEL_NAME),
                model_version=str(p.get("model_version") or MODEL_VERSION),
                created_at=_iso_str(p["created_at"]),
            )
        )
        prev_prob = prob
        prev_cat = cat

    latest_prob = items[-1].probability if items else None
    latest_cat = items[-1].risk_category if items else None
    previous_prob = items[-2].probability if len(items) >= 2 else None

    return PredictionHistoryReport(
        patient_id=patient_id,
        total_predictions=len(items),
        latest_probability=latest_prob,
        latest_risk_category=latest_cat,
        previous_probability=previous_prob,
        risk_category_changes=category_changes,
        items=items,
        notice=(
            "Predicted readmission probabilities are synthetic-model estimates and are "
            "distinct from actual recorded hospital readmissions."
        ),
    )


def _build_journey_timeline(
    visits: list[dict],
    predictions: list[dict],
    interventions: list[dict],
    feedback: list[dict],
) -> list[JourneyEvent]:
    events: list[JourneyEvent] = []

    for v in visits:
        events.append(
            JourneyEvent(
                event_type="visit",
                title=f"Visit #{v['visit_number']} ({str(v.get('admission_status') or 'admitted').replace('_', ' ')})",
                description=f"{v.get('department') or 'General'} · {v.get('reason_for_visit', '')}",
                timestamp=f"{v['visit_date']}T08:00:00+00:00",
                source_collection="patient_visits",
                record_id=v["visit_id"],
                visit_id=v["visit_id"],
            )
        )
        if v.get("discharge_date"):
            events.append(
                JourneyEvent(
                    event_type="discharge",
                    title=f"Visit #{v['visit_number']} discharge",
                    description=f"Disposition: {str(v.get('discharge_disposition') or 'recorded').replace('_', ' ')}",
                    timestamp=f"{v['discharge_date']}T16:00:00+00:00",
                    source_collection="patient_visits",
                    record_id=v["visit_id"],
                    visit_id=v["visit_id"],
                )
            )

    for p in predictions:
        pct = round(float(p["probability"]) * 100)
        events.append(
            JourneyEvent(
                event_type="prediction",
                title=f"Risk prediction ({pct}%)",
                description=f"{p.get('model_name', MODEL_NAME)} v{p.get('model_version', MODEL_VERSION)}",
                timestamp=_iso_str(p["created_at"]),
                source_collection="prediction_results",
                record_id=str(p["id"]),
                visit_id=p.get("visit_id"),
            )
        )

    for it in interventions:
        events.append(
            JourneyEvent(
                event_type="intervention_assigned",
                title=f"Intervention assigned: {str(it.get('intervention_type') or '').replace('_', ' ')}",
                description=f"Status: {it.get('status', 'pending')}",
                timestamp=_iso_str(it["created_at"]),
                source_collection="interventions",
                record_id=str(it["id"]),
            )
        )
        if it.get("completion_date"):
            events.append(
                JourneyEvent(
                    event_type="intervention_completed",
                    title="Intervention completed",
                    description=f"Outcome: {str(it.get('outcome') or 'not recorded').replace('_', ' ')}",
                    timestamp=f"{it['completion_date']}T12:00:00+00:00",
                    source_collection="interventions",
                    record_id=str(it["id"]),
                )
            )

    for fb in feedback:
        events.append(
            JourneyEvent(
                event_type="clinician_review",
                title=f"Clinician review ({str(fb.get('category') or '').replace('_', ' ')})",
                description=f"Status: {fb.get('review_status', 'reviewed')}",
                timestamp=_iso_str(fb["created_at"]),
                source_collection="prediction_feedback",
                record_id=str(fb.get("id") or ""),
            )
        )

    events.sort(key=lambda e: e.timestamp)
    return events


def _build_pattern_observations(
    visit_details: list[VisitReadmissionDetail],
    conditions: ConditionPatternReport,
    gaps: InterventionGapReport,
    predictions: PredictionHistoryReport,
) -> list[PatternObservation]:
    observations: list[PatternObservation] = []

    if len(visit_details) >= 2:
        observations.append(
            PatternObservation(
                pattern_type="repeated_hospital_visits",
                description=(
                    f"Repeated visit pattern observed: {len(visit_details)} distinct hospital "
                    f"visits recorded ({len(visit_details) - 1} subsequent visits)."
                ),
                supporting_event_count=len(visit_details),
                relevant_visit_ids=[v.visit_id for v in visit_details],
                relevant_dates=[v.visit_date for v in visit_details],
                calculation_method="Count of unique encounter documents in patient_visits ordered by visit_date.",
                evidence_limitations="Includes all recorded encounter types; does not imply all visits were inpatient readmissions.",
            )
        )

    readm_visits = [
        v for v in visit_details if v.readmission_classification == "readmission_30d"
    ]
    if readm_visits:
        observations.append(
            PatternObservation(
                pattern_type="qualifying_30d_readmission",
                description=(
                    f"{len(readm_visits)} qualifying inpatient admission(s) occurred within the "
                    "30-day window following a prior inpatient discharge."
                ),
                supporting_event_count=len(readm_visits),
                relevant_visit_ids=[v.visit_id for v in readm_visits],
                relevant_dates=[v.visit_date for v in readm_visits],
                calculation_method="Date difference between qualifying inpatient admission and most recent prior inpatient discharge_date.",
                evidence_limitations="Excludes outpatient, normal_visit, follow_up, observation, telehealth, and records lacking discharge dates.",
            )
        )

    for cond in conditions.conditions:
        if cond.is_recurring:
            observations.append(
                PatternObservation(
                    pattern_type="recurring_recorded_condition",
                    description=(
                        f"{cond.visit_count} visits with the same recorded condition "
                        f"('{cond.condition}') were identified in the patient's history."
                    ),
                    supporting_event_count=cond.visit_count,
                    relevant_visit_ids=cond.visit_ids,
                    relevant_dates=[
                        d for d in [cond.first_recorded_date, cond.latest_recorded_date] if d
                    ],
                    calculation_method="Exact grouping of non-empty recorded disease_type values across patient_visits.",
                    evidence_limitations="Based on synthetic categorical labels only; not a clinical diagnosis.",
                )
            )

    if gaps.pending_before_subsequent_visit_count > 0:
        pending_items = [
            g for g in gaps.gaps if g.gap_category == "pending_before_subsequent_visit"
        ]
        observations.append(
            PatternObservation(
                pattern_type="pending_intervention_before_visit",
                description=(
                    f"{gaps.pending_before_subsequent_visit_count} intervention(s) remained pending "
                    "before a subsequent hospital visit (observed care coordination gap)."
                ),
                supporting_event_count=len(pending_items),
                relevant_visit_ids=[
                    g.subsequent_visit_id for g in pending_items if g.subsequent_visit_id
                ],
                relevant_dates=[
                    g.subsequent_visit_date for g in pending_items if g.subsequent_visit_date
                ],
                calculation_method="Comparison of pending/in_progress intervention created_at against subsequent visit_date.",
                evidence_limitations="Temporal sequence only; pending status does not prove causation of the subsequent visit.",
            )
        )

    if gaps.missing_outcome_count > 0:
        observations.append(
            PatternObservation(
                pattern_type="missing_intervention_outcome",
                description=(
                    f"{gaps.missing_outcome_count} non-cancelled intervention(s) do not have a "
                    "recorded follow-up outcome."
                ),
                supporting_event_count=gaps.missing_outcome_count,
                relevant_visit_ids=[],
                relevant_dates=[],
                calculation_method="Count of non-cancelled interventions where outcome is null or empty.",
                evidence_limitations="Missing outcomes may reflect pending workflow entry rather than lack of contact.",
            )
        )

    if predictions.risk_category_changes > 0:
        observations.append(
            PatternObservation(
                pattern_type="prediction_risk_shift",
                description=(
                    f"Model-estimated risk category changed {predictions.risk_category_changes} time(s) "
                    f"across {predictions.total_predictions} stored predictions."
                ),
                supporting_event_count=predictions.total_predictions,
                relevant_visit_ids=[
                    p.visit_id for p in predictions.items if p.visit_id
                ],
                relevant_dates=[p.created_at[:10] for p in predictions.items],
                calculation_method="Chronological comparison of stored prediction_results risk_category transitions.",
                evidence_limitations="Predictions estimate probability using synthetic features and do not record actual readmissions.",
            )
        )

    return observations


def get_patient_repeat_visit_intelligence(
    patient_id: str,
    actor_id: str,
    readmission_window_days: int = 30,
    log_audit: bool = True,
) -> RepeatVisitIntelligenceResponse:
    sources = fetch_patient_journey_sources(patient_id)
    if sources is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    patient = sources["patient"]
    visits = sources["visits"]
    predictions = sources["predictions"]
    interventions = sources["interventions"]
    feedback = sources["feedback"]

    visit_details, intervals = _classify_visits(
        visits, readmission_window_days=readmission_window_days
    )
    conditions = _analyze_conditions(patient_id, visits)
    gaps = _analyze_intervention_gaps(patient_id, visits, interventions)
    pred_history = _analyze_predictions(patient_id, predictions)
    timeline = _build_journey_timeline(visits, predictions, interventions, feedback)
    observations = _build_pattern_observations(
        visit_details, conditions, gaps, pred_history
    )

    total_visits = len(visit_details)
    total_admissions = sum(
        1 for v in visit_details if v.admission_status in QUALIFYING_INPATIENT_STATUSES
    )
    recorded_readmissions = sum(
        1 for v in visit_details if v.readmission_classification == "readmission_30d"
    )
    undetermined_readmissions = sum(
        1
        for v in visit_details
        if v.readmission_classification == "undetermined_missing_dates"
    )
    avg_interval = (
        round(sum(intervals) / len(intervals), 1) if intervals else None
    )
    most_recent_visit = visit_details[-1].visit_date if visit_details else None
    discharged_dates = [v.discharge_date for v in visit_details if v.discharge_date]
    prev_discharge = discharged_dates[-1] if discharged_dates else None

    stats = RepeatVisitStatistics(
        total_hospital_visits=total_visits,
        total_admissions=total_admissions,
        subsequent_visits=max(0, total_visits - 1),
        recorded_readmissions=recorded_readmissions,
        readmission_window_days=readmission_window_days,
        undetermined_readmissions=undetermined_readmissions,
        distinct_recorded_conditions=conditions.distinct_conditions,
        average_visit_interval_days=avg_interval,
        most_recent_visit_date=most_recent_visit,
        previous_discharge_date=prev_discharge,
        completed_interventions=gaps.completed_count,
        pending_interventions=gaps.pending_count,
        total_predictions=pred_history.total_predictions,
    )

    if log_audit:
        log_audit_event(
            event_type="repeat_visit_intelligence_viewed",
            resource_type="patient_visits",
            resource_id=patient_id,
            status="success",
            metadata={
                "actor_id": actor_id,
                "readmission_window_days": readmission_window_days,
                "total_visits": total_visits,
            },
        )

    return RepeatVisitIntelligenceResponse(
        patient_id=patient_id,
        patient_name=patient.get("patient_name"),
        readmission_window_days=readmission_window_days,
        statistics=stats,
        visit_classifications=visit_details,
        condition_patterns=conditions,
        intervention_gaps=gaps,
        prediction_history=pred_history,
        journey_timeline=timeline,
        pattern_observations=observations,
        readmission_definition=(
            f"A {readmission_window_days}-day readmission is counted only when a qualifying "
            "inpatient admission ('admitted' or 'discharged') occurs within 0 to "
            f"{readmission_window_days} days after a prior qualifying inpatient discharge_date. "
            "Outpatient, normal_visit, follow_up, observation, telehealth, and missing-date "
            "encounters are excluded."
        ),
        synthetic_data=True,
        notice=(
            "Synthetic-data Repeat-Visit Pattern Intelligence. Observations describe recorded "
            "workflow timing and patterns only; they do not establish causality or clinical diagnosis."
        ),
    )


def get_repeat_visit_analytics_overview(
    actor_id: str,
    search: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    condition: str | None = None,
    min_visits: int = 1,
    readmission_window_days: int = 30,
    intervention_status: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> RepeatVisitAnalyticsOverviewResponse:
    grouped = fetch_all_visits_grouped_by_patient(
        start_date=start_date,
        end_date=end_date,
        condition=condition,
    )
    patient_ids = [row["_id"] for row in grouped]
    names_map = fetch_patient_names_map(patient_ids)
    interventions_map = fetch_interventions_for_patients(patient_ids)
    preds_map = fetch_latest_predictions_for_patients(patient_ids)

    freq_buckets: dict[str, int] = {"1 visit": 0, "2 visits": 0, "3+ visits": 0}
    condition_counts: dict[str, int] = {}
    monthly_counts: dict[str, int] = {}
    timeline_buckets: dict[str, int] = {
        "0-7 days": 0,
        "8-14 days": 0,
        "15-30 days": 0,
        "31+ days": 0,
    }
    gap_totals = {
        "pending_before_subsequent_visit": 0,
        "completed_before_subsequent_visit": 0,
        "missing_outcome": 0,
    }

    patients_with_visits = 0
    patients_with_multiple_visits = 0
    total_visits_in_scope = 0
    total_subsequent_visits = 0
    confirmed_qualifying_readmissions = 0
    undetermined_encounters = 0
    patients_with_pending_gaps = 0
    drilldown_rows: list[PatientDrilldownRow] = []

    search_term = (search or "").strip().lower()
    for row in grouped:
        pid = row["_id"]
        pname = names_map.get(pid) or row.get("patient_name") or ""
        if search_term and search_term not in pid.lower() and search_term not in pname.lower():
            continue
        visits = row["visits"]
        if len(visits) < min_visits:
            continue

        interventions = interventions_map.get(pid, [])
        if intervention_status:
            if not any(it.get("status") == intervention_status for it in interventions):
                continue

        patients_with_visits += 1
        if len(visits) >= 2:
            patients_with_multiple_visits += 1

        if len(visits) == 1:
            freq_buckets["1 visit"] += 1
        elif len(visits) == 2:
            freq_buckets["2 visits"] += 1
        else:
            freq_buckets["3+ visits"] += 1

        total_visits_in_scope += len(visits)
        total_subsequent_visits += max(0, len(visits) - 1)

        details, _ = _classify_visits(visits, readmission_window_days=readmission_window_days)
        qual_readms = 0
        for d in details:
            month_key = d.visit_date[:7]
            if len(month_key) == 7:
                monthly_counts[month_key] = monthly_counts.get(month_key, 0) + 1
            if d.readmission_classification == "readmission_30d":
                qual_readms += 1
            elif d.readmission_classification == "undetermined_missing_dates":
                undetermined_encounters += 1
            if d.days_since_previous_discharge is not None and d.days_since_previous_discharge >= 0:
                days = d.days_since_previous_discharge
                if days <= 7:
                    timeline_buckets["0-7 days"] += 1
                elif days <= 14:
                    timeline_buckets["8-14 days"] += 1
                elif days <= 30:
                    timeline_buckets["15-30 days"] += 1
                else:
                    timeline_buckets["31+ days"] += 1

        confirmed_qualifying_readmissions += qual_readms

        cond_report = _analyze_conditions(pid, visits)
        for c in cond_report.conditions:
            if c.is_recurring:
                condition_counts[c.condition] = (
                    condition_counts.get(c.condition, 0) + c.visit_count
                )

        gap_report = _analyze_intervention_gaps(pid, visits, interventions)
        gap_totals["pending_before_subsequent_visit"] += (
            gap_report.pending_before_subsequent_visit_count
        )
        gap_totals["completed_before_subsequent_visit"] += (
            gap_report.completed_before_subsequent_visit_count
        )
        gap_totals["missing_outcome"] += gap_report.missing_outcome_count
        if gap_report.pending_before_subsequent_visit_count > 0:
            patients_with_pending_gaps += 1

        drilldown_rows.append(
            PatientDrilldownRow(
                patient_id=pid,
                patient_name=names_map.get(pid) or row.get("patient_name"),
                total_visits=len(visits),
                subsequent_visits=max(0, len(visits) - 1),
                qualifying_readmissions=qual_readms,
                latest_visit_date=details[-1].visit_date if details else None,
                most_common_condition=(
                    cond_report.conditions[0].condition if cond_report.conditions else None
                ),
                pending_before_subsequent_visit=gap_report.pending_before_subsequent_visit_count,
                missing_outcome_interventions=gap_report.missing_outcome_count,
                latest_risk_probability=preds_map.get(pid),
            )
        )

    drilldown_rows.sort(
        key=lambda r: (-r.total_visits, -(r.qualifying_readmissions), r.patient_id)
    )
    total_matching = len(drilldown_rows)
    paged_rows = drilldown_rows[skip : skip + limit]

    log_audit_event(
        event_type="repeat_visit_overview_viewed",
        resource_type="patient_visits",
        status="success",
        metadata={
            "actor_id": actor_id,
            "min_visits": min_visits,
            "readmission_window_days": readmission_window_days,
            "matching_patients": total_matching,
        },
    )

    return RepeatVisitAnalyticsOverviewResponse(
        readmission_window_days=readmission_window_days,
        patients_with_visits=patients_with_visits,
        patients_with_multiple_visits=patients_with_multiple_visits,
        total_visits_in_scope=total_visits_in_scope,
        total_subsequent_visits=total_subsequent_visits,
        confirmed_qualifying_readmissions=confirmed_qualifying_readmissions,
        undetermined_encounters=undetermined_encounters,
        patients_with_pending_intervention_gaps=patients_with_pending_gaps,
        visit_frequency_distribution=[
            {"label": k, "count": v} for k, v in freq_buckets.items()
        ],
        repeated_conditions=[
            {"condition": k, "visit_count": v}
            for k, v in sorted(condition_counts.items(), key=lambda kv: -kv[1])[:10]
        ],
        intervention_gap_breakdown=[
            {"category": k, "count": v} for k, v in gap_totals.items()
        ],
        visit_trends_by_month=[
            {"month": k, "visit_count": v}
            for k, v in sorted(monthly_counts.items())
        ],
        readmission_timeline_buckets=[
            {"bucket": k, "count": v} for k, v in timeline_buckets.items()
        ],
        denominator_definitions={
            "patients_with_multiple_visits": "Distinct patients in patient_visits with >= 2 recorded visits matching active filters.",
            "total_subsequent_visits": "Sum of (visits - 1) across all matching patients with >= 1 visit.",
            "confirmed_qualifying_readmissions": f"Qualifying inpatient admissions ('admitted' or 'discharged') within 0–{readmission_window_days} days of a prior qualifying inpatient discharge_date.",
            "patients_with_pending_intervention_gaps": "Matching patients with >= 1 pending/in-progress intervention created on or before a subsequent visit_date.",
        },
        total_matching_patients=total_matching,
        limit=limit,
        skip=skip,
        patients=paged_rows,
        synthetic_data=True,
        notice=(
            "Analytics reflect synthetic records in patient_visits, interventions, and "
            "prediction_results. Predictions are excluded from actual readmission counts."
        ),
    )
