from django.contrib.auth.models import User
from django.test import TestCase

from core_app.models import DoctorProfile, Patient, PatientThreshold


class PatientThresholdWorkflowTests(TestCase):
    def setUp(self):
        self.doctor_user = User.objects.create_user(
            username='threshold_doctor',
            password='Password123!',
        )
        self.doctor = DoctorProfile.objects.create(user=self.doctor_user)
        self.patient = Patient.objects.create(
            doctor=self.doctor,
            name='Threshold Patient',
            age=40,
            phone='919876543210',
        )
        self.client.force_login(self.doctor_user)

    def test_doctor_can_save_patient_threshold_targets(self):
        response = self.client.post(
            f'/doctor/patient/{self.patient.id}/thresholds/',
            {
                'min_systolic_bp': '95',
                'max_systolic_bp': '135',
                'min_diastolic_bp': '65',
                'max_diastolic_bp': '85',
                'min_blood_sugar': '75',
                'max_blood_sugar': '160',
                'min_spo2': '92',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response['Location'],
            f'/doctor/patient/{self.patient.id}/case-sheet/',
        )
        thresholds = PatientThreshold.objects.get(patient=self.patient)
        self.assertEqual(thresholds.min_systolic_bp, 95)
        self.assertEqual(thresholds.max_systolic_bp, 135)
        self.assertEqual(thresholds.min_blood_sugar, 75)
        self.assertEqual(thresholds.max_blood_sugar, 160)
        self.assertEqual(thresholds.min_spo2, 92)

    def test_inverted_threshold_range_is_not_saved(self):
        response = self.client.post(
            f'/doctor/patient/{self.patient.id}/thresholds/',
            {
                'min_systolic_bp': '140',
                'max_systolic_bp': '90',
                'min_diastolic_bp': '60',
                'max_diastolic_bp': '90',
                'min_blood_sugar': '70',
                'max_blood_sugar': '180',
                'min_spo2': '90',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(PatientThreshold.objects.filter(patient=self.patient).exists())