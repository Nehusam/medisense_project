from datetime import time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core_app.models import DoctorProfile, Medication, Patient


class DoctorPatientOnboardingTests(TestCase):
    def setUp(self):
        self.doctor_user = User.objects.create_user(
            username="onboarding_doctor",
            password="DoctorPassword123!",
        )
        self.doctor = DoctorProfile.objects.create(user=self.doctor_user)
        self.client.force_login(self.doctor_user)

    def valid_payload(self, **overrides):
        payload = {
            "name": "Alex Example",
            "username": "alex_example_1",
            "email": "alex@example.com",
            "age": "42",
            "phone": "919876543210",
            "condition": "diabetes",
            "temporary_password": "G7!mQ2#vL9pR",
            "initial_medication_name": "Example medicine",
            "initial_medication_dosage": "10 mg",
            "initial_medication_timing": "Morning",
            "initial_medication_schedule_type": "BEFORE_MEAL",
            "initial_medication_time": "",
        }
        payload.update(overrides)
        return payload

    def test_doctor_creates_assigned_patient_and_initial_meal_schedule(self):
        response = self.client.post(
            reverse("create_patient_account"), self.valid_payload()
        )

        self.assertRedirects(response, reverse("doctor_dashboard"))
        patient = Patient.objects.get(user__username="alex_example_1")
        self.assertEqual(patient.doctor, self.doctor)
        self.assertEqual(patient.condition, "diabetes")
        self.assertTrue(patient.must_change_password)
        self.assertTrue(patient.user.check_password("G7!mQ2#vL9pR"))
        medication = Medication.objects.get(patient=patient)
        self.assertEqual(medication.dose_schedule_type, "BEFORE_MEAL")
        self.assertEqual(medication.timing, "Morning")
        self.assertIsNone(medication.scheduled_time)

    def test_fixed_time_schedule_requires_a_clock_time(self):
        response = self.client.post(
            reverse("create_patient_account"),
            self.valid_payload(initial_medication_schedule_type="FIXED_TIME"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="alex_example_1").exists())
        self.assertContains(response, "Enter the prescribed fixed time.")

    def test_fixed_time_is_saved_with_initial_prescription(self):
        response = self.client.post(
            reverse("create_patient_account"),
            self.valid_payload(
                initial_medication_schedule_type="FIXED_TIME",
                initial_medication_time="08:30",
            ),
        )

        self.assertRedirects(response, reverse("doctor_dashboard"))
        patient = Patient.objects.get(user__username="alex_example_1")
        medication = Medication.objects.get(patient=patient)
        self.assertEqual(medication.dose_schedule_type, "FIXED_TIME")
        self.assertEqual(medication.scheduled_time, time(8, 30))

    def test_doctor_can_create_patient_without_initial_prescription(self):
        response = self.client.post(
            reverse("create_patient_account"),
            self.valid_payload(
                initial_medication_name="",
                initial_medication_dosage="",
                initial_medication_timing="",
                initial_medication_schedule_type="",
                initial_medication_time="",
            ),
        )

        self.assertRedirects(response, reverse("doctor_dashboard"))
        patient = Patient.objects.get(user__username="alex_example_1")
        self.assertFalse(Medication.objects.filter(patient=patient).exists())

    def test_non_doctor_cannot_create_patient_accounts(self):
        patient_user = User.objects.create_user(
            username="existing_patient",
            password="PatientPassword123!",
        )
        Patient.objects.create(
            user=patient_user,
            name="Existing Patient",
            age=30,
            phone="919800000000",
        )
        self.client.force_login(patient_user)

        response = self.client.get(reverse("create_patient_account"))

        self.assertEqual(response.status_code, 403)

    def test_first_login_forces_password_change_until_completed(self):
        patient_user = User.objects.create_user(
            username="forced_reset_patient",
            password="TemporaryPassword123!",
        )
        patient = Patient.objects.create(
            user=patient_user,
            doctor=self.doctor,
            name="Forced Reset Patient",
            age=35,
            phone="919800000001",
            must_change_password=True,
        )

        login_response = self.client.post(
            reverse("login"),
            {
                "username": patient_user.username,
                "password": "TemporaryPassword123!",
                "next": reverse("doctor_dashboard"),
            },
        )
        self.assertRedirects(
            login_response,
            reverse("initial_password_change"),
            fetch_redirect_response=False,
        )
        blocked_response = self.client.get(reverse("patient_dashboard"))
        self.assertRedirects(
            blocked_response,
            reverse("initial_password_change"),
            fetch_redirect_response=False,
        )

        change_response = self.client.post(
            reverse("initial_password_change"),
            {
                "old_password": "TemporaryPassword123!",
                "new_password1": "N3w!SecurePassword928",
                "new_password2": "N3w!SecurePassword928",
            },
        )

        self.assertRedirects(change_response, reverse("patient_dashboard"))
        patient.refresh_from_db()
        patient_user.refresh_from_db()
        self.assertFalse(patient.must_change_password)
        self.assertTrue(patient_user.check_password("N3w!SecurePassword928"))
        self.assertEqual(self.client.get(reverse("patient_dashboard")).status_code, 200)
