import os
import io
import re
import time
import tempfile
from datetime import date, timedelta
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone
from django.urls import reverse
from reportlab.pdfgen import canvas
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from core_app.models import (
    Patient, DoctorProfile, PatientVital, PatientThreshold,
    PatientCaseSheetNote, AIRiskAssessment, Medication,
    Appointment, EmergencyAlert, DiagnosticReport, SecureMessage
)

User = get_user_model()


def get_chrome_options():
    options = Options()
    if os.environ.get('SELENIUM_HEADLESS', '1') == '1':
        options.add_argument('--headless=new')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1440,900')
    options.add_argument('--disable-notifications')
    return options


class BaseSeleniumTestCase(StaticLiveServerTestCase):
    """Base test case providing shared webdriver configuration, test fixtures, and helpers."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.driver = webdriver.Chrome(options=get_chrome_options())
        cls.driver.implicitly_wait(6)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.driver.quit()
        except Exception:
            pass
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.password = "SecurePassword123!"

        # Create Doctor user and profile
        self.doctor_user = User.objects.create_user(
            username="test_dr_smith",
            email="dr.smith@medisense.com",
            password=self.password,
            first_name="Sarah",
            last_name="Smith",
            is_staff=False
        )
        self.doctor_profile = DoctorProfile.objects.create(
            user=self.doctor_user,
            specialization="Cardiology",
            age=42
        )

        # Create Patient user and profile
        self.patient_user = User.objects.create_user(
            username="test_patient_john",
            email="john.doe@example.com",
            password=self.password,
            first_name="John",
            last_name="Doe",
            is_staff=False
        )
        self.patient_profile = Patient.objects.create(
            user=self.patient_user,
            doctor=self.doctor_profile,
            name="John Doe",
            age=35,
            phone="919876543210",
            condition="hypertension"
        )
        self.patient_threshold = PatientThreshold.objects.create(
            patient=self.patient_profile,
            min_systolic_bp=90,
            max_systolic_bp=140,
            min_diastolic_bp=60,
            max_diastolic_bp=90,
            min_blood_sugar=70.0,
            max_blood_sugar=180.0,
            min_spo2=90.0
        )

    def do_login(self, username, password):
        """Helper to navigate to login and authenticate."""
        driver = self.driver
        driver.get(f"{self.live_server_url}/login/")
        user_input = WebDriverWait(driver, 6).until(
            EC.presence_of_element_located((By.NAME, "username"))
        )
        user_input.clear()
        user_input.send_keys(username)
        pwd_input = driver.find_element(By.NAME, "password")
        pwd_input.clear()
        pwd_input.send_keys(password)
        driver.find_element(By.XPATH, "//button[@type='submit']").click()


# ============================================================================
# SUITE 1: AUTHENTICATION, ACCESS CONTROL & NAVIGATION
# ============================================================================
class SeleniumAuthenticationTests(BaseSeleniumTestCase):

    def test_01_landing_page_ui_and_navigation(self):
        """TC-01: Verify landing page structure, branding, hero CTA buttons, and navigation links."""
        driver = self.driver
        driver.get(f"{self.live_server_url}/")

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.TAG_NAME, "h1")))
        self.assertIn("Next-Gen", driver.page_source)
        self.assertIn("Healthcare", driver.page_source)

        # Verify Get Started and Sign In links
        signin_link = driver.find_element(By.XPATH, "//a[contains(., 'Sign In')]")
        self.assertIn("/login/", signin_link.get_attribute("href"))

        get_started_link = driver.find_element(By.XPATH, "//a[contains(., 'Get Started')]")
        self.assertIn("/register/", get_started_link.get_attribute("href"))

    def test_02_patient_registration_full_flow(self):
        """TC-02: Complete patient registration workflow and auto-redirect to login."""
        driver = self.driver
        driver.get(f"{self.live_server_url}/register/")

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "username")))

        new_user = "alice_wonder"
        driver.find_element(By.NAME, "first_name").send_keys("Alice Wonderland")
        driver.find_element(By.NAME, "email").send_keys("alice@example.com")
        driver.find_element(By.NAME, "age").send_keys("29")
        driver.find_element(By.NAME, "phone").send_keys("919876543299")
        driver.find_element(By.NAME, "username").send_keys(new_user)
        driver.find_element(By.NAME, "password").send_keys(self.password)
        driver.find_element(By.NAME, "confirm_password").send_keys(self.password)

        driver.find_element(By.XPATH, "//button[@type='submit']").click()

        # Successfully redirected to /login/
        WebDriverWait(driver, 6).until(EC.url_contains("/login/"))
        self.assertIn("/login/", driver.current_url)

        # Authenticate with new credentials
        self.do_login(new_user, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))
        self.assertIn("/patient/", driver.current_url)

    def test_03_doctor_login_and_routing(self):
        """TC-03: Verify doctor authentication and role-based redirect to doctor dashboard."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)

        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))
        self.assertIn("/doctor/", driver.current_url)
        self.assertIn("Assigned Patients", driver.page_source)

    def test_04_admin_login_and_dashboard_access(self):
        """TC-04: Verify admin authentication and redirect to admin governance dashboard."""
        admin_user = User.objects.create_superuser(
            username="super_admin",
            email="admin@medisense.com",
            password=self.password
        )
        driver = self.driver
        self.do_login("super_admin", self.password)

        WebDriverWait(driver, 6).until(EC.url_contains("/admin-dashboard/"))
        self.assertIn("/admin-dashboard/", driver.current_url)
        self.assertIn("System Administration", driver.page_source)

    def test_05_invalid_credentials_error_handling(self):
        """TC-05: Verify security rejection and flash alert for invalid credentials."""
        driver = self.driver
        self.do_login(self.patient_user.username, "WrongInvalidPass999!")

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "username")))
        self.assertIn("/login/", driver.current_url)
        self.assertIn("Invalid username/email or password", driver.page_source)

    def test_06_password_reset_flow(self):
        """TC-06: Verify token-based password reset updates credentials and permits re-login."""
        driver = self.driver
        driver.get(f"{self.live_server_url}/reset-password/")

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "email")))
        new_pwd = "UpdatedPassword456!"
        driver.find_element(By.NAME, "email").send_keys(self.patient_user.email)
        driver.find_element(By.XPATH, "//button[@type='submit']").click()

        WebDriverWait(driver, 6).until(EC.url_contains("/reset-password/sent/"))
        reset_link = re.search(
            r'/reset-password/(?P<uidb64>[^/]+)/(?P<token>[^/\s]+)',
            mail.outbox[-1].body,
        )
        self.assertIsNotNone(reset_link)
        confirm_path = f"/reset-password/{reset_link.group('uidb64')}/{reset_link.group('token')}/"
        confirm_response = self.client.get(confirm_path)
        set_password_path = confirm_response.url
        self.client.post(set_password_path, {
            'new_password1': new_pwd,
            'new_password2': new_pwd,
        })

        # Login with newly updated password
        self.do_login(self.patient_user.username, new_pwd)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))
        self.assertIn("/patient/", driver.current_url)

    def test_07_user_logout_workflow(self):
        """TC-07: Verify sign out terminates session and redirects back to landing/login."""
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        driver.get(f"{self.live_server_url}/logout/")
        WebDriverWait(driver, 6).until(lambda d: "/patient/" not in d.current_url)

        # Attempting to access protected page redirects back to login
        driver.get(f"{self.live_server_url}/patient/")
        WebDriverWait(driver, 6).until(EC.url_contains("/login/"))
        self.assertIn("/login/", driver.current_url)


# ============================================================================
# SUITE 2: PATIENT TELEHEALTH PORTAL, VITALS & AI INTEGRATION
# ============================================================================
class SeleniumPatientPortalTests(BaseSeleniumTestCase):

    def test_08_patient_dashboard_overview_and_vitals_display(self):
        """TC-08: Verify patient dashboard loads physician information, profile, and vitals cards."""
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        self.assertIn("John Doe", driver.page_source)
        self.assertIn("Sarah Smith", driver.page_source)
        self.assertIn("Target BP", driver.page_source)

    def test_09_daily_vitals_logging_and_ai_assessment(self):
        """TC-09: Patient logs daily health vitals and triggers automated AI risk evaluation."""
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        driver.find_element(By.NAME, "systolic_bp").send_keys("120")
        driver.find_element(By.NAME, "diastolic_bp").send_keys("80")
        driver.find_element(By.NAME, "blood_sugar").send_keys("105.0")
        driver.find_element(By.NAME, "heart_rate").send_keys("72")
        driver.find_element(By.NAME, "spo2_level").send_keys("98.5")

        driver.find_element(By.XPATH, "//button[contains(., 'Submit Daily Vitals')]").click()

        WebDriverWait(driver, 6).until(
            lambda _: PatientVital.objects.filter(
                patient=self.patient_profile,
                systolic_bp=120,
            ).exists()
        )
        self.assertIn("/patient/", driver.current_url)

        # Verify DB entries
        vital = PatientVital.objects.filter(patient=self.patient_profile).latest('logged_at')
        self.assertEqual(vital.systolic_bp, 120)
        self.assertEqual(vital.diastolic_bp, 80)
        self.assertEqual(vital.blood_sugar, 105.0)

        # AI assessment generated
        assessment = AIRiskAssessment.objects.filter(vital=vital).first()
        self.assertIsNotNone(assessment)
        self.assertIn(assessment.risk_level, ['LOW', 'MODERATE', 'HIGH', 'CRITICAL'])

    def test_10_critical_vitals_alert_trigger(self):
        """TC-10: Critical vitals submission triggers critical AI risk assessment and clinical warning."""
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        # Submit highly elevated critical readings
        driver.find_element(By.NAME, "systolic_bp").send_keys("195")
        driver.find_element(By.NAME, "diastolic_bp").send_keys("120")
        driver.find_element(By.NAME, "blood_sugar").send_keys("260.0")
        driver.find_element(By.NAME, "heart_rate").send_keys("120")
        driver.find_element(By.NAME, "spo2_level").send_keys("84.0")

        driver.find_element(By.XPATH, "//button[contains(., 'Submit Daily Vitals')]").click()
        WebDriverWait(driver, 6).until(
            lambda _: PatientVital.objects.filter(
                patient=self.patient_profile,
                systolic_bp=195,
                spo2_level=84.0,
            ).exists()
        )

        critical_vital = PatientVital.objects.filter(patient=self.patient_profile).latest('logged_at')
        self.assertEqual(critical_vital.systolic_bp, 195)
        self.assertEqual(critical_vital.spo2_level, 84.0)

        assessment = AIRiskAssessment.objects.filter(vital=critical_vital).first()
        self.assertIsNotNone(assessment)
        self.assertEqual(assessment.risk_level, 'CRITICAL')
        self.assertIn("Critical", assessment.predicted_condition)

    def test_11_medication_intake_single_click_tracking(self):
        """TC-11: Patient tracks daily medication dose via single-click toggle button."""
        med = Medication.objects.create(
            patient=self.patient_profile,
            prescribed_by=self.doctor_profile,
            medicine_name="Metformin",
            dosage="500mg",
            timing="Morning",
            is_taken_today=False
        )
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        pill_btn = WebDriverWait(driver, 6).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Take Pill')]"))
        )
        pill_btn.click()

        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))
        med.refresh_from_db()
        self.assertTrue(med.is_taken_today)
        self.assertEqual(med.last_taken_date, timezone.now().date())

        # Page shows disabled 'Taken Today' badge
        self.assertIn("Taken Today", driver.page_source)

    def test_12_emergency_sos_button_flow(self):
        """TC-12: Trigger emergency SOS alert with JavaScript confirmation dialog handling."""
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        sos_btn = WebDriverWait(driver, 6).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'EMERGENCY SOS')]"))
        )
        sos_btn.click()

        WebDriverWait(driver, 6).until(EC.alert_is_present())
        driver.switch_to.alert.accept()

        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))
        sos_alert = EmergencyAlert.objects.filter(
            patient=self.patient_profile,
            alert_type='SOS'
        ).first()
        self.assertIsNotNone(sos_alert)
        self.assertEqual(sos_alert.doctor, self.doctor_profile)

    def test_13_clinical_case_notes_view_and_acknowledge(self):
        """TC-13: Patient reads doctor clinical note and marks it as acknowledged/read."""
        note = PatientCaseSheetNote.objects.create(
            patient=self.patient_profile,
            doctor=self.doctor_profile,
            clinical_impression="Stable cardiovascular response. Continue current antihypertensive regimen.",
            recommended_action="Follow-up consultation in 14 days"
        )
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

        self.assertIn("Stable cardiovascular response", driver.page_source)

        read_btn = WebDriverWait(driver, 6).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Mark as read')]"))
        )
        read_btn.click()

        WebDriverWait(driver, 6).until(
            lambda _: PatientCaseSheetNote.objects.filter(
                pk=note.pk,
                patient_read_at__isnull=False,
            ).exists()
        )
        note.refresh_from_db()
        self.assertIsNotNone(note.patient_read_at)
        self.assertIn("Read by you", driver.page_source)

    def test_14_diagnostic_report_upload_and_ai_insights(self):
        """TC-14: Upload diagnostic lab report PDF and verify AI rules extraction and summary."""
        # Generate temporary test PDF in memory
        temp_pdf = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        c = canvas.Canvas(temp_pdf.name)
        c.drawString(100, 750, "CLINICAL LABORATORY DIAGNOSTIC REPORT")
        c.drawString(100, 720, "Fasting Blood Sugar: 142.0 mg/dL")
        c.drawString(100, 690, "HbA1c: 7.2 %")
        c.drawString(100, 660, "Total Cholesterol: 240.0 mg/dL")
        c.drawString(100, 630, "Serum Creatinine: 0.9 mg/dL")
        c.save()
        temp_pdf.close()

        try:
            driver = self.driver
            self.do_login(self.patient_user.username, self.password)
            WebDriverWait(driver, 6).until(EC.url_contains("/patient/"))

            file_input = driver.find_element(By.NAME, "report_file")
            file_input.send_keys(temp_pdf.name)

            driver.find_element(By.XPATH, "//button[contains(., 'Analyze Report')]").click()
            WebDriverWait(driver, 8).until(EC.url_contains("/patient/"))

            # Report saved in database with flagged metrics
            report = DiagnosticReport.objects.filter(patient=self.patient_profile).first()
            self.assertIsNotNone(report)
            self.assertTrue(len(report.flagged_data) > 0)
        finally:
            if os.path.exists(temp_pdf.name):
                os.unlink(temp_pdf.name)


# ============================================================================
# SUITE 3: DOCTOR CLINICAL WORKFLOWS & CASE MANAGEMENT
# ============================================================================
class SeleniumDoctorPortalTests(BaseSeleniumTestCase):

    def test_15_doctor_dashboard_stats_and_patient_roster(self):
        """TC-15: Doctor dashboard displays core clinical metrics and assigned patient roster."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))

        self.assertIn("Total Patients", driver.page_source)
        self.assertIn("High Risk Patients", driver.page_source)
        self.assertIn("John Doe", driver.page_source)
        self.assertIn("View Reports", driver.page_source)

    def test_16_emergency_alert_banner_and_resolution(self):
        """TC-16: Doctor detects active emergency alert banner and acknowledges/resolves it."""
        alert = EmergencyAlert.objects.create(
            patient=self.patient_profile,
            doctor=self.doctor_profile,
            alert_type='SOS',
            message="EMERGENCY SOS: John Doe triggered emergency alert!",
            is_resolved=False
        )

        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))

        self.assertIn("Emergency Alert Detected", driver.page_source)

        # Click Acknowledge & Dismiss link/button
        dismiss_btn = WebDriverWait(driver, 6).until(
            EC.element_to_be_clickable((By.XPATH, "//a[contains(., 'Acknowledge & Dismiss')]"))
        )
        dismiss_btn.click()

        time.sleep(1)
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)

    def test_17_doctor_add_patient_workflow(self):
        """TC-17: Doctor associates an unassigned patient to their clinical roster."""
        unassigned_user = User.objects.create_user(
            username="unassigned_bob",
            email="bob@example.com",
            password=self.password,
            first_name="Bob",
            last_name="Marley"
        )
        unassigned_patient = Patient.objects.create(
            user=unassigned_user,
            doctor=None,
            name="Bob Marley",
            age=48,
            phone="919876543277",
            condition="general"
        )

        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)
        driver.get(f"{self.live_server_url}/add-patient/")

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "patient_id")))

        patient_select = Select(driver.find_element(By.NAME, "patient_id"))
        patient_select.select_by_value(str(unassigned_patient.id))

        condition_select = Select(driver.find_element(By.NAME, "condition"))
        condition_select.select_by_value("hypertension")

        driver.find_element(By.XPATH, "//button[@type='submit']").click()
        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))

        unassigned_patient.refresh_from_db()
        self.assertEqual(unassigned_patient.doctor, self.doctor_profile)
        self.assertEqual(unassigned_patient.condition, "hypertension")

    def test_18_doctor_case_sheet_add_clinical_note(self):
        """TC-18: Doctor opens longitudinal case sheet and records clinical progress note."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)

        case_sheet_url = f"{self.live_server_url}/doctor/patient/{self.patient_profile.id}/case-sheet/"
        driver.get(case_sheet_url)

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "clinical_impression")))

        driver.find_element(By.NAME, "clinical_impression").send_keys("Blood pressure trending down toward normal range.")
        driver.find_element(By.NAME, "recommended_action").send_keys("Schedule follow-up lipid panel in 30 days.")
        driver.find_element(By.XPATH, "//button[contains(., 'Save clinical note')]").click()

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.XPATH, "//article[contains(., 'trending down toward normal range')]")))
        self.assertIn("Schedule follow-up lipid panel in 30 days", driver.page_source)

        note = PatientCaseSheetNote.objects.filter(patient=self.patient_profile).first()
        self.assertIsNotNone(note)
        self.assertEqual(note.doctor, self.doctor_profile)

    def test_19_doctor_update_patient_thresholds(self):
        """TC-19: Doctor updates personalized vital threshold guardrails for patient."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))

        driver.get(f"{self.live_server_url}/doctor/patient/{self.patient_profile.id}/case-sheet/")
        WebDriverWait(driver, 6).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Configure Target Thresholds')]"))
        ).click()

        max_sys = WebDriverWait(driver, 6).until(
            EC.presence_of_element_located((By.NAME, "max_systolic_bp"))
        )
        max_sys.clear()
        max_sys.send_keys("135")

        min_spo2 = driver.find_element(By.NAME, "min_spo2")
        min_spo2.clear()
        min_spo2.send_keys("92.0")

        driver.find_element(By.XPATH, "//button[contains(., 'Save Thresholds')]").click()
        WebDriverWait(driver, 6).until(lambda _: PatientThreshold.objects.filter(
            patient=self.patient_profile,
            max_systolic_bp=135,
            min_spo2=92.0,
        ).exists())

        self.patient_threshold.refresh_from_db()
        self.assertEqual(self.patient_threshold.max_systolic_bp, 135)
        self.assertEqual(self.patient_threshold.min_spo2, 92.0)

    def test_20_doctor_prescribe_medication(self):
        """TC-20: Doctor prescribes medication with dosage and administration timing."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))

        driver.get(f"{self.live_server_url}/doctor/patient/{self.patient_profile.id}/")
        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "medicine_name")))

        driver.find_element(By.NAME, "medicine_name").send_keys("Atorvastatin")
        driver.find_element(By.NAME, "dosage").send_keys("20mg")
        Select(driver.find_element(By.NAME, "timing")).select_by_value("Night")

        driver.find_element(By.XPATH, "//button[contains(., \"Add to Patient's Pill List\")]").click()

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.XPATH, "//*[contains(text(), 'Atorvastatin')]")))
        med = Medication.objects.filter(patient=self.patient_profile, medicine_name="Atorvastatin").first()
        self.assertIsNotNone(med)
        self.assertEqual(med.dosage, "20mg")
        self.assertEqual(med.timing, "Night")

    def test_21_doctor_schedule_appointment(self):
        """TC-21: Doctor schedules follow-up consultation with date, time, and type."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)
        WebDriverWait(driver, 6).until(EC.url_contains("/doctor/"))

        target_date = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")

        # Open and display schedule consultation modal
        driver.execute_script("let m = document.getElementById('scheduleModal'); if(m) m.classList.remove('hidden');")
        patient_select = Select(WebDriverWait(driver, 6).until(
            EC.presence_of_element_located((By.XPATH, "//form[@action='/schedule/add/']//select[@name='patient_id']"))
        ))
        patient_select.select_by_value(str(self.patient_profile.id))

        date_input = driver.find_element(By.XPATH, "//form[@action='/schedule/add/']//input[@name='scheduled_date']")
        time_input = driver.find_element(By.XPATH, "//form[@action='/schedule/add/']//input[@name='scheduled_time']")
        driver.execute_script(
            "arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles: true})); arguments[0].dispatchEvent(new Event('change', {bubbles: true}));",
            date_input,
            target_date,
        )
        driver.execute_script(
            "arguments[0].value = '10:30'; arguments[0].dispatchEvent(new Event('input', {bubbles: true})); arguments[0].dispatchEvent(new Event('change', {bubbles: true}));",
            time_input,
        )
        self.assertEqual(date_input.get_attribute('value'), target_date)
        self.assertEqual(time_input.get_attribute('value'), "10:30")
        Select(driver.find_element(By.XPATH, "//form[@action='/schedule/add/']//select[@name='appointment_type']")).select_by_value("ROUTINE")

        driver.find_element(By.XPATH, "//form[@action='/schedule/add/']//button[contains(., 'Confirm Schedule')]").click()
        WebDriverWait(driver, 6).until(lambda _: Appointment.objects.filter(
            doctor=self.doctor_profile,
            patient=self.patient_profile,
        ).exists())

        apt = Appointment.objects.filter(doctor=self.doctor_profile, patient=self.patient_profile).first()
        self.assertIsNotNone(apt, driver.find_element(By.TAG_NAME, 'body').text)
        self.assertEqual(str(apt.scheduled_date), target_date)

    def test_22_export_case_sheet_pdf_download(self):
        """TC-22: Verify clinical case sheet PDF export endpoint generates valid PDF content."""
        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)

        export_url = f"{self.live_server_url}/doctor/patient/{self.patient_profile.id}/case-sheet/export-pdf/"
        driver.get(export_url)
        time.sleep(1)

        # Browser loads or receives PDF response
        # Verify status via django test client session
        client_session = self.client
        client_session.login(username=self.doctor_user.username, password=self.password)
        res = client_session.get(f"/doctor/patient/{self.patient_profile.id}/case-sheet/export-pdf/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertTrue(res.content.startswith(b'%PDF'))


# ============================================================================
# SUITE 4: SECURE TELEHEALTH MESSAGING & SYSTEM GOVERNANCE
# ============================================================================
class SeleniumMessagingAndAdminTests(BaseSeleniumTestCase):

    def test_23_patient_to_doctor_messaging_flow(self):
        """TC-23: Patient sends secure consultation message to primary physician."""
        driver = self.driver
        self.do_login(self.patient_user.username, self.password)
        
        inbox_url = f"{self.live_server_url}/inbox/{self.patient_profile.id}/"
        driver.get(inbox_url)

        WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.NAME, "body")))

        msg_body = "Hello Dr. Sarah, should I take the new prescription before breakfast?"
        driver.find_element(By.NAME, "body").send_keys(msg_body)
        driver.find_element(By.XPATH, "//button[@type='submit'][contains(., 'Send')]").click()

        WebDriverWait(driver, 6).until(
            EC.presence_of_element_located((By.XPATH, f"//*[contains(text(), '{msg_body}')]"))
        )

        msg = SecureMessage.objects.filter(
            patient=self.patient_profile,
            sender=self.patient_user,
            receiver=self.doctor_user
        ).first()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.body, msg_body)
        self.assertFalse(msg.is_read)

    def test_24_doctor_inbox_view_and_reply_flow(self):
        """TC-24: Doctor reviews patient inquiry and transmits clinical reply."""
        # Create unread patient message
        SecureMessage.objects.create(
            patient=self.patient_profile,
            sender=self.patient_user,
            receiver=self.doctor_user,
            subject="Medication Query",
            body="Is mild fatigue expected during first week?",
            is_read=False
        )

        driver = self.driver
        self.do_login(self.doctor_user.username, self.password)

        driver.get(f"{self.live_server_url}/inbox/{self.patient_profile.id}/")
        WebDriverWait(driver, 6).until(
            EC.presence_of_element_located((By.XPATH, "//*[contains(text(), 'Is mild fatigue expected')]"))
        )

        # Message is now marked as read
        msg = SecureMessage.objects.filter(patient=self.patient_profile, sender=self.patient_user).first()
        self.assertTrue(msg.is_read)

        # Doctor replies
        reply_body = "Yes John, mild fatigue can occur. Ensure adequate hydration and rest."
        driver.find_element(By.NAME, "body").send_keys(reply_body)
        driver.find_element(By.XPATH, "//button[@type='submit'][contains(., 'Send')]").click()

        WebDriverWait(driver, 6).until(
            EC.presence_of_element_located((By.XPATH, f"//*[contains(text(), '{reply_body}')]"))
        )

        reply = SecureMessage.objects.filter(patient=self.patient_profile, sender=self.doctor_user).first()
        self.assertIsNotNone(reply)
        self.assertEqual(reply.receiver, self.patient_user)

    def test_25_admin_dashboard_metrics_and_user_table(self):
        """TC-25: Admin portal displays registered platform users, doctors, and role governance."""
        User.objects.create_superuser(
            username="portal_admin",
            email="portal_admin@medisense.com",
            password=self.password
        )
        driver = self.driver
        self.do_login("portal_admin", self.password)

        WebDriverWait(driver, 6).until(EC.url_contains("/admin-dashboard/"))
        self.assertIn("System Administration", driver.page_source)
        self.assertIn("Total Registered Users", driver.page_source)
        self.assertIn("Active Doctors", driver.page_source)
        self.assertIn("Active Patients", driver.page_source)
        self.assertIn("test_dr_smith", driver.page_source)
        self.assertIn("test_patient_john", driver.page_source)
