import datetime
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.utils import timezone
from core_app.models import Patient, DoctorProfile, Medication

class MedicationDailyIntakeTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='testpatient',
            email='patient@test.com',
            password='Password123!',
            first_name='John',
            last_name='Doe'
        )
        self.doctor_user = User.objects.create_user(
            username='testdoctor',
            email='doctor@test.com',
            password='Password123!',
            first_name='Dr',
            last_name='Smith',
            is_staff=True
        )
        self.doctor = DoctorProfile.objects.create(user=self.doctor_user)
        self.patient = Patient.objects.create(
            user=self.user,
            name='John Doe',
            age=32,
            phone='919876543210',
            doctor=self.doctor
        )
        self.medication = Medication.objects.create(
            patient=self.patient,
            prescribed_by=self.doctor,
            medicine_name='Metformin',
            dosage='500mg',
            timing='Morning'
        )

    def test_single_click_intake_today(self):
        self.client.login(username='testpatient', password='Password123!')
        today = timezone.now().date()

        # Initial state: not taken
        self.assertFalse(self.medication.is_taken_today)
        self.assertIsNone(self.medication.last_taken_date)
        self.assertFalse(self.medication.is_taken_for_today)

        # 1. Click to take medication
        response = self.client.post(f'/patient/toggle-medication/{self.medication.id}/')
        self.assertRedirects(response, '/patient/')

        self.medication.refresh_from_db()
        self.assertTrue(self.medication.is_taken_today)
        self.assertEqual(self.medication.last_taken_date, today)
        self.assertTrue(self.medication.is_taken_for_today)

        # 2. Click again on the same day - should remain taken and not toggle back to False
        response2 = self.client.post(f'/patient/toggle-medication/{self.medication.id}/')
        self.assertRedirects(response2, '/patient/')

        self.medication.refresh_from_db()
        self.assertTrue(self.medication.is_taken_today)
        self.assertEqual(self.medication.last_taken_date, today)

    def test_dynamic_reset_on_next_day(self):
        self.client.login(username='testpatient', password='Password123!')
        yesterday = timezone.now().date() - datetime.timedelta(days=1)

        # Simulate medication was taken yesterday
        self.medication.is_taken_today = True
        self.medication.last_taken_date = yesterday
        self.medication.save()

        self.assertFalse(self.medication.is_taken_for_today)

        # When patient visits the dashboard on the new day, it auto-resets
        response = self.client.get('/patient/')
        self.assertEqual(response.status_code, 200)

        self.medication.refresh_from_db()
        self.assertFalse(self.medication.is_taken_today)
        self.assertEqual(self.medication.last_taken_date, yesterday)

        # The button is re-enabled for today, so patient can take it for today
        response_take = self.client.post(f'/patient/toggle-medication/{self.medication.id}/')
        self.assertRedirects(response_take, '/patient/')

        self.medication.refresh_from_db()
        self.assertTrue(self.medication.is_taken_today)
        self.assertEqual(self.medication.last_taken_date, timezone.now().date())

    def test_pill_decrement_and_due_for_refill_transition(self):
        self.client.login(username='testpatient', password='Password123!')
        self.medication.total_quantity = 10
        self.medication.remaining_pills = 6
        self.medication.refill_due_date = timezone.now().date() + datetime.timedelta(days=6)
        self.medication.save()

        response = self.client.post(f'/patient/toggle-medication/{self.medication.id}/')
        self.assertRedirects(response, '/patient/')

        self.medication.refresh_from_db()
        self.assertEqual(self.medication.remaining_pills, 5)
        self.assertEqual(self.medication.pharmacy_status, 'DUE_FOR_REFILL')

    def test_overdue_refill_latency_and_admin_verification(self):
        today = timezone.now().date()
        self.medication.total_quantity = 30
        self.medication.remaining_pills = 2
        self.medication.refill_due_date = today - datetime.timedelta(days=4)
        self.medication.pharmacy_status = 'OVERDUE'
        self.medication.save()

        self.assertEqual(self.medication.refill_latency_days, 4)

        # Patient requests refill
        self.client.login(username='testpatient', password='Password123!')
        req_resp = self.client.post(f'/patient/request-refill/{self.medication.id}/')
        self.assertRedirects(req_resp, '/patient/')
        self.medication.refresh_from_db()
        self.assertEqual(self.medication.pharmacy_status, 'REFILL_REQUESTED')

        # Non-staff patient cannot verify pharmacy refill
        forbid_resp = self.client.post(f'/admin-dashboard/verify-refill/{self.medication.id}/')
        self.assertEqual(forbid_resp.status_code, 403)

        # Staff/admin verifies refill pickup
        self.client.login(username='testdoctor', password='Password123!')
        verify_resp = self.client.post(f'/admin-dashboard/verify-refill/{self.medication.id}/')
        self.assertRedirects(verify_resp, '/admin-dashboard/')

        self.medication.refresh_from_db()
        self.assertEqual(self.medication.remaining_pills, 30)
        self.assertEqual(self.medication.last_refilled_date, today)
        self.assertEqual(self.medication.refill_due_date, today + datetime.timedelta(days=30))
        self.assertEqual(self.medication.pharmacy_status, 'VERIFIED_DISPENSED')
        self.assertEqual(self.medication.refill_latency_days, 0)

    def test_doctor_can_delete_prescribed_medication_and_patient_dashboard_updates(self):
        # Patient cannot delete a prescribed medication
        self.client.login(username='testpatient', password='Password123!')
        patient_resp = self.client.post(f'/doctor/patient/{self.patient.id}/delete-medication/{self.medication.id}/')
        self.assertEqual(patient_resp.status_code, 404)
        self.assertTrue(Medication.objects.filter(id=self.medication.id).exists())

        # Assigned doctor deletes the medication
        self.client.login(username='testdoctor', password='Password123!')
        doc_resp = self.client.post(f'/doctor/patient/{self.patient.id}/delete-medication/{self.medication.id}/')
        self.assertRedirects(doc_resp, f'/doctor/patient/{self.patient.id}/')
        self.assertFalse(Medication.objects.filter(id=self.medication.id).exists())

        # Patient dashboard no longer shows the deleted medication
        self.client.login(username='testpatient', password='Password123!')
        dash_resp = self.client.get('/patient/')
        self.assertEqual(dash_resp.status_code, 200)
        self.assertNotContains(dash_resp, 'Metformin')
