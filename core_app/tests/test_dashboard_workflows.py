from django.contrib.auth.models import User
from django.test import TestCase

from core_app.models import (
    AIRiskAssessment,
    DiagnosticReport,
    DoctorProfile,
    Patient,
    PatientVital,
)


class DashboardWorkflowTests(TestCase):
    def setUp(self):
        self.doctor_user = User.objects.create_user(
            username='dashboard_doctor',
            password='Password123!',
            first_name='Dana',
            last_name='Doctor',
        )
        self.doctor = DoctorProfile.objects.create(user=self.doctor_user)
        self.patient_user = User.objects.create_user(
            username='dashboard_patient',
            password='Password123!',
            first_name='Pat',
            last_name='Patient',
        )
        self.patient = Patient.objects.create(
            user=self.patient_user,
            doctor=self.doctor,
            name='Pat Patient',
            age=35,
            phone='919876543210',
        )
        self.vital = PatientVital.objects.create(
            patient=self.patient,
            systolic_bp=180,
            diastolic_bp=100,
            heart_rate=88,
            blood_sugar=220,
            spo2_level=93,
        )
        AIRiskAssessment.objects.create(
            vital=self.vital,
            risk_score=0.8,
            risk_level='HIGH',
        )
        DiagnosticReport.objects.create(
            patient=self.patient,
            report_file='diagnostic_reports/sample.pdf',
            summary='Report summary',
        )

    def test_doctor_dashboard_uses_real_metrics_and_search_results(self):
        self.client.force_login(self.doctor_user)

        response = self.client.get('/doctor/', {'q': 'Pat'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_patients'], 1)
        self.assertEqual(response.context['high_risk_patient_count'], 1)
        self.assertEqual(response.context['report_count'], 1)
        self.assertContains(response, 'HIGH')
        self.assertContains(response, 'Pat Patient')

    def test_doctor_search_returns_only_roster_rows_for_htmx(self):
        self.client.force_login(self.doctor_user)

        response = self.client.get(
            '/doctor/',
            {'q': 'Pat'},
            HTTP_HX_REQUEST='true',
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<tr', html=False)
        self.assertNotContains(response, '<html')
        self.assertContains(response, 'Pat Patient')

    def test_patient_modal_renders_for_assigned_doctor(self):
        self.client.force_login(self.doctor_user)

        response = self.client.get(f'/patient/{self.patient.id}/modal/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Pat Patient')

    def test_assigned_doctor_can_export_case_sheet_pdf(self):
        self.client.force_login(self.doctor_user)

        response = self.client.get(f'/doctor/patient/{self.patient.id}/case-sheet/export-pdf/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_admin_doctor_filter_uses_doctor_profiles(self):
        admin_user = User.objects.create_superuser(
            username='dashboard_admin',
            password='Password123!',
            email='admin@example.com',
        )
        self.client.force_login(admin_user)

        response = self.client.get('/admin-dashboard/', {'role': 'doctor'})

        self.assertEqual(response.status_code, 200)
        self.assertQuerySetEqual(
            response.context['users'],
            [self.doctor_user],
        )

    def test_admin_unassigned_filter_excludes_users_without_patient_profiles(self):
        admin_user = User.objects.create_superuser(
            username='unassigned_admin',
            password='Password123!',
            email='unassigned-admin@example.com',
        )
        unassigned_user = User.objects.create_user(
            username='unassigned_patient',
            password='Password123!',
        )
        Patient.objects.create(
            user=unassigned_user,
            name='Unassigned Patient',
            age=42,
            phone='919800000000',
        )
        self.client.force_login(admin_user)

        response = self.client.get('/admin-dashboard/', {'filter': 'unassigned'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['users']), [unassigned_user])