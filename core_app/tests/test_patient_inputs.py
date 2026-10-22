from django.contrib.auth.models import User
from django.test import TestCase

from core_app.models import AIRiskAssessment, DoctorProfile, Patient, PatientThreshold, PatientVital


class PatientInputWorkflowTests(TestCase):
    def setUp(self):
        self.patient_user = User.objects.create_user(
            username='input_patient',
            password='Password123!',
        )
        self.patient = Patient.objects.create(
            user=self.patient_user,
            name='Input Patient',
            age=30,
            phone='919876543210',
        )
        self.doctor_user = User.objects.create_user(
            username='input_doctor',
            password='Password123!',
        )
        self.doctor = DoctorProfile.objects.create(user=self.doctor_user)
        self.patient.doctor = self.doctor
        self.patient.save(update_fields=['doctor'])

    def test_complete_valid_vitals_create_vital_and_assessment(self):
        self.client.force_login(self.patient_user)

        response = self.client.post('/log-vitals/', {
            'systolic_bp': '120',
            'diastolic_bp': '80',
            'heart_rate': '72',
            'blood_sugar': '105',
            'spo2_level': '98',
        })

        self.assertRedirects(response, '/patient/')
        vital = PatientVital.objects.get(patient=self.patient)
        self.assertTrue(AIRiskAssessment.objects.filter(vital=vital).exists())
        assessment = AIRiskAssessment.objects.get(vital=vital)
        self.assertEqual(assessment.risk_level, 'LOW')
        self.assertIn('configured targets', assessment.predicted_condition)

    def test_critical_vitals_are_flagged_without_ml_features(self):
        self.client.force_login(self.patient_user)

        self.client.post('/log-vitals/', {
            'systolic_bp': '195',
            'diastolic_bp': '120',
            'heart_rate': '120',
            'blood_sugar': '260',
            'spo2_level': '84',
        })

        assessment = AIRiskAssessment.objects.get(vital__patient=self.patient)
        self.assertEqual(assessment.risk_level, 'CRITICAL')
        self.assertEqual(assessment.risk_score, 0.95)

    def test_missing_or_implausible_vitals_are_not_saved(self):
        self.client.force_login(self.patient_user)

        missing_response = self.client.post('/log-vitals/', {'systolic_bp': '120'})
        invalid_response = self.client.post('/log-vitals/', {
            'systolic_bp': '60',
            'diastolic_bp': '80',
            'heart_rate': '72',
            'blood_sugar': '105',
            'spo2_level': '98',
        })

        self.assertRedirects(missing_response, '/patient/')
        self.assertRedirects(invalid_response, '/patient/')
        self.assertEqual(PatientVital.objects.count(), 0)

    def test_non_patient_cannot_create_profile_by_logging_vitals(self):
        self.client.force_login(self.doctor_user)

        response = self.client.post('/log-vitals/', {
            'systolic_bp': '120',
            'diastolic_bp': '80',
            'heart_rate': '72',
            'blood_sugar': '105',
            'spo2_level': '98',
        })

        self.assertRedirects(response, '/patient/')
        self.assertFalse(Patient.objects.filter(user=self.doctor_user).exists())
        self.assertEqual(PatientVital.objects.count(), 0)

    def test_invalid_threshold_numbers_do_not_raise_server_error(self):
        self.client.force_login(self.doctor_user)

        response = self.client.post(
            f'/doctor/patient/{self.patient.id}/thresholds/',
            {'min_systolic_bp': 'invalid'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response['Location'],
            f'/doctor/patient/{self.patient.id}/case-sheet/',
        )
        self.assertFalse(PatientThreshold.objects.filter(patient=self.patient).exists())

    def test_doctor_cannot_reassign_an_already_assigned_patient(self):
        second_doctor_user = User.objects.create_user(
            username='second_input_doctor',
            password='Password123!',
        )
        DoctorProfile.objects.create(user=second_doctor_user)
        self.client.force_login(second_doctor_user)

        response = self.client.post('/add-patient/', {'patient_id': self.patient.id})

        self.assertEqual(response.status_code, 404)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.doctor, self.doctor)