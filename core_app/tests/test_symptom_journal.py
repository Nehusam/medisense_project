from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core_app.models import Patient, PatientSymptomEntry


class PatientSymptomJournalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="symptom_patient",
            password="Password123!",
        )
        self.patient = Patient.objects.create(
            user=self.user,
            name="Symptom Patient",
            age=34,
            phone="919876543210",
        )
        self.client.force_login(self.user)

    def test_patient_can_save_and_view_symptom_entry(self):
        response = self.client.post(
            reverse("log_symptom_entry"),
            {
                "symptom": "Headache",
                "severity": "6",
                "notes": "Started this afternoon",
            },
        )

        self.assertRedirects(
            response,
            reverse("patient_dashboard"),
            fetch_redirect_response=False,
        )
        entry = PatientSymptomEntry.objects.get()
        self.assertEqual(entry.patient, self.patient)
        self.assertEqual(entry.symptom, "Headache")
        self.assertEqual(entry.severity, 6)

        dashboard = self.client.get(reverse("patient_dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, "Record a symptom")
        self.assertContains(dashboard, "Headache")
        self.assertContains(dashboard, "Started this afternoon")

    def test_patient_cannot_assign_symptom_entry_to_another_patient(self):
        another_user = User.objects.create_user(
            username="another_symptom_patient",
            password="Password123!",
        )
        another_patient = Patient.objects.create(
            user=another_user,
            name="Another Patient",
            age=40,
            phone="919800000000",
        )

        self.client.post(
            reverse("log_symptom_entry"),
            {
                "symptom": "Nausea",
                "severity": "3",
                "notes": "",
                "patient": str(another_patient.pk),
            },
        )

        entry = PatientSymptomEntry.objects.get()
        self.assertEqual(entry.patient, self.patient)

    def test_invalid_symptom_entry_is_not_saved(self):
        response = self.client.post(
            reverse("log_symptom_entry"),
            {"symptom": "", "severity": "12", "notes": "Invalid"},
        )

        self.assertRedirects(
            response,
            reverse("patient_dashboard"),
            fetch_redirect_response=False,
        )
        self.assertFalse(PatientSymptomEntry.objects.exists())
        self.assertContains(
            self.client.get(reverse("patient_dashboard")),
            "Enter a symptom and select a severity from 1 to 10.",
        )

    def test_non_patient_account_cannot_create_symptom_entry(self):
        doctor_user = User.objects.create_user(
            username="symptom_doctor",
            password="Password123!",
        )
        self.client.force_login(doctor_user)

        response = self.client.post(
            reverse("log_symptom_entry"),
            {"symptom": "Dizziness", "severity": "4"},
        )

        self.assertRedirects(response, reverse("patient_dashboard"))
        self.assertFalse(PatientSymptomEntry.objects.exists())
