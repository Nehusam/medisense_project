"""Behavioral feature extraction for adherence risk models.

MedicationDoseLog stores one row per medication, date, and scheduled dose slot.
The adherence estimate is therefore calculated from each prescribed medication
dose rather than a single patient-level checkbox.
"""

from datetime import timedelta

from django.utils import timezone

from .models import AIRiskAssessment, Appointment, Medication, MedicationDoseLog, PatientVital
from .medication_schedules import medication_dose_slots


FEATURE_NAMES = (
    "dose_adherence_rate",
    "missed_streak",
    "refill_latency_days",
    "cancelled_appointments",
    "vital_deviation_score",
    "age",
)

def calculate_adherence_risk(features, *, lookback_days=30):
    """Apply the roadmap's heuristic and return a 0..100 score and tier.

    This is a rule-based estimate for project use, not a clinically validated
    prediction or a probability of a health outcome.
    """
    if lookback_days < 1:
        raise ValueError("lookback_days must be at least 1")

    adherence = min(max(float(features["dose_adherence_rate"]), 0.0), 1.0)
    missed_streak = min(max(float(features["missed_streak"]) / lookback_days, 0.0), 1.0)
    vital_deviation = min(max(float(features["vital_deviation_score"]), 0.0), 1.0)

    score = (
        0.45 * (1.0 - adherence)
        + 0.35 * missed_streak
        + 0.20 * vital_deviation
    )
    score_percent = round(score * 100)
    if score_percent <= 25:
        level = "LOW"
    elif score_percent <= 59:
        level = "MODERATE"
    else:
        level = "HIGH"
    return {"score": score_percent, "level": level}


def _adherence_features(patient, today, lookback_days):
    start_date = today - timedelta(days=lookback_days - 1)
    medications = list(Medication.objects.filter(patient=patient))
    scheduled_doses = {
        (medication.pk, slot)
        for medication in medications
        for slot, _label in medication_dose_slots(medication)
    }
    if not scheduled_doses:
        return 1.0, 0

    taken_by_day = {}
    logs = MedicationDoseLog.objects.filter(
        medication__patient=patient,
        dose_date__gte=start_date,
        dose_date__lte=today,
    )
    for log in logs:
        taken_by_day.setdefault(log.dose_date, set()).add(
            (log.medication_id, log.dose_slot)
        )

    expected = lookback_days * len(scheduled_doses)
    taken = sum(len(taken_by_day.get(day, set()) & scheduled_doses) for day in (
        start_date + timedelta(days=offset) for offset in range(lookback_days)
    ))
    adherence_rate = taken / expected if expected else 1.0

    # Count consecutive calendar days through today with any prescribed dose
    # slot not yet recorded as taken.
    missed_streak = 0
    for offset in range(lookback_days):
        day = today - timedelta(days=offset)
        if scheduled_doses.issubset(taken_by_day.get(day, set())):
            break
        missed_streak += 1
    return round(adherence_rate, 4), missed_streak


def _vital_deviation_score(patient, limit):
    """Return mean normalized deviation from configured/standard vital bounds (0..1)."""
    vitals = list(
        PatientVital.objects.filter(patient=patient).select_related("patient")
        .order_by("-logged_at", "-id")[:limit]
    )
    if not vitals:
        return 0.0

    thresholds = getattr(patient, "thresholds", None)
    bounds = {
        "systolic_bp": (
            getattr(thresholds, "min_systolic_bp", 90),
            getattr(thresholds, "max_systolic_bp", 140),
        ),
        "diastolic_bp": (
            getattr(thresholds, "min_diastolic_bp", 60),
            getattr(thresholds, "max_diastolic_bp", 90),
        ),
        "blood_sugar": (
            getattr(thresholds, "min_blood_sugar", 70),
            getattr(thresholds, "max_blood_sugar", 180),
        ),
        "spo2_level": (getattr(thresholds, "min_spo2", 90), 100),
        "heart_rate": (60, 100),
    }
    scores = []
    for vital in vitals:
        component_scores = []
        for field, (minimum, maximum) in bounds.items():
            value = getattr(vital, field)
            span = max(float(maximum - minimum), 1.0)
            if value < minimum:
                deviation = (minimum - value) / span
            elif value > maximum:
                deviation = (value - maximum) / span
            else:
                deviation = 0.0
            component_scores.append(min(deviation, 1.0))
        scores.append(sum(component_scores) / len(component_scores))

    # Existing rule-based assessments contribute their normalized screening
    # score when present; they are not interpreted as calibrated probabilities.
    assessment = AIRiskAssessment.objects.filter(vital__in=vitals).order_by("-assessed_at").first()
    if assessment:
        scores.append(min(max(float(assessment.risk_score), 0.0), 1.0))
    return round(sum(scores) / len(scores), 4)


def build_patient_behavioral_features(
    patient, *, today=None, lookback_days=30, vital_limit=10
):
    """Build the six numeric behavioral features for a Patient (or patient ID).

    ``dose_adherence_rate`` and ``vital_deviation_score`` are in the 0..1
    range. Refill latency is the maximum current overdue latency among the
    patient's prescriptions. With no prescriptions, adherence defaults to 1.0
    because there are no prescribed slots to miss.
    """
    from .models import Patient

    if isinstance(patient, (int, str)):
        patient = Patient.objects.get(pk=patient)
    if lookback_days < 1:
        raise ValueError("lookback_days must be at least 1")
    if vital_limit < 1:
        raise ValueError("vital_limit must be at least 1")

    today = today or timezone.localdate()
    adherence_rate, missed_streak = _adherence_features(patient, today, lookback_days)
    medications = Medication.objects.filter(patient=patient)
    refill_latency = max((med.refill_latency_days for med in medications), default=0)

    features = {
        "dose_adherence_rate": adherence_rate,
        "missed_streak": missed_streak,
        "refill_latency_days": refill_latency,
        "cancelled_appointments": Appointment.objects.filter(
            patient=patient, status="CANCELLED"
        ).count(),
        "vital_deviation_score": _vital_deviation_score(patient, vital_limit),
        "age": patient.age,
    }
    risk = calculate_adherence_risk(features, lookback_days=lookback_days)
    features["adherence_risk_score"] = risk["score"]
    features["adherence_risk_level"] = risk["level"]
    return features
