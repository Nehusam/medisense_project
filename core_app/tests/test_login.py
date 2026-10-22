import os
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth import get_user_model
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from core_app.models import DoctorProfile

User = get_user_model()

class TestDoctorLogin(StaticLiveServerTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        options = Options()
        # Set to False or comment out if you want to see the Chrome window open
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
        
        # 1. Automatically create Doctor User in temporary test database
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
        self.wait = WebDriverWait(self.driver, 10)

    def test_doctor_login(self):
        driver = self.driver
        # 2. Point to local LiveServer instance instead of live Render DB
        driver.get(f"{self.live_server_url}/login/")

        user_input = self.wait.until(EC.presence_of_element_located((By.NAME, "username")))
        user_input.clear()
        user_input.send_keys("test_dr_smith")

        pwd_input = driver.find_element(By.NAME, "password")
        pwd_input.clear()
        pwd_input.send_keys("SecurePassword123!")

        driver.find_element(By.XPATH, "//button[@type='submit']").click()

        # 3. Assert successful redirect to doctor dashboard
        self.wait.until(EC.url_contains("/doctor/"))
        self.assertIn("/doctor/", driver.current_url)