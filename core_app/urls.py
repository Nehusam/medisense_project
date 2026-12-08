from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path(
        'reset-password/',
        auth_views.PasswordResetView.as_view(
            template_name='simple_password_reset.html',
            email_template_name='registration/password_reset_email.html',
            subject_template_name='registration/password_reset_subject.txt',
            success_url=reverse_lazy('password_reset_done'),
        ),
        name='simple_password_reset',
    ),
    path(
        'reset-password/sent/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'reset-password/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'reset-password/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('patient/', views.patient_dashboard_view, name='patient_dashboard'),
    path('patient/first-login/password/', views.initial_password_change_view, name='initial_password_change'),
    path('patient/symptoms/add/', views.log_symptom_entry_view, name='log_symptom_entry'),
    path('patient/clinical-note/<int:note_id>/mark-read/', views.mark_case_note_read, name='mark_case_note_read'),
    path('add-patient/', views.add_patient, name='add_patient'),
    path('doctor/patients/create/', views.create_patient_account_view, name='create_patient_account'),
    path('doctor/', views.doctor_dashboard, name='doctor_dashboard'), 
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'), 
    path('upload-report/', views.upload_report_view, name='upload_report'),
    path('log-vitals/', views.log_vitals_view, name='log_vitals'),
    path('api/vitals-history/', views.vitals_history_api, name='vitals_history_api'),
    path('patient/<int:patient_id>/modal/', views.patient_modal, name='patient_modal'),
    path('delete-user/<int:user_id>/', views.delete_user, name='delete_user'),
    path('doctor/patient/<int:patient_id>/', views.patient_detail_view, name='patient_detail'),
    path('doctor/patient/<int:patient_id>/case-sheet/', views.patient_case_sheet_view, name='patient_case_sheet'),
    path('doctor/patient/<int:patient_id>/case-sheet/export-pdf/', views.export_case_sheet_pdf, name='export_case_sheet_pdf'),
    path('doctor/patient/<int:patient_id>/thresholds/', views.update_patient_thresholds, name='update_patient_thresholds'),
    path('doctor/patient/<int:patient_id>/add-medication/', views.add_medication_view, name='add_medication'),
    path('doctor/patient/<int:patient_id>/delete-medication/<int:med_id>/', views.delete_medication_view, name='delete_medication'),
    path('patient/toggle-medication/<int:med_id>/', views.toggle_medication_view, name='toggle_medication'),
    path('patient/medication/<int:med_id>/log-dose/', views.log_medication_dose_view, name='log_medication_dose'),
    path('patient/request-refill/<int:med_id>/', views.request_refill_view, name='request_refill'),
    path('admin-dashboard/verify-refill/<int:med_id>/', views.verify_pharmacy_refill_view, name='verify_pharmacy_refill'),
    path('admin-dashboard/assign-doctor/<int:patient_id>/', views.assign_patient_doctor_view, name='assign_patient_doctor'),
    path('schedule/add/', views.schedule_appointment_view, name='schedule_appointment'),
    path('doctor/patient/<int:patient_id>/create-appointment/', views.create_appointment_view, name='create_appointment'),
    path('trigger-sos/', views.trigger_sos_alert, name='trigger_sos_alert'),
    path('check-emergencies/', views.check_emergencies, name='check_emergencies'),
    path('resolve-alert/<int:alert_id>/', views.resolve_alert, name='resolve_alert'),
    path('inbox/', views.inbox_view, name='inbox'),
    path('inbox/<int:patient_id>/', views.inbox_view, name='inbox_thread'),
    path('message/<int:message_id>/', views.message_detail_view, name='message_detail'),
    path('send-message/<int:patient_id>/', views.send_message_view, name='send_message'),
    
    
]
