from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.utils import timezone
from core_app.models import Appointment, Patient, DoctorProfile, SecureMessage

class SecureMessagingChatTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.patient_user = User.objects.create_user(
            username='chat_patient',
            email='patient_chat@test.com',
            password='Password123!',
            first_name='Rahul',
            last_name='Kumar'
        )
        self.doctor_user = User.objects.create_user(
            username='chat_doctor',
            email='doctor_chat@test.com',
            password='Password123!',
            first_name='Ananya',
            last_name='Iyer',
            is_staff=True
        )
        self.doctor = DoctorProfile.objects.create(
            user=self.doctor_user,
            specialization='Cardiology'
        )
        self.patient = Patient.objects.create(
            user=self.patient_user,
            name='Rahul Kumar',
            age=35,
            phone='919876543210',
            doctor=self.doctor
        )

    def test_patient_can_view_inbox_and_see_doctor_thread(self):
        self.client.login(username='chat_patient', password='Password123!')
        response = self.client.get('/inbox/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Dr. Ananya Iyer')
        self.assertContains(response, 'Cardiology')

    def test_patient_can_send_message_to_doctor(self):
        self.client.login(username='chat_patient', password='Password123!')
        response = self.client.post('/inbox/', {
            'patient_id': self.patient.id,
            'subject': 'Medication Question',
            'body': 'Hello Dr. Ananya, should I take Metformin before or after dinner?'
        })
        self.assertRedirects(response, f'/inbox/{self.patient.id}/')

        msg = SecureMessage.objects.filter(patient=self.patient).first()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.sender, self.patient_user)
        self.assertEqual(msg.receiver, self.doctor_user)
        self.assertEqual(msg.subject, 'Medication Question')
        self.assertEqual(msg.body, 'Hello Dr. Ananya, should I take Metformin before or after dinner?')
        self.assertFalse(msg.is_read)

    def test_doctor_sees_message_and_marks_read_on_view(self):
        # Create unread message from patient
        SecureMessage.objects.create(
            patient=self.patient,
            sender=self.patient_user,
            receiver=self.doctor_user,
            subject='Symptoms Update',
            body='Feeling mild dizziness in the morning.',
            is_read=False
        )

        self.client.login(username='chat_doctor', password='Password123!')
        response = self.client.get(f'/inbox/{self.patient.id}/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Feeling mild dizziness in the morning.')

        # Verify it was automatically marked as read
        msg = SecureMessage.objects.filter(patient=self.patient).first()
        self.assertTrue(msg.is_read)

    def test_doctor_can_reply_to_patient(self):
        self.client.login(username='chat_doctor', password='Password123!')
        response = self.client.post('/inbox/', {
            'patient_id': self.patient.id,
            'subject': 'Treatment Progress',
            'body': 'Please check your blood pressure twice daily and drink enough fluids.'
        })
        self.assertRedirects(response, f'/inbox/{self.patient.id}/')

        reply = SecureMessage.objects.filter(sender=self.doctor_user).first()
        self.assertIsNotNone(reply)
        self.assertEqual(reply.receiver, self.patient_user)
        self.assertEqual(reply.body, 'Please check your blood pressure twice daily and drink enough fluids.')

    def test_unassigned_doctor_cannot_view_or_modify_patient_records(self):
        other_doctor_user = User.objects.create_user(
            username='other_doctor',
            password='Password123!'
        )
        DoctorProfile.objects.create(user=other_doctor_user)
        self.client.login(username='other_doctor', password='Password123!')

        detail_response = self.client.get(f'/doctor/patient/{self.patient.id}/')
        case_sheet_response = self.client.get(f'/doctor/patient/{self.patient.id}/case-sheet/')
        medication_response = self.client.post(
            f'/doctor/patient/{self.patient.id}/add-medication/',
            {'medicine_name': 'Test medicine', 'dosage': '10mg'}
        )

        self.assertEqual(detail_response.status_code, 404)
        self.assertEqual(case_sheet_response.status_code, 404)
        self.assertEqual(medication_response.status_code, 404)

    def test_doctor_can_schedule_a_valid_appointment(self):
        self.client.login(username='chat_doctor', password='Password123!')

        response = self.client.post('/schedule/add/', {
            'patient_id': self.patient.id,
            'scheduled_date': timezone.localdate().isoformat(),
            'scheduled_time': '09:30',
            'appointment_type': 'ROUTINE',
            'reason': 'Follow-up',
        })

        self.assertRedirects(response, '/doctor/')
        appointment = Appointment.objects.get(patient=self.patient)
        self.assertEqual(appointment.doctor, self.doctor)
        self.assertEqual(appointment.status, 'SCHEDULED')
        self.assertEqual(appointment.appointment_type, 'ROUTINE')

    def test_doctor_cannot_schedule_past_appointment(self):
        self.client.login(username='chat_doctor', password='Password123!')

        response = self.client.post('/schedule/add/', {
            'patient_id': self.patient.id,
            'scheduled_date': '2000-01-01',
            'scheduled_time': '09:30',
            'appointment_type': 'ROUTINE',
        })

        self.assertRedirects(response, '/doctor/')
        self.assertFalse(Appointment.objects.filter(patient=self.patient).exists())
