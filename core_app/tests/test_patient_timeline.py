from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core_app.models import (
    Appointment,
    DiagnosticReport,
    DoctorProfile,
    Medication,
    MedicationLog,
    Patient,
    PatientCaseSheetNote,
    PatientSymptomEntry,
    PatientVital,
)


class PatientHealthTimelineTests(TestCase):
    def setUp(self):
        self.doctor_user = User.objects.create_user(
            username="timeline_doctor",
            password="Password123!",
        )
        self.doctor = DoctorProfile.objects.create(user=self.doctor_user)
        self.patient = Patient.objects.create(
            doctor=self.doctor,
            name="Timeline Patient",
            age=46,
            phone="919876543210",
        )

    def test_patient_detail_shows_recent_events_in_reverse_chronological_order(self):
        today = timezone.localdate()
        PatientVital.objects.create(
            patient=self.patient,
            systolic_bp=120,
            diastolic_bp=80,
            heart_rate=72,
            blood_sugar=100,
            spo2_level=98,
        )
        MedicationLog.objects.create(patient=self.patient, morning_dose=True)
        Medication.objects.create(
            patient=self.patient,
            prescribed_by=self.doctor,
            medicine_name="Example Medicine",
            dosage="10 mg",
            timing="Morning",
            last_refilled_date=today - timedelta(days=1),
            pharmacy_status="IN_STOCK",
        )
        Appointment.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            scheduled_date=today + timedelta(days=2),
            scheduled_time=time(10, 30),
            reason="Routine review",
        )
        DiagnosticReport.objects.create(
            patient=self.patient,
            report_file="diagnostic_reports/timeline-sample.pdf",
            summary="Sample report summary",
        )
        PatientCaseSheetNote.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            clinical_impression="Patient is stable.",
            recommended_action="Continue monitoring.",
        )
        PatientSymptomEntry.objects.create(
            patient=self.patient,
            symptom="Headache",
            severity=4,
            notes="Started this morning.",
        )
        self.client.force_login(self.doctor_user)

        response = self.client.get(
            reverse("patient_detail", args=[self.patient.pk])
        )

        self.assertEqual(response.status_code, 200)
        events = response.context["patient_timeline"]
        event_types = {event["type"] for event in events}
        self.assertEqual(
            event_types,
            {
                "vital",
                "medication_log",
                "prescription",
                "refill",
                "appointment",
                "report",
                "clinical_note",
                "symptom",
            },
        )
        timestamps = [event["occurred_at"] for event in events]
        self.assertEqual(timestamps, sorted(timestamps, reverse=True))
        self.assertContains(response, "Patient Health Timeline")
        self.assertContains(response, "Sample report summary")
        self.assertContains(response, "Patient is stable.")
        self.assertContains(response, "Headache")
        self.assertContains(response, "Morning: marked taken")

    def test_other_doctor_cannot_view_patient_timeline(self):
        other_user = User.objects.create_user(
            username="other_timeline_doctor",
            password="Password123!",
        )
        DoctorProfile.objects.create(user=other_user)
        self.client.force_login(other_user)

        response = self.client.get(
            reverse("patient_detail", args=[self.patient.pk])
        )

        self.assertEqual(response.status_code, 404)
