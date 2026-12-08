from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from core_app.models import Medication, MedicationDoseLog, Patient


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

    def test_twice_daily_medicine_records_each_dose_once(self):
        self.medication.timing = 'Morning and Evening'
        self.medication.remaining_pills = 10
        self.medication.save(update_fields=['timing', 'remaining_pills'])

        response = self.client.get('/patient/')
        self.assertContains(response, 'Take Pill · Morning')
        self.assertContains(response, 'Take Pill · Evening')

        self.client.post(
            f'/patient/medication/{self.medication.pk}/log-dose/',
            {'dose_slot': 'MORNING'},
        )
        self.medication.refresh_from_db()
        self.assertEqual(self.medication.remaining_pills, 9)
        self.assertFalse(self.medication.is_taken_today)

        # Repeating the same request does not consume another pill.
        self.client.post(
            f'/patient/medication/{self.medication.pk}/log-dose/',
            {'dose_slot': 'MORNING'},
        )
        self.assertEqual(MedicationDoseLog.objects.filter(medication=self.medication).count(), 1)
        self.medication.refresh_from_db()
        self.assertEqual(self.medication.remaining_pills, 9)

        self.client.post(
            f'/patient/medication/{self.medication.pk}/log-dose/',
            {'dose_slot': 'EVENING'},
        )
        self.medication.refresh_from_db()
        self.assertEqual(MedicationDoseLog.objects.filter(medication=self.medication).count(), 2)
        self.assertEqual(self.medication.remaining_pills, 8)
        self.assertTrue(self.medication.is_taken_today)
