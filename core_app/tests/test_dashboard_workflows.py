from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from core_app.models import (
    AIRiskAssessment,
    Appointment,
    DiagnosticReport,
    DoctorProfile,
    Medication,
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
        Medication.objects.create(
            patient=self.patient,
            prescribed_by=self.doctor,
            medicine_name='Test medication',
            dosage='1 tablet',
            timing='Morning',
        )
        self.client.force_login(self.doctor_user)

        response = self.client.get('/doctor/', {'q': 'Pat'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_patients'], 1)
        self.assertEqual(response.context['high_risk_patient_count'], 1)
        self.assertEqual(response.context['report_count'], 1)
        self.assertContains(response, 'HIGH')
        self.assertContains(response, 'Pat Patient')
        patient_row = response.context['patients'][0]
        self.assertEqual(patient_row.adherence_risk_level, 'HIGH')
        self.assertGreaterEqual(patient_row.adherence_risk_score, 80)
        self.assertContains(response, 'Dose adherence 0%')
        self.assertContains(response, 'missed streak 30 day(s)')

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

    def test_doctor_follow_up_queue_includes_vitals_refill_and_upcoming_visit(self):
        today = timezone.localdate()
        Medication.objects.create(
            patient=self.patient,
            prescribed_by=self.doctor,
            medicine_name='Example medicine',
            dosage='1 tablet',
            timing='Morning',
            refill_due_date=today - timedelta(days=3),
            pharmacy_status='OVERDUE',
        )
        Appointment.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            scheduled_date=today + timedelta(days=2),
            scheduled_time=time(10, 30),
            appointment_type='ROUTINE',
            status='SCHEDULED',
        )
        self.client.force_login(self.doctor_user)

        response = self.client.get('/doctor/')

        self.assertEqual(response.status_code, 200)
        queue = response.context['follow_up_queue']
        self.assertEqual(
            [item['kind'] for item in queue],
            ['vital', 'refill', 'appointment'],
        )
        self.assertContains(response, 'Doctor Follow-up Queue')
        self.assertContains(response, 'High vitals screening')
        self.assertContains(response, 'Overdue medication refill')
        self.assertContains(response, 'Upcoming appointment')

    def test_doctor_follow_up_queue_excludes_cancelled_and_distant_appointments(self):
        today = timezone.localdate()
        Appointment.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            scheduled_date=today + timedelta(days=2),
            scheduled_time=time(10, 30),
            status='CANCELLED',
        )
        Appointment.objects.create(
            doctor=self.doctor,
            patient=self.patient,
            scheduled_date=today + timedelta(days=8),
            scheduled_time=time(10, 30),
            status='SCHEDULED',
        )
        self.client.force_login(self.doctor_user)

        response = self.client.get('/doctor/')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            any(item['kind'] == 'appointment' for item in response.context['follow_up_queue'])
        )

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

    def test_admin_deleted_user_stays_hidden_on_refresh(self):
        admin_user = User.objects.create_superuser(
            username='delete_admin',
            password='Password123!',
            email='delete-admin@example.com',
        )
        self.client.force_login(admin_user)

        delete_response = self.client.post(f'/delete-user/{self.patient_user.id}/')
        self.assertEqual(delete_response.status_code, 200)

        self.patient_user.refresh_from_db()
        self.assertFalse(self.patient_user.is_active)

        refresh_response = self.client.get('/admin-dashboard/')
        self.assertEqual(refresh_response.status_code, 200)
        self.assertNotIn(self.patient_user, list(refresh_response.context['users']))
        self.assertNotContains(refresh_response, f'@{self.patient_user.username}')
        self.assertEqual(refresh_response.context['total_users'], 2)

    def test_admin_htmx_delete_returns_oob_stat_updates(self):
        admin_user = User.objects.create_superuser(
            username='oob_admin',
            password='Password123!',
            email='oob-admin@example.com',
        )
        self.client.force_login(admin_user)

        resp = self.client.post(
            f'/delete-user/{self.patient_user.id}/',
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="stat-total-users"')
        self.assertContains(resp, 'hx-swap-oob="true"')

    def test_admin_can_assign_doctor_and_search_users(self):
        admin_user = User.objects.create_superuser(
            username='assign_admin',
            password='Password123!',
            email='assign-admin@example.com',
        )
        unassigned_user = User.objects.create_user(
            username='needs_doc',
            email='needsdoc@example.com',
            password='Password123!',
        )
        unassigned_patient = Patient.objects.create(
            user=unassigned_user,
            name='Needs Doc',
            age=40,
            phone='919800000001',
        )

        # Non-staff cannot assign doctor
        self.client.force_login(unassigned_user)
        forbid = self.client.post(
            f'/admin-dashboard/assign-doctor/{unassigned_patient.id}/',
            {'doctor_id': self.doctor.id},
        )
        self.assertEqual(forbid.status_code, 403)

        # Admin searches for user via HTMX
        self.client.force_login(admin_user)
        search_resp = self.client.get(
            '/admin-dashboard/',
            {'q': 'needs_doc'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(search_resp.status_code, 200)
        self.assertContains(search_resp, '@needs_doc')
        self.assertNotContains(search_resp, '@dashboard_doctor')

        # Admin assigns doctor
        assign_resp = self.client.post(
            f'/admin-dashboard/assign-doctor/{unassigned_patient.id}/',
            {'doctor_id': self.doctor.id},
        )
        self.assertRedirects(assign_resp, '/admin-dashboard/')
        unassigned_patient.refresh_from_db()
        self.assertEqual(unassigned_patient.doctor, self.doctor)
