import re

from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core_app.models import Patient


class AuthenticationWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='auth_patient',
            email='auth-patient@example.com',
            password='OriginalPassword123!',
        )
        Patient.objects.create(
            user=self.user,
            name='Auth Patient',
            age=35,
            phone='919876543210',
        )

    def test_password_reset_uses_one_time_email_token(self):
        response = self.client.post(
            reverse('simple_password_reset'),
            {'email': self.user.email},
        )

        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('OriginalPassword123!'))

        reset_link = re.search(
            r'/reset-password/(?P<uidb64>[^/]+)/(?P<token>[^/\s]+)',
            mail.outbox[0].body,
        )
        self.assertIsNotNone(reset_link)
        confirm_url = reverse(
            'password_reset_confirm',
            kwargs=reset_link.groupdict(),
        )
        response = self.client.get(confirm_url)
        set_password_url = reverse(
            'password_reset_confirm',
            kwargs={
                'uidb64': reset_link.group('uidb64'),
                'token': 'set-password',
            },
        )
        self.assertRedirects(response, set_password_url)

        response = self.client.post(set_password_url, {
            'new_password1': 'ChangedPassword456!',
            'new_password2': 'ChangedPassword456!',
        })

        self.assertRedirects(response, reverse('password_reset_complete'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('ChangedPassword456!'))

    def test_login_rejects_external_next_redirect(self):
        response = self.client.post(reverse('login'), {
            'username': self.user.username,
            'password': 'OriginalPassword123!',
            'next': 'https://outside.example/redirect',
        })

        self.assertRedirects(response, reverse('patient_dashboard'))

    def test_non_staff_cannot_deactivate_another_account(self):
        another_user = User.objects.create_user(
            username='another_patient',
            password='Password123!',
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('delete_user', args=[another_user.id]),
        )

        self.assertEqual(response.status_code, 403)
        another_user.refresh_from_db()
        self.assertTrue(another_user.is_active)

    def test_deactivated_user_stays_hidden_after_admin_dashboard_refresh(self):
        admin = User.objects.create_user(
            username='test_admin',
            password='AdminPassword123!',
            is_staff=True,
        )
        another_user = User.objects.create_user(
            username='removed_patient',
            password='PatientPassword123!',
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse('delete_user', args=[another_user.id]),
        )

        self.assertEqual(response.status_code, 200)
        another_user.refresh_from_db()
        self.assertFalse(another_user.is_active)

        response = self.client.get(reverse('admin_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'removed_patient')

    def test_registration_saves_uploaded_report_to_patient_profile(self):
        response = self.client.post(reverse('register'), {
            'role': 'patient',
            'first_name': 'New Patient',
            'email': 'new-patient@example.com',
            'age': '29',
            'phone': '919812345678',
            'username': 'new_patient',
            'password': 'SecurePass123!',
            'confirm_password': 'SecurePass123!',
            'report_file': SimpleUploadedFile(
                'initial-report.png',
                b'not-an-image-but-a-valid-test-upload',
                content_type='image/png',
            ),
        })

        self.assertRedirects(response, reverse('login'))
        patient = Patient.objects.get(user__username='new_patient')
        self.assertEqual(patient.diagnostic_reports.count(), 1)