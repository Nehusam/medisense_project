from datetime import date, time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from django.urls import reverse

from core_app.ml_features import (
    build_patient_behavioral_features,
    calculate_adherence_risk,
)
from core_app.models import (
    AIRiskAssessment,
    Appointment,
    DoctorProfile,
    Medication,
    MedicationDoseLog,
    Patient,
    PatientVital,
)


class PatientBehavioralFeatureTests(TestCase):
    def setUp(self):
        doctor_user = User.objects.create_user(username="feature_doctor")
        self.doctor = DoctorProfile.objects.create(user=doctor_user)
        self.patient = Patient.objects.create(
            doctor=self.doctor,
            name="Feature Patient",
            age=30,
            phone="919876543210",
        )

    def create_medication(self, **overrides):
        values = {
            "patient": self.patient,
            "prescribed_by": self.doctor,
            "medicine_name": "Example",
            "dosage": "1 tablet",
            "timing": "Morning and Evening",
        }
        values.update(overrides)
        return Medication.objects.create(**values)

    def create_dose_log(self, medication, log_date, dose_slot):
        return MedicationDoseLog.objects.create(
            medication=medication,
            dose_date=log_date,
            dose_slot=dose_slot,
        )

    def test_patient_without_prescriptions_defaults_to_full_adherence(self):
        features = build_patient_behavioral_features(
            self.patient, today=date(2026, 6, 10), lookback_days=3
        )

        self.assertEqual(features["dose_adherence_rate"], 1.0)
        self.assertEqual(features["missed_streak"], 0)
        self.assertEqual(features["age"], 30)

    def test_adherence_uses_prescribed_slots_and_missing_days_count_as_missed(self):
        today = date(2026, 6, 10)
        medication = self.create_medication()
        self.create_dose_log(medication, today, "MORNING")
        self.create_dose_log(medication, today - timedelta(days=1), "MORNING")
        self.create_dose_log(medication, today - timedelta(days=1), "EVENING")

        features = build_patient_behavioral_features(
            self.patient, today=today, lookback_days=3
        )

        # Three of six expected doses were logged as taken; today is incomplete.
        self.assertEqual(features["dose_adherence_rate"], 0.5)
        self.assertEqual(features["missed_streak"], 1)

    def test_refill_latency_and_cancelled_appointments_are_reported(self):
        today = timezone.localdate()
        self.create_medication(
            timing="Morning",
            refill_due_date=today - timedelta(days=4),
            pharmacy_status="OVERDUE",
        )
        Appointment.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            scheduled_date=today,
            scheduled_time=time(9, 0),
            status="CANCELLED",
        )
        Appointment.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            scheduled_date=today + timedelta(days=1),
            scheduled_time=time(9, 0),
            status="COMPLETED",
        )

        features = build_patient_behavioral_features(self.patient, today=today)

        self.assertEqual(features["refill_latency_days"], 4)
        self.assertEqual(features["cancelled_appointments"], 1)

    def test_vital_deviation_is_normalized_and_averages_assessment_score(self):
        today = timezone.localdate()
        vital = PatientVital.objects.create(
            patient=self.patient,
            systolic_bp=165,
            diastolic_bp=80,
            heart_rate=80,
            blood_sugar=100,
            spo2_level=98,
        )
        AIRiskAssessment.objects.create(
            vital=vital,
            risk_score=0.8,
            risk_level="HIGH",
        )

        features = build_patient_behavioral_features(self.patient, today=today)

        # Systolic deviation is 25 / (140 - 90) = 0.5; averaged over five
        # vital measures it is 0.1, then averaged with the 0.8 assessment.
        self.assertEqual(features["vital_deviation_score"], 0.45)

    def test_invalid_lookback_window_is_rejected(self):
        with self.assertRaises(ValueError):
            build_patient_behavioral_features(
                self.patient, today=date(2026, 6, 10), lookback_days=0
            )

    def test_risk_heuristic_uses_documented_weights_and_tiers(self):
        moderate = calculate_adherence_risk(
            {
                "dose_adherence_rate": 0.5,
                "missed_streak": 15,
                "vital_deviation_score": 0.5,
            },
            lookback_days=30,
        )
        low = calculate_adherence_risk(
            {
                "dose_adherence_rate": 1.0,
                "missed_streak": 0,
                "vital_deviation_score": 0.0,
            }
        )
        high = calculate_adherence_risk(
            {
                "dose_adherence_rate": 0.0,
                "missed_streak": 30,
                "vital_deviation_score": 0.0,
            }
        )

        self.assertEqual(moderate, {"score": 50, "level": "MODERATE"})
        self.assertEqual(low, {"score": 0, "level": "LOW"})
        self.assertEqual(high, {"score": 80, "level": "HIGH"})

    def test_doctor_patient_detail_renders_risk_estimate(self):
        self.client.force_login(self.doctor.user)

        response = self.client.get(
            reverse("patient_detail", args=[self.patient.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["behavioral_features"]["adherence_risk_score"], 0
        )
        self.assertContains(response, "Adherence Risk Estimate")
        self.assertContains(response, "not clinically validated")
