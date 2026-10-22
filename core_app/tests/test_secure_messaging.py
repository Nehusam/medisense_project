import os
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth import get_user_model
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from core_app.models import Patient, DoctorProfile, SecureMessage

User = get_user_model()


class TestSecureMessaging(StaticLiveServerTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        options = Options()
        options.add_argument('--headless=new')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        cls.driver = webdriver.Chrome(options=options)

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

        # Create Doctor User & Profile
        self.doctor_user = User.objects.create_user(
            username="test_dr_smith",
            email="dr.smith@medisense.com",
            password=self.password,
            first_name="Sarah",
            last_name="Smith"
        )
        self.doctor_profile = DoctorProfile.objects.create(
            user=self.doctor_user,
            specialization="Cardiology",
            age=42
        )

        # Create Patient User & Profile
        self.patient_user = User.objects.create_user(
            username="test_patient_john",
            email="john.doe@example.com",
            password=self.password,
            first_name="John",
            last_name="Doe"
        )
        self.patient_profile = Patient.objects.create(
            user=self.patient_user,
            doctor=self.doctor_profile,
            name="John Doe",
            age=35,
            phone="919876543210"
        )
        self.wait = WebDriverWait(self.driver, 10)

    def test_patient_messaging_flow(self):
        driver = self.driver

        # 1. Login Patient
        driver.get(f"{self.live_server_url}/login/")
        user_input = self.wait.until(EC.presence_of_element_located((By.NAME, "username")))
        user_input.send_keys("test_patient_john")
        driver.find_element(By.NAME, "password").send_keys("SecurePassword123!")
        driver.find_element(By.XPATH, "//button[@type='submit']").click()

        self.wait.until(EC.url_contains("/patient/"))

        # 2. Navigate to Inbox & Send Message
        inbox_url = f"{self.live_server_url}/inbox/{self.patient_profile.id}/"
        driver.get(inbox_url)

        self.wait.until(EC.presence_of_element_located((By.NAME, "body")))
        msg_body = "Hello Dr. Sarah, should I take the new prescription before breakfast?"
        driver.find_element(By.NAME, "body").send_keys(msg_body)
        driver.find_element(By.XPATH, "//button[@type='submit'][contains(., 'Send')]").click()

        # 3. Verify Message Appears on UI
        self.wait.until(
            EC.presence_of_element_located((By.XPATH, f"//*[contains(text(), '{msg_body}')]"))
        )
        self.assertIn(msg_body, driver.page_source)

        # 4. Verify Database Record Creation
        msg = SecureMessage.objects.filter(
            patient=self.patient_profile,
            sender=self.patient_user,
            receiver=self.doctor_user
        ).first()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.body, msg_body)