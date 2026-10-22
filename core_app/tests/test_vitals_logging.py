import os
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth import get_user_model
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from core_app.models import Patient, PatientVital

User = get_user_model()

# 1. Class MUST inherit from StaticLiveServerTestCase and start with 'Test'
class TestVitalsLogging(StaticLiveServerTestCase):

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
        
        # Create Patient User
        self.patient_user = User.objects.create_user(
            username="test_patient_john",
            email="john@medisense.com",
            password=self.password,
            first_name="John",
            last_name="Doe"
        )
        self.patient_profile = Patient.objects.create(
            user=self.patient_user,
            name="John Doe",
            age=35,
            phone="919876543210"
        )
        self.wait = WebDriverWait(self.driver, 10)

    # 2. Function MUST start with 'test_'
    def test_daily_vitals_logging(self):
        driver = self.driver
        
        # Navigate to local live server login
        driver.get(f"{self.live_server_url}/login/")
        
        # Login Patient
        self.wait.until(EC.presence_of_element_located((By.NAME, "username"))).send_keys("test_patient_john")
        driver.find_element(By.NAME, "password").send_keys("SecurePassword123!")
        driver.find_element(By.XPATH, "//button[@type='submit']").click()
        
        self.wait.until(EC.url_contains("/patient/"))
        
        # Fill Vitals Form
        self.wait.until(EC.presence_of_element_located((By.NAME, "systolic_bp"))).send_keys("120")
        driver.find_element(By.NAME, "diastolic_bp").send_keys("80")
        driver.find_element(By.NAME, "blood_sugar").send_keys("105.0")
        driver.find_element(By.NAME, "heart_rate").send_keys("72")
        driver.find_element(By.NAME, "spo2_level").send_keys("98.5")
        
        driver.find_element(By.XPATH, "//button[contains(., 'Submit Daily Vitals')]").click()
        
        self.wait.until(EC.url_contains("/patient/"))
        self.assertIn("/patient/", driver.current_url)