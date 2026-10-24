from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from core_app.models import Medication, Patient


class DailyMedicineReminderTests(TestCase):
    def setUp(self):
        self.patient_user = User.objects.create_user(
            username='reminder_patient',
            password='Password123!',
        )
        self.patient = Patient.objects.create(
            user=self.patient_user,
            name='Reminder Patient',
            age=35,
            phone='919876543210',
        )
        self.medication = Medication.objects.create(
            patient=self.patient,
            medicine_name='Metformin',
            dosage='500mg',
            timing='Morning',
        )
        self.client.force_login(self.patient_user)

    def test_pending_medicine_shows_take_action_and_reminder(self):
        response = self.client.get('/patient/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Daily Pill Checklist')
        self.assertContains(response, 'Metformin')
        self.assertContains(response, '500mg')
        self.assertContains(response, 'Morning')
        self.assertContains(response, 'Take Pill')
        self.assertContains(response, 'function triggerPillReminder')
        self.assertContains(response, 'Medicine Reminder!')

    def test_medicine_taken_today_shows_completed_state(self):
        self.medication.is_taken_today = True
        self.medication.last_taken_date = timezone.now().date()
        self.medication.save(update_fields=['is_taken_today', 'last_taken_date'])

        response = self.client.get('/patient/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Taken Today')
        self.assertNotContains(response, 'Take Pill')