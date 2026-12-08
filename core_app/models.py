from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User

# 1. Doctor Profile Table
class DoctorProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='doctor_profile')
    specialization = models.CharField(max_length=100, default="General Practitioner")
    age = models.PositiveIntegerField(null=True, blank=True)

    def __str__(self):
        return f"Dr. {self.user.get_full_name() or self.user.username}"

# 2. Patient Table (Doctors can add patients)
class Patient(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True, related_name='patient_profile')
    doctor = models.ForeignKey(DoctorProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_patients')
    name = models.CharField(max_length=100)
    age = models.PositiveIntegerField() # Mandatory field
    phone = models.CharField(max_length=15, default="919876543210", help_text="Enter phone number with country code without + (e.g. 919876543210)")
    condition = models.CharField(max_length=50, default='general')
    must_change_password = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class PatientSymptomEntry(models.Model):
    SEVERITY_CHOICES = [(value, f'{value}/10') for value in range(1, 11)]

    patient = models.ForeignKey(
        Patient, on_delete=models.CASCADE, related_name='symptom_entries'
    )
    symptom = models.CharField(max_length=120)
    severity = models.PositiveSmallIntegerField(choices=SEVERITY_CHOICES)
    notes = models.TextField(blank=True)
    logged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-logged_at']

    def __str__(self):
        return f'{self.patient.name} - {self.symptom} ({self.severity}/10)'

# 3. Medication Log Table (To track daily dose)
class MedicationLog(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='logs')
    date = models.DateField(auto_now_add=True)
    morning_dose = models.BooleanField(default=False)
    afternoon_dose = models.BooleanField(default=False)
    evening_dose = models.BooleanField(default=False)
    missed_any = models.BooleanField(default=False) # For AI prediction later

    def __str__(self):
        return f"{self.patient.name} - {self.date}"

class PatientVital(models.Model):
    """Logs daily health metrics (Phase 1)."""
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='vitals')
    systolic_bp = models.IntegerField(help_text="mmHg")
    diastolic_bp = models.IntegerField(help_text="mmHg")
    heart_rate = models.IntegerField(help_text="BPM")
    blood_sugar = models.FloatField(help_text="mg/dL")
    spo2_level = models.FloatField(help_text="%")
    logged_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.patient.name} - Vitals ({self.logged_at.strftime('%Y-%m-%d %H:%M')})"


class PatientThreshold(models.Model):
    patient = models.OneToOneField(Patient, on_delete=models.CASCADE, related_name='thresholds')
    min_systolic_bp = models.IntegerField(default=90, help_text="Minimum safe systolic BP")
    max_systolic_bp = models.IntegerField(default=140, help_text="Maximum safe systolic BP")
    min_diastolic_bp = models.IntegerField(default=60, help_text="Minimum safe diastolic BP")
    max_diastolic_bp = models.IntegerField(default=90, help_text="Maximum safe diastolic BP")
    min_blood_sugar = models.FloatField(default=70, help_text="Minimum safe blood sugar")
    max_blood_sugar = models.FloatField(default=180, help_text="Maximum safe blood sugar")
    min_spo2 = models.FloatField(default=90, help_text="Minimum safe oxygen saturation")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.patient.name} threshold settings"


class PatientCaseSheetNote(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='case_sheet_notes')
    doctor = models.ForeignKey(DoctorProfile, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    patient_read_at = models.DateTimeField(null=True, blank=True)
    clinical_impression = models.TextField()
    recommended_action = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        ordering = ['-created_at']


class AIRiskAssessment(models.Model):
    """Stores AI/ML risk evaluations linked to vital logs (Phase 1)."""
    RISK_LEVEL_CHOICES = [
        ('LOW', 'Low Risk'),
        ('MODERATE', 'Moderate Risk'),
        ('HIGH', 'High Risk'),
        ('CRITICAL', 'Critical Risk'),
    ]

    vital = models.OneToOneField(PatientVital, on_delete=models.CASCADE, related_name='ai_assessment')
    risk_score = models.FloatField(help_text="Relative rule-based screening score 0.00 - 1.00; not a probability")
    risk_level = models.CharField(max_length=20, choices=RISK_LEVEL_CHOICES)
    predicted_condition = models.CharField(max_length=150, null=True, blank=True)
    recommendation = models.TextField(null=True, blank=True)
    assessed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.vital.patient.name} - {self.risk_level} ({self.risk_score})"

class Medication(models.Model):
    DOSE_SCHEDULE_CHOICES = [
        ('NOT_SPECIFIED', 'Not specified'),
        ('BEFORE_MEAL', 'Before meal'),
        ('AFTER_MEAL', 'After meal'),
        ('FIXED_TIME', 'Fixed time'),
    ]

    PHARMACY_STATUS_CHOICES = [
        ('IN_STOCK', 'In Stock'),
        ('DUE_FOR_REFILL', 'Due for Refill'),
        ('REFILL_REQUESTED', 'Refill Requested'),
        ('VERIFIED_DISPENSED', 'Verified & Dispensed'),
        ('OVERDUE', 'Refill Overdue'),
    ]

    patient = models.ForeignKey('Patient', on_delete=models.CASCADE, related_name='medications')
    prescribed_by = models.ForeignKey(DoctorProfile, on_delete=models.SET_NULL, null=True, blank=True)
    medicine_name = models.CharField(max_length=100)
    dosage = models.CharField(max_length=50)
    timing = models.CharField(max_length=50)
    dose_schedule_type = models.CharField(
        max_length=20,
        choices=DOSE_SCHEDULE_CHOICES,
        default='NOT_SPECIFIED',
    )
    scheduled_time = models.TimeField(null=True, blank=True)
    is_taken_today = models.BooleanField(default=False)
    total_quantity = models.PositiveIntegerField(default=30)
    remaining_pills = models.PositiveIntegerField(default=30)
    refill_due_date = models.DateField(null=True, blank=True)
    last_refilled_date = models.DateField(null=True, blank=True)
    pharmacy_status = models.CharField(
        max_length=25,
        choices=PHARMACY_STATUS_CHOICES,
        default='IN_STOCK',
    )
    last_taken_date = models.DateField(null=True, blank=True) 
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_taken_for_today(self):
        return bool(self.is_taken_today and self.last_taken_date == timezone.now().date())

    @property
    def refill_latency_days(self):
        """Days elapsed past refill_due_date if the refill has not been dispensed."""
        if not self.refill_due_date:
            return 0
        today = timezone.now().date()
        if today > self.refill_due_date and self.pharmacy_status in {'DUE_FOR_REFILL', 'REFILL_REQUESTED', 'OVERDUE'}:
            return (today - self.refill_due_date).days
        return 0

    def refresh_refill_status(self, today=None):
        """Synchronize pharmacy_status with remaining_pills and refill_due_date."""
        today = today or timezone.now().date()
        if self.refill_due_date and today > self.refill_due_date and self.pharmacy_status != 'VERIFIED_DISPENSED':
            self.pharmacy_status = 'OVERDUE'
        elif self.remaining_pills <= 5 or (self.refill_due_date and (self.refill_due_date - today).days <= 3):
            if self.pharmacy_status not in {'REFILL_REQUESTED', 'OVERDUE'}:
                self.pharmacy_status = 'DUE_FOR_REFILL'
        elif self.pharmacy_status not in {'REFILL_REQUESTED', 'VERIFIED_DISPENSED'}:
            self.pharmacy_status = 'IN_STOCK'

    def __str__(self):
        username = self.patient.user.username if (self.patient and self.patient.user) else getattr(self.patient, 'name', 'Unknown')
        return f"{self.medicine_name} - {username}"


class MedicationDoseLog(models.Model):
    DOSE_SLOT_CHOICES = [
        ('MORNING', 'Morning'),
        ('AFTERNOON', 'Afternoon'),
        ('EVENING', 'Evening'),
        ('FIXED_TIME', 'Fixed time'),
    ]

    medication = models.ForeignKey(
        Medication, on_delete=models.CASCADE, related_name='dose_logs'
    )
    dose_date = models.DateField()
    dose_slot = models.CharField(max_length=12, choices=DOSE_SLOT_CHOICES)
    logged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-dose_date', '-logged_at']
        constraints = [
            models.UniqueConstraint(
                fields=['medication', 'dose_date', 'dose_slot'],
                name='unique_medication_dose_per_day_slot',
            ),
        ]

    def __str__(self):
        return f'{self.medication} - {self.get_dose_slot_display()} on {self.dose_date}'


class Appointment(models.Model):
    STATUS_CHOICES = [
        ('SCHEDULED', 'Scheduled'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    TYPE_CHOICES = [
        ('ROUTINE', 'Routine Checkup'),
        ('CRITICAL', 'Critical Follow-up'),
    ]

    # Note: Foreign key names match your project setup (Doctor Profile & Patient Profile)
    doctor = models.ForeignKey('DoctorProfile', on_delete=models.CASCADE, related_name='appointments')
    patient = models.ForeignKey('Patient', on_delete=models.CASCADE, related_name='appointments')
    scheduled_date = models.DateField()
    scheduled_time = models.TimeField()
    appointment_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='ROUTINE')
    reason = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='SCHEDULED')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['scheduled_date', 'scheduled_time']

    def __str__(self):
        return f"{self.get_appointment_type_display()} - {self.patient.user.username} on {self.scheduled_date}"

class EmergencyAlert(models.Model):
    ALERT_TYPES = (
        ('SOS', 'Manual SOS Button'),
        ('CRITICAL_VITALS', 'Critical Vitals Threshold'),
    )

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='alerts')
    doctor = models.ForeignKey(DoctorProfile, on_delete=models.CASCADE, related_name='alerts')
    alert_type = models.CharField(max_length=20, choices=ALERT_TYPES, default='SOS')
    message = models.TextField()
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.alert_type} - {self.patient.name}"

class DiagnosticReport(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='diagnostic_reports')
    report_file = models.FileField(upload_to='diagnostic_reports/')
    summary = models.TextField()
    status_flag = models.CharField(max_length=50, default='Document Insights Normal')
    flagged_data = models.JSONField(default=list, blank=True) # Metrics like Glucose, Cholesterol
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.patient.name} - Report ({self.created_at.strftime('%Y-%m-%d')})"


class SecureMessage(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='secure_messages')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_messages')
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_messages')
    subject = models.CharField(max_length=150)
    body = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.subject} - {self.sender.username} to {self.receiver.username}"
