from django.contrib import admin
from .models import (
    DoctorProfile,
    Patient,
    MedicationLog,
    Medication,
    PatientVital,
    PatientThreshold,
    PatientCaseSheetNote,
    AIRiskAssessment,
    Appointment,
    EmergencyAlert,
    DiagnosticReport,
    SecureMessage,
)

admin.site.register(DoctorProfile)
admin.site.register(Patient)
admin.site.register(MedicationLog)
admin.site.register(Medication)
admin.site.register(PatientVital)
admin.site.register(PatientThreshold)
admin.site.register(PatientCaseSheetNote)
admin.site.register(AIRiskAssessment)
admin.site.register(Appointment)
admin.site.register(EmergencyAlert)
admin.site.register(DiagnosticReport)
admin.site.register(SecureMessage)
