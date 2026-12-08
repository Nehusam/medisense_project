import re
import json
import os
from datetime import datetime, timedelta
from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, Http404, HttpResponseForbidden
from django.core.exceptions import ValidationError
from django.utils.http import url_has_allowed_host_and_scheme
from django.db.models import OuterRef, Q, Subquery
from django.contrib.auth.models import User
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.contrib.auth import authenticate, login, logout
from django.utils import timezone
from django.utils.dateparse import parse_time
from django.views.decorators.cache import never_cache
from django.template.loader import render_to_string
from django.http import JsonResponse
from io import BytesIO
from xml.sax.saxutils import escape
from .models import Patient, DoctorProfile, PatientVital, PatientThreshold, PatientCaseSheetNote, PatientSymptomEntry, AIRiskAssessment, Medication, MedicationDoseLog, MedicationLog, Appointment, EmergencyAlert, DiagnosticReport, SecureMessage
from .medication_schedules import medication_dose_slots
from .ml_features import build_patient_behavioral_features
from .forms import DoctorPatientOnboardingForm, PatientSymptomEntryForm, SecureMessageForm
from .ai_services import analyze_diagnostic_report

def _get_doctor_patient_or_404(request, patient_id):
    try:
        doctor = request.user.doctor_profile
    except DoctorProfile.DoesNotExist:
        raise Http404

    return get_object_or_404(Patient, id=patient_id, doctor=doctor)

def _assess_vitals(patient, systolic_bp, diastolic_bp, heart_rate, blood_sugar, spo2_level):
    thresholds = PatientThreshold.objects.filter(patient=patient).first()
    min_systolic = thresholds.min_systolic_bp if thresholds else 90
    max_systolic = thresholds.max_systolic_bp if thresholds else 140
    min_diastolic = thresholds.min_diastolic_bp if thresholds else 60
    max_diastolic = thresholds.max_diastolic_bp if thresholds else 90
    min_blood_sugar = thresholds.min_blood_sugar if thresholds else 70
    max_blood_sugar = thresholds.max_blood_sugar if thresholds else 180
    min_spo2 = thresholds.min_spo2 if thresholds else 90

    critical = (
        systolic_bp >= 180
        or diastolic_bp >= 120
        or heart_rate < 40
        or heart_rate > 150
        or blood_sugar >= 300
        or spo2_level < 90
    )
    if critical:
        return (
            0.95,
            'CRITICAL',
            'Critical vital readings detected',
            'These readings need urgent clinical review. This screening result is not a diagnosis.',
        )

    outside_targets = (
        systolic_bp < min_systolic
        or systolic_bp > max_systolic
        or diastolic_bp < min_diastolic
        or diastolic_bp > max_diastolic
        or blood_sugar < min_blood_sugar
        or blood_sugar > max_blood_sugar
        or spo2_level < min_spo2
    )
    if outside_targets:
        return (
            0.70,
            'HIGH',
            'One or more readings are outside configured targets',
            'Review these readings with your care team. This screening result is not a diagnosis.',
        )

    near_targets = (
        systolic_bp >= max_systolic - 10
        or diastolic_bp >= max_diastolic - 5
        or blood_sugar >= max_blood_sugar - 20
        or spo2_level <= min_spo2 + 2
    )
    if near_targets:
        return (
            0.40,
            'MODERATE',
            'Readings are near configured target limits',
            'Continue monitoring and discuss persistent changes with your care team.',
        )

    return (
        0.10,
        'LOW',
        'Readings are within configured targets',
        'Continue routine monitoring and follow your care team’s guidance.',
    )

def register_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        full_name = request.POST.get('first_name', '').strip()
        age_str = request.POST.get('age', '').strip()
        phone = request.POST.get('phone', '').strip() 
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')
        role = request.POST.get('role', 'patient')
        report_file = request.FILES.get('report_file')

        
        if not all([username, email, full_name, age_str, phone, password, confirm_password]):
            messages.error(request, "Please enter all required fields.")
            return render(request, 'register.html')

        name_parts = full_name.split()
        if len(name_parts) < 2:
            messages.error(request, "Please enter your full name (first and last name).")
            return render(request, 'register.html')

        email_regex = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
        if not re.match(email_regex, email):
            messages.error(request, "Please enter a valid email address.")
            return render(request, 'register.html')

        try:
            age = int(age_str)
            if age <= 0 or age > 120:
                messages.error(request, "Please enter a valid age between 1 and 120.")
                return render(request, 'register.html')
        except ValueError:
            messages.error(request, "Age must be a valid number.")
            return render(request, 'register.html')

        if len(password) < 8:
            messages.error(request, "Password must be at least 8 characters long.")
            return render(request, 'register.html')
            
        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, 'register.html')

        if report_file:
            file_ext = os.path.splitext(report_file.name)[1].lower()
            if file_ext not in {'.pdf', '.jpg', '.jpeg', '.png'}:
                messages.error(request, "Invalid report format. Upload a PDF, PNG, or JPEG file.")
                return render(request, 'register.html')

        if User.objects.filter(username__iexact=username).exists():
            messages.error(request, f"Username '{username}' is already taken.")
            return render(request, 'register.html')

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, f"Email '{email}' is already registered.")
            return render(request, 'register.html')

        try:
            first_name = name_parts[0]
            last_name = ' '.join(name_parts[1:])

            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    is_active=True
                )

                if role == 'doctor':
                    DoctorProfile.objects.create(user=user, age=age)
                else:
                    patient = Patient.objects.create(
                        user=user,
                        name=full_name,
                        age=age,
                        phone=phone
                    )

                    if report_file:
                        analysis_result = analyze_diagnostic_report(report_file, report_file.name)
                        report_file.seek(0)
                        DiagnosticReport.objects.create(
                            patient=patient,
                            summary=analysis_result.get('summary', 'Report uploaded for review.'),
                            status_flag=analysis_result.get('status_flag', 'Diagnostic Analysis Completed'),
                            flagged_data=analysis_result.get('flagged_data', []),
                            report_file=report_file,
                        )

            messages.success(request, "Registration successful! You can now log in immediately.")
            return redirect('login')

        except Exception as e:
            messages.error(request, f"Database Error: {str(e)}")
            return render(request, 'register.html')

    return render(request, 'register.html')

def login_view(request):
    portal = request.POST.get('portal', request.GET.get('portal', 'patient'))
    if portal not in {'patient', 'doctor', 'caregiver'}:
        portal = 'patient'

    # Capture 'next' URL parameter for post-login redirection
    next_url = request.POST.get('next', request.GET.get('next', ''))
    if next_url and not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = ''

    if request.method == 'POST':
        username_or_email = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        if not username_or_email or not password:
            messages.error(request, "Please enter both credentials.")
            return render(request, 'login.html', {'portal': portal, 'next': next_url})

        # 1. Support Email or Username authentication
        username = username_or_email
        if '@' in username_or_email:
            try:
                user_obj = User.objects.get(email__iexact=username_or_email)
                username = user_obj.username
            except (User.DoesNotExist, User.MultipleObjectsReturned):
                pass  # Fallback to authenticating with the raw input string

        # 2. Authenticate against Django backend
        user = authenticate(request, username=username, password=password)

        if user is not None:
            if not user.is_active:
                messages.error(request, "This account is inactive. Please contact system admin.")
                return render(request, 'login.html', {'portal': portal, 'next': next_url})

            login(request, user)

            if Patient.objects.filter(
                user=user, must_change_password=True
            ).exists():
                return redirect('initial_password_change')

            # 3. Honor 'next' parameter if user was redirected from a protected URL
            if next_url:
                return redirect(next_url)

            # 4. Smart Role-Based Routing
            if user.is_superuser or user.is_staff:
                return redirect('admin_dashboard')
            elif hasattr(user, 'doctorprofile') or hasattr(user, 'doctor_profile'):
                return redirect('doctor_dashboard')
            elif hasattr(user, 'caregiver') or hasattr(user, 'caregiverprofile'):
                return redirect('caregiver_dashboard')
            else:
                return redirect('patient_dashboard')
        else:
            messages.error(request, "Invalid username/email or password.")

    return render(request, 'login.html', {'portal': portal, 'next': next_url})


@login_required
@never_cache
def initial_password_change_view(request):
    patient = get_object_or_404(Patient, user=request.user)
    if not patient.must_change_password:
        return redirect('patient_dashboard')

    form = PasswordChangeForm(request.user, request.POST or None)
    for name, field in form.fields.items():
        field.widget.attrs.update({
            'class': 'w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-cyan-400',
            'autocomplete': 'current-password' if name == 'old_password' else 'new-password',
        })
    if request.method == 'POST' and form.is_valid():
        form.save()
        patient.must_change_password = False
        patient.save(update_fields=['must_change_password'])
        update_session_auth_hash(request, request.user)
        messages.success(request, 'Your password has been updated.')
        return redirect('patient_dashboard')

    return render(request, 'initial_password_change.html', {'form': form})

@never_cache
def logout_view(request):
    logout(request)
    return redirect('home')

@login_required
@never_cache
def admin_dashboard(request):
    if not request.user.is_superuser and not request.user.is_staff:
        return redirect('login')

    role = request.GET.get('role', 'all')
    show_unassigned = request.GET.get('filter') == 'unassigned'
    search_query = request.GET.get('q', '').strip()

    today_date = timezone.now().date()
    pharmacy_medications = list(
        Medication.objects.filter(Q(patient__user__isnull=True) | Q(patient__user__is_active=True))
        .select_related('patient', 'patient__user', 'prescribed_by__user')
        .order_by('refill_due_date', '-created_at')
    )
    for med in pharmacy_medications:
        old_status = med.pharmacy_status
        med.refresh_refill_status(today=today_date)
        if med.pharmacy_status != old_status:
            med.save(update_fields=['pharmacy_status'])

    pending_refills_count = sum(
        1 for med in pharmacy_medications
        if med.pharmacy_status in {'DUE_FOR_REFILL', 'REFILL_REQUESTED', 'OVERDUE'}
    )
    
    if show_unassigned:  
        users = User.objects.filter(
            is_active=True,
            is_superuser=False,
            is_staff=False,
            patient_profile__isnull=False,
            patient_profile__doctor__isnull=True,
        ).order_by('-date_joined')
    else:
        users = User.objects.filter(is_active=True).order_by('-date_joined')
        if role == 'doctor':
            users = users.filter(doctor_profile__isnull=False)
        elif role == 'patient':
            users = users.filter(
                patient_profile__isnull=False,
                is_superuser=False,
                is_staff=False,
            )

    unassigned_patients_count = Patient.objects.filter(
        doctor__isnull=True,
        user__is_active=True,
        user__is_superuser=False,
        user__is_staff=False,
    ).count()

    if search_query:
        users = users.filter(
            Q(username__icontains=search_query)
            | Q(email__icontains=search_query)
            | Q(first_name__icontains=search_query)
            | Q(last_name__icontains=search_query)
        )

    doctors_list = DoctorProfile.objects.select_related('user').filter(user__is_active=True).order_by('user__username')
    refill_status_counts = {
        'in_stock': sum(1 for m in pharmacy_medications if m.pharmacy_status == 'IN_STOCK'),
        'due_or_requested': sum(1 for m in pharmacy_medications if m.pharmacy_status in {'DUE_FOR_REFILL', 'REFILL_REQUESTED'}),
        'overdue': sum(1 for m in pharmacy_medications if m.pharmacy_status == 'OVERDUE'),
        'verified': sum(1 for m in pharmacy_medications if m.pharmacy_status == 'VERIFIED_DISPENSED'),
    }

    context = {
        'users': users,
        'total_users': User.objects.filter(is_active=True).count(),
        'active_doctors': User.objects.filter(doctor_profile__user__is_active=True).count(),
        'active_patients': User.objects.filter(patient_profile__user__is_active=True, is_superuser=False, is_staff=False).count(),
        'unassigned_patients_count': unassigned_patients_count,
        'show_unassigned': show_unassigned,
        'selected_role': role,
        'pharmacy_medications': pharmacy_medications,
        'pending_refills_count': pending_refills_count,
        'search_query': search_query,
        'doctors_list': doctors_list,
        'active_prescriptions_count': len(pharmacy_medications),
        'refill_status_counts_json': json.dumps(refill_status_counts),
    }

    if request.headers.get('HX-Request'):
        return render(request, 'partials/admin_user_list.html', context)

    return render(request, 'admin_dashboard.html', context)

@login_required
@require_POST
def delete_user(request, user_id):
    if not request.user.is_staff and not request.user.is_superuser:
        return HttpResponseForbidden()

    if request.method == 'POST':
        if request.user.id == user_id:
            return HttpResponse(status=400)

        user_to_delete = get_object_or_404(User, id=user_id)
        user_to_delete.is_active = False
        user_to_delete.save()

        if request.headers.get('HX-Request'):
            total_users = User.objects.filter(is_active=True).count()
            active_doctors = User.objects.filter(doctor_profile__user__is_active=True).count()
            active_patients = User.objects.filter(
                patient_profile__user__is_active=True,
                is_superuser=False,
                is_staff=False,
            ).count()
            oob_html = (
                f'<p id="stat-total-users" hx-swap-oob="true" class="text-2xl font-bold text-white mt-1">{total_users}</p>'
                f'<p id="stat-active-doctors" hx-swap-oob="true" class="text-2xl font-bold text-sky-400 mt-1">{active_doctors}</p>'
                f'<p id="stat-active-patients" hx-swap-oob="true" class="text-2xl font-bold text-emerald-400 mt-1">{active_patients}</p>'
            )
            return HttpResponse(oob_html, status=200)

        return HttpResponse("", status=200)

    return HttpResponse(status=400)


@login_required
@require_POST
def assign_patient_doctor_view(request, patient_id):
    if not request.user.is_staff and not request.user.is_superuser:
        return HttpResponseForbidden()

    patient = get_object_or_404(Patient, id=patient_id)
    doctor_id = request.POST.get('doctor_id')
    if not doctor_id:
        messages.error(request, "Please select a doctor to assign.")
        return redirect('admin_dashboard')

    doctor = get_object_or_404(DoctorProfile, id=doctor_id, user__is_active=True)
    patient.doctor = doctor
    patient.save(update_fields=['doctor'])
    messages.success(request, f"Assigned {patient.name} to Dr. {doctor.user.get_full_name() or doctor.user.username}.")
    return redirect('admin_dashboard')

@login_required
@never_cache
def patient_dashboard_view(request):
    try:
        patient_profile = Patient.objects.get(user=request.user)
    except Patient.DoesNotExist:
        patient_profile = None

    latest_vital = None
    medications = []
    upcoming_appointments = []
    adherence_rate = 0
    vitals_history = []
    latest_report = None
    case_notes = PatientCaseSheetNote.objects.none()
    symptom_entries = PatientSymptomEntry.objects.none()

    today = timezone.now().date()

    if patient_profile:
        # Dynamic Daily Reset: Ensure any medications from previous days are reset to not taken
        Medication.objects.filter(
            patient=patient_profile,
            is_taken_today=True
        ).exclude(last_taken_date=today).update(is_taken_today=False)

        latest_vital = PatientVital.objects.filter(patient=patient_profile).order_by('-logged_at').first()
        medications = list(
            Medication.objects.filter(patient=patient_profile).order_by('-created_at')
        )
        _attach_dose_statuses(medications, today=today)
        case_notes = PatientCaseSheetNote.objects.filter(patient=patient_profile).select_related('doctor__user')[:10]
        symptom_entries = PatientSymptomEntry.objects.filter(patient=patient_profile)[:5]
        
        latest_report = DiagnosticReport.objects.filter(patient=patient_profile).order_by('-created_at').first()

        upcoming_appointments = Appointment.objects.filter(
            patient=patient_profile,
            status='SCHEDULED',
            scheduled_date__gte=today
        ).order_by('scheduled_date', 'scheduled_time')

        expected_doses = sum(len(med.dose_statuses) for med in medications)
        taken_doses = sum(
            1 for med in medications for dose in med.dose_statuses if dose['taken']
        )
        if expected_doses:
            adherence_rate = round((taken_doses / expected_doses) * 100)

        vitals_qs = list(PatientVital.objects.filter(patient=patient_profile).order_by('-logged_at')[:10])
        vitals_qs.reverse() 

        for v in vitals_qs:
            vitals_history.append({
                'timestamp': v.logged_at.strftime('%b %d, %H:%M') if getattr(v, 'logged_at', None) else '',
                'systolic': v.systolic_bp if getattr(v, 'systolic_bp', None) else 0,
                'diastolic': v.diastolic_bp if getattr(v, 'diastolic_bp', None) else 0,
                'glucose': float(v.blood_sugar) if getattr(v, 'blood_sugar', None) else 0,
                'heart_rate': v.heart_rate if getattr(v, 'heart_rate', None) else 0,
                'spo2': float(v.spo2_level) if getattr(v, 'spo2_level', None) else 0,
            })

    context = {
        'patient': patient_profile,
        'latest_vital': latest_vital,
        'medications': medications,
        'upcoming_appointments': upcoming_appointments,
        'adherence_rate': adherence_rate,
        'vitals_history_json': json.dumps(vitals_history),
        'latest_report': latest_report,
        'case_notes': case_notes,
        'symptom_entries': symptom_entries,
        'symptom_form': PatientSymptomEntryForm(),
        'today': today,
    }

    return render(request, 'patient_dashboard.html', context)


def _attach_dose_statuses(medications, *, today):
    """Attach today's per-slot completion state to a list of medications."""
    if not medications:
        return medications

    taken_by_medication = {}
    for medication_id, dose_slot in MedicationDoseLog.objects.filter(
        medication_id__in=[med.id for med in medications],
        dose_date=today,
    ).values_list('medication_id', 'dose_slot'):
        taken_by_medication.setdefault(medication_id, set()).add(dose_slot)

    for medication in medications:
        slots = medication_dose_slots(medication)
        taken_slots = taken_by_medication.get(medication.id, set())
        # Retain a single legacy daily checkmark as one dose when no new
        # dose-level record exists. Older records cannot identify other slots.
        if (
            not taken_slots
            and medication.is_taken_today
            and medication.last_taken_date == today
            and slots
        ):
            taken_slots = {slots[0][0]}

        medication.dose_statuses = [
            {'value': value, 'label': label, 'taken': value in taken_slots}
            for value, label in slots
        ]
        fully_taken = bool(slots) and all(value in taken_slots for value, _label in slots)
        medication.is_taken_today = fully_taken
        medication.last_taken_date = today if fully_taken else None

    return medications


@login_required
@require_POST
def log_symptom_entry_view(request):
    try:
        patient = Patient.objects.get(user=request.user)
    except Patient.DoesNotExist:
        messages.error(request, 'A patient profile is required to log symptoms.')
        return redirect('patient_dashboard')

    form = PatientSymptomEntryForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter a symptom and select a severity from 1 to 10.')
        return redirect('patient_dashboard')

    entry = form.save(commit=False)
    entry.patient = patient
    entry.save()
    messages.success(request, 'Your symptom entry was saved for your care team.')
    return redirect('patient_dashboard')

@login_required
def add_patient(request):
    try:
        current_doctor = request.user.doctor_profile
    except DoctorProfile.DoesNotExist:
        return redirect('doctor_dashboard')

    if request.method == 'POST':
        patient_id = request.POST.get('patient_id')
        condition = request.POST.get('condition', 'general')

        if patient_id:
            patient = get_object_or_404(Patient, id=patient_id, doctor__isnull=True)
            patient.doctor = current_doctor
            if condition:
                patient.condition = condition
            patient.save()

        return redirect('doctor_dashboard')

    unassigned_patients = Patient.objects.filter(doctor__isnull=True)

    context = {
        'unassigned_patients': unassigned_patients
    }
    return render(request, 'add_patient.html', context)


@login_required
@never_cache
def create_patient_account_view(request):
    try:
        doctor = request.user.doctor_profile
    except DoctorProfile.DoesNotExist:
        return HttpResponseForbidden('Only doctors can create patient accounts.')

    form = DoctorPatientOnboardingForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        today = timezone.localdate()
        with transaction.atomic():
            patient_user = User.objects.create_user(
                username=data['username'],
                email=data['email'],
                first_name=data['name'],
                password=data['temporary_password'],
            )
            patient = Patient.objects.create(
                user=patient_user,
                doctor=doctor,
                name=data['name'],
                age=data['age'],
                phone=data['phone'],
                condition=data['condition'],
                must_change_password=True,
            )

            if data['initial_medication_name']:
                quantity = 30
                Medication.objects.create(
                    patient=patient,
                    prescribed_by=doctor,
                    medicine_name=data['initial_medication_name'],
                    dosage=data['initial_medication_dosage'],
                    timing=data['initial_medication_timing'],
                    dose_schedule_type=data['initial_medication_schedule_type'],
                    scheduled_time=data['initial_medication_time'],
                    total_quantity=quantity,
                    remaining_pills=quantity,
                    last_refilled_date=today,
                    refill_due_date=today + timedelta(days=quantity),
                    pharmacy_status='IN_STOCK',
                )

        messages.success(
            request,
            f"Patient account created for {patient.name}. Share the username and "
            "temporary password securely; the patient must change it at first login.",
        )
        return redirect('doctor_dashboard')

    return render(request, 'create_patient.html', {'form': form})

@login_required
@require_POST
def log_vitals_view(request):
    try:
        patient_profile = Patient.objects.get(user=request.user)
    except Patient.DoesNotExist:
        messages.error(request, 'A patient profile is required to log vitals.')
        return redirect('patient_dashboard')

    try:
        required_fields = ('systolic_bp', 'diastolic_bp', 'heart_rate', 'blood_sugar', 'spo2_level')
        if any(not request.POST.get(field) for field in required_fields):
            raise ValueError('Complete all five vital measurements before submitting.')

        sys_bp = int(request.POST['systolic_bp'])
        dia_bp = int(request.POST['diastolic_bp'])
        hr = int(request.POST['heart_rate'])
        sugar = float(request.POST['blood_sugar'])
        spo2 = float(request.POST['spo2_level'])

        if not 40 <= sys_bp <= 300 or not 20 <= dia_bp <= 200 or sys_bp <= dia_bp:
            raise ValueError('Enter a valid systolic and diastolic blood pressure.')
        if not 20 <= hr <= 250:
            raise ValueError('Heart rate must be between 20 and 250 BPM.')
        if not 20 <= sugar <= 1000:
            raise ValueError('Blood glucose must be between 20 and 1000 mg/dL.')
        if not 50 <= spo2 <= 100:
            raise ValueError('SpO2 must be between 50 and 100 percent.')

        with transaction.atomic():
            vital_entry = PatientVital.objects.create(
                patient=patient_profile,
                systolic_bp=sys_bp,
                diastolic_bp=dia_bp,
                heart_rate=hr,
                blood_sugar=sugar,
                spo2_level=spo2
            )

            risk_score, risk_level, condition, recommendation = _assess_vitals(
                patient_profile,
                sys_bp,
                dia_bp,
                hr,
                sugar,
                spo2,
            )

            AIRiskAssessment.objects.create(
                vital=vital_entry,
                risk_score=risk_score,
                risk_level=risk_level,
                predicted_condition=condition,
                recommendation=recommendation
            )

        messages.success(request, f"Vitals logged! Screening index: {risk_score:.0%} ({risk_level})")

    except (ValueError, TypeError, OverflowError) as error:
        messages.error(request, str(error))
    except Exception:
        messages.error(request, 'Unable to save vitals. Check the submitted values and try again.')

    return redirect('patient_dashboard')


@login_required
@never_cache
def doctor_dashboard(request):
    try:
        current_doctor = request.user.doctor_profile
        today = timezone.now().date()
        assigned_patients = Patient.objects.filter(doctor=current_doctor)
        total_patients = assigned_patients.count()
        search_query = request.GET.get('q', '').strip()
        latest_risk = AIRiskAssessment.objects.filter(
            vital__patient=OuterRef('pk')
        ).order_by('-assessed_at').values('risk_level')[:1]
        latest_risk_at = AIRiskAssessment.objects.filter(
            vital__patient=OuterRef('pk')
        ).order_by('-assessed_at').values('assessed_at')[:1]
        assigned_patients = assigned_patients.annotate(
            latest_risk_level=Subquery(latest_risk),
            latest_risk_at=Subquery(latest_risk_at),
        )
        high_risk_patient_count = assigned_patients.filter(
            latest_risk_level__in=['HIGH', 'CRITICAL']
        ).count()
        follow_up_patients = list(assigned_patients.select_related('user'))
        patients = assigned_patients
        if search_query:
            patients = assigned_patients.filter(
                Q(name__icontains=search_query)
                | Q(user__username__icontains=search_query)
                | Q(user__first_name__icontains=search_query)
                | Q(user__last_name__icontains=search_query)
            )
        report_count = DiagnosticReport.objects.filter(patient__doctor=current_doctor).count()
        active_sos_alerts = EmergencyAlert.objects.filter(doctor=current_doctor, is_resolved=False).order_by('-created_at')
        doctor_case_notes_query = PatientCaseSheetNote.objects.filter(
            doctor=current_doctor
        ).select_related('patient').order_by('-created_at')
        unread_case_notes_count = doctor_case_notes_query.filter(patient_read_at__isnull=True).count()
        clinical_note_count = doctor_case_notes_query.count()
        doctor_case_notes = doctor_case_notes_query[:10]
        

        weekly_schedules = Appointment.objects.filter(
            doctor=current_doctor,
            status='SCHEDULED',
            scheduled_date__gte=today
        ).order_by('scheduled_date', 'scheduled_time')
        follow_up_queue = _build_doctor_follow_up_queue(
            current_doctor, follow_up_patients, today=today
        )

    except DoctorProfile.DoesNotExist:
        current_doctor = None
        patients = Patient.objects.none()
        follow_up_queue = []
        total_patients = 0
        active_sos_alerts = EmergencyAlert.objects.none()
        weekly_schedules = Appointment.objects.none()
        doctor_case_notes = PatientCaseSheetNote.objects.none()
        unread_case_notes_count = 0
        clinical_note_count = 0
        high_risk_patient_count = 0
        report_count = 0

    patients = list(patients)
    for patient in patients:
        behavioral_features = build_patient_behavioral_features(patient)
        patient.adherence_risk_score = behavioral_features['adherence_risk_score']
        patient.adherence_risk_level = behavioral_features['adherence_risk_level']
        patient.adherence_features = behavioral_features

    context = {
        'doctor': current_doctor,
        'patients': patients,
        'follow_up_queue': follow_up_queue,
        'total_patients': total_patients,
        'active_sos_alerts': active_sos_alerts,
        'weekly_schedules': weekly_schedules, 
        'doctor_case_notes': doctor_case_notes,
        'unread_case_notes_count': unread_case_notes_count,
        'high_risk_patient_count': high_risk_patient_count,
        'report_count': report_count,
        'clinical_note_count': clinical_note_count,
    }
    if request.headers.get('HX-Request'):
        return render(request, 'partials/doctor_patient_rows.html', context)

    return render(request, 'doctor_dashboard.html', context)


def _build_doctor_follow_up_queue(doctor, patients, *, today, limit=12):
    """Build a short dashboard queue from current clinical and scheduling data."""
    queue = []
    recent_cutoff = today - timedelta(days=30)

    for patient in patients:
        risk_level = patient.latest_risk_level
        risk_at = patient.latest_risk_at
        if (
            risk_level in {'HIGH', 'CRITICAL'}
            and risk_at
            and timezone.localtime(risk_at).date() >= recent_cutoff
        ):
            priority = 0 if risk_level == 'CRITICAL' else 1
            queue.append({
                'patient': patient,
                'kind': 'vital',
                'priority': priority,
                'sort_at': risk_at,
                'title': f'{risk_level.title()} vitals screening',
                'detail': 'Review the latest vitals screening and its recommendation.',
            })

    overdue_medications = Medication.objects.filter(
        patient__doctor=doctor,
        refill_due_date__lt=today,
        pharmacy_status__in=['DUE_FOR_REFILL', 'REFILL_REQUESTED', 'OVERDUE'],
    ).select_related('patient', 'patient__user').order_by('refill_due_date')
    for medication in overdue_medications:
        overdue_days = (today - medication.refill_due_date).days
        queue.append({
            'patient': medication.patient,
            'kind': 'refill',
            'priority': 2,
            'sort_at': _timeline_datetime(medication.refill_due_date),
            'title': 'Overdue medication refill',
            'detail': f'{medication.medicine_name} · {overdue_days} day(s) overdue.',
        })

    now_time = timezone.localtime().time()
    upcoming_appointments = Appointment.objects.filter(
        doctor=doctor,
        status='SCHEDULED',
        scheduled_date__lte=today + timedelta(days=7),
    ).filter(
        Q(scheduled_date__gt=today)
        | Q(scheduled_date=today, scheduled_time__gte=now_time)
    ).select_related('patient', 'patient__user').order_by(
        'scheduled_date', 'scheduled_time'
    )
    for appointment in upcoming_appointments:
        scheduled_at = datetime.combine(
            appointment.scheduled_date, appointment.scheduled_time
        )
        queue.append({
            'patient': appointment.patient,
            'kind': 'appointment',
            'priority': 3,
            'sort_at': _timeline_datetime(scheduled_at),
            'title': 'Upcoming appointment',
            'detail': (
                f"{appointment.scheduled_date:%b %d} at "
                f"{appointment.scheduled_time:%H:%M} · "
                f"{appointment.get_appointment_type_display()}"
            ),
        })

    return sorted(
        queue,
        key=lambda item: (item['priority'], item['sort_at']),
    )[:limit]


@login_required
@require_POST
def mark_case_note_read(request, note_id):
    note = get_object_or_404(
        PatientCaseSheetNote,
        id=note_id,
        patient__user=request.user,
    )
    if note.patient_read_at is None:
        note.patient_read_at = timezone.now()
        note.save(update_fields=['patient_read_at'])

    return redirect('patient_dashboard')

@login_required
def patient_modal(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    return render(request, 'partials/patient_modal_partial.html', {'patient': patient})


def home_view(request):
    return render(request, 'home.html')


@login_required
def upload_report_view(request):
    if request.method == 'POST':
        report_file = request.FILES.get('report_file')

        if not report_file:
            messages.error(request, "Please select a file before clicking Analyze.")
            return redirect('patient_dashboard')

        allowed_extensions = ['.pdf', '.jpg', '.jpeg', '.png']
        file_ext = report_file.name.lower()[report_file.name.rfind('.'):]
        if file_ext not in allowed_extensions:
            messages.error(request, "Invalid file format. Please upload a PDF, PNG, or JPEG file.")
            return redirect('patient_dashboard')

        try:
            patient_profile = Patient.objects.get(user=request.user)

            # Run AI Clinical Diagnostic Report Analysis
            analysis_result = analyze_diagnostic_report(report_file, report_file.name)
            summary_text = analysis_result.get('summary', f"Report '{report_file.name}' analyzed.")
            status_text = analysis_result.get('status_flag', 'Diagnostic Analysis Completed')
            flags = analysis_result.get('flagged_data', [])

            DiagnosticReport.objects.create(
                patient=patient_profile,
                report_file=report_file,
                summary=summary_text,
                status_flag=status_text,
                flagged_data=flags
            )

            messages.success(request, f"✓ Report '{report_file.name}' analyzed by AI: {status_text}")

        except Patient.DoesNotExist:
            messages.error(request, "Patient profile not found.")
        except Exception as e:
            messages.error(request, f"Failed to process report: {str(e)}")

        return redirect('patient_dashboard')

    return redirect('patient_dashboard')

@login_required
def vitals_history_api(request):
    try:
        patient = Patient.objects.get(user=request.user)
        vitals_qs = PatientVital.objects.filter(patient=patient).order_by('-logged_at')[:10]
        vitals = reversed(list(vitals_qs)) 

        data = {
            'labels': [v.logged_at.strftime('%b %d, %H:%M') for v in vitals],
            'systolic': [v.systolic_bp for v in vitals],
            'diastolic': [v.diastolic_bp for v in vitals],
            'glucose': [v.blood_sugar for v in vitals],
            'hr': [v.heart_rate for v in vitals],
            'spo2': [v.spo2_level for v in vitals],
        }
    except Patient.DoesNotExist:
        data = {'labels': [], 'systolic': [], 'diastolic': [], 'glucose': [], 'hr': [], 'spo2': []}

    script_response = f"""
    <script>
        if (window.updateVitalsChart) {{
            window.updateVitalsChart({json.dumps(data)});
        }}
    </script>
    """
    return HttpResponse(script_response)

@login_required
def patient_detail_view(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    latest_vital = PatientVital.objects.filter(patient=patient).order_by('-logged_at').first()
    latest_report = DiagnosticReport.objects.filter(patient=patient).order_by('-created_at').first()
    today = timezone.now().date()
    Medication.objects.filter(
        patient=patient,
        is_taken_today=True
    ).exclude(last_taken_date=today).update(is_taken_today=False)
    medications = list(
        Medication.objects.filter(patient=patient).order_by('-created_at')
    )
    _attach_dose_statuses(medications, today=today)
    behavioral_features = build_patient_behavioral_features(patient, today=today)
    patient_timeline = _build_patient_timeline(patient)
    
    context = {
        'patient': patient,
        'latest_vital': latest_vital,
        'latest_report': latest_report,
        'medications': medications,
        'behavioral_features': behavioral_features,
        'patient_timeline': patient_timeline,
        'today': today,
    }
    return render(request, 'patient_detail.html', context)


def _timeline_datetime(value):
    """Normalize date and datetime values so timeline events sort consistently."""
    if not isinstance(value, datetime):
        value = datetime.combine(value, datetime.min.time())
    if timezone.is_naive(value):
        return timezone.make_aware(value)
    return value


def _build_patient_timeline(patient, limit=50):
    """Collect recent clinical and treatment events for a patient's timeline."""
    events = []

    def add(event_type, occurred_at, title, description):
        events.append({
            'type': event_type,
            'occurred_at': _timeline_datetime(occurred_at),
            'title': title,
            'description': description,
        })

    for vital in PatientVital.objects.filter(patient=patient).order_by('-logged_at')[:limit]:
        add(
            'vital', vital.logged_at, 'Vitals recorded',
            f"BP {vital.systolic_bp}/{vital.diastolic_bp} mmHg; "
            f"HR {vital.heart_rate} bpm; glucose {vital.blood_sugar:g} mg/dL; "
            f"SpO2 {vital.spo2_level:g}%",
        )

    for log in MedicationLog.objects.filter(patient=patient).order_by('-date', '-id')[:limit]:
        doses = (
            ('Morning', log.morning_dose),
            ('Afternoon', log.afternoon_dose),
            ('Evening', log.evening_dose),
        )
        summary = '; '.join(
            f"{label}: {'marked taken' if taken else 'not marked taken'}"
            for label, taken in doses
        )
        add('medication_log', log.date, 'Medication log', summary)

    for log in MedicationDoseLog.objects.filter(
        medication__patient=patient
    ).select_related('medication').order_by('-logged_at')[:limit]:
        add(
            'dose_log', log.logged_at, 'Medication dose recorded',
            f"{log.medication.medicine_name} · "
            f"{log.get_dose_slot_display()} dose marked taken.",
        )

    for medication in Medication.objects.filter(patient=patient).order_by('-created_at')[:limit]:
        schedule_description = medication.get_dose_schedule_type_display()
        if medication.dose_schedule_type == 'FIXED_TIME' and medication.scheduled_time:
            schedule_description += f' at {medication.scheduled_time:%H:%M}'
        add(
            'prescription', medication.created_at, 'Prescription recorded',
            f"{medication.medicine_name} · {medication.dosage} · "
            f"{medication.timing} · {schedule_description}",
        )
        if medication.last_refilled_date:
            add(
                'refill', medication.last_refilled_date, 'Most recent refill recorded',
                f"{medication.medicine_name}; pharmacy status: "
                f"{medication.get_pharmacy_status_display()}.",
            )

    for appointment in Appointment.objects.filter(patient=patient).order_by('-scheduled_date', '-scheduled_time')[:limit]:
        scheduled_at = datetime.combine(appointment.scheduled_date, appointment.scheduled_time)
        description = appointment.get_appointment_type_display()
        if appointment.reason:
            description += f" · {appointment.reason}"
        add(
            'appointment', scheduled_at,
            f"Appointment · {appointment.get_status_display()}", description,
        )

    for report in DiagnosticReport.objects.filter(patient=patient).order_by('-created_at')[:limit]:
        add(
            'report', report.created_at, 'Diagnostic report uploaded',
            f"{report.status_flag} · {report.summary}",
        )

    for note in PatientCaseSheetNote.objects.filter(patient=patient).order_by('-created_at')[:limit]:
        description = note.clinical_impression
        if note.recommended_action:
            description += f" · Recommended: {note.recommended_action}"
        add('clinical_note', note.created_at, 'Clinical note', description)

    for symptom in PatientSymptomEntry.objects.filter(patient=patient).order_by('-logged_at')[:limit]:
        description = f'{symptom.symptom} · Patient-reported severity {symptom.severity}/10'
        if symptom.notes:
            description += f' · {symptom.notes}'
        add('symptom', symptom.logged_at, 'Patient-reported symptom', description)

    return sorted(events, key=lambda event: event['occurred_at'], reverse=True)[:limit]


@login_required
def patient_case_sheet_view(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    thresholds, _ = PatientThreshold.objects.get_or_create(patient=patient)

    if request.method == 'POST':
        clinical_impression = request.POST.get('clinical_impression', '').strip()
        recommended_action = request.POST.get('recommended_action', '').strip()

        if not clinical_impression:
            
            messages.error(request, 'Clinical impression is required.')
        else:
            doctor = get_object_or_404(DoctorProfile, user=request.user)
            PatientCaseSheetNote.objects.create(
                patient=patient,
                doctor=doctor,
                clinical_impression=clinical_impression,
                recommended_action=recommended_action or None,
            )
            messages.success(request, 'Clinical progress note saved successfully.')
            return redirect('patient_case_sheet', patient_id=patient.id)

    vital_history = PatientVital.objects.filter(patient=patient).order_by('-logged_at')
    vital_history_with_flags = []

    for vital in vital_history:
        systolic_flag = vital.systolic_bp < thresholds.min_systolic_bp or vital.systolic_bp > thresholds.max_systolic_bp
        diastolic_flag = vital.diastolic_bp < thresholds.min_diastolic_bp or vital.diastolic_bp > thresholds.max_diastolic_bp
        sugar_flag = vital.blood_sugar < thresholds.min_blood_sugar or vital.blood_sugar > thresholds.max_blood_sugar
        spo2_flag = vital.spo2_level < thresholds.min_spo2

        vital_history_with_flags.append({
            'id': vital.id,
            'logged_at': vital.logged_at,
            'systolic_bp': vital.systolic_bp,
            'diastolic_bp': vital.diastolic_bp,
            'blood_sugar': vital.blood_sugar,
            'heart_rate': vital.heart_rate,
            'spo2_level': vital.spo2_level,
            'systolic_flag': systolic_flag,
            'diastolic_flag': diastolic_flag,
            'sugar_flag': sugar_flag,
            'spo2_flag': spo2_flag,
            'bp_flag': systolic_flag or diastolic_flag,
            'bp_tooltip': f"Target BP: {thresholds.min_systolic_bp}-{thresholds.max_systolic_bp} / {thresholds.min_diastolic_bp}-{thresholds.max_diastolic_bp} mmHg",
            'sugar_tooltip': f"Target sugar: {thresholds.min_blood_sugar}-{thresholds.max_blood_sugar} mg/dL",
            'spo2_tooltip': f"Target SpO2: ≥ {thresholds.min_spo2}%",
        })

    context = {
        'patient': patient,
        'thresholds': thresholds,
        'vital_history': vital_history_with_flags,
        'case_notes': PatientCaseSheetNote.objects.filter(patient=patient),
    }
    return render(request, 'doctor/patient_case_sheet.html', context)


@login_required
@require_POST
def update_patient_thresholds(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    try:
        thresholds_data = {
            'min_systolic_bp': int(request.POST.get('min_systolic_bp', 90)),
            'max_systolic_bp': int(request.POST.get('max_systolic_bp', 140)),
            'min_diastolic_bp': int(request.POST.get('min_diastolic_bp', 60)),
            'max_diastolic_bp': int(request.POST.get('max_diastolic_bp', 90)),
            'min_blood_sugar': float(request.POST.get('min_blood_sugar', 70)),
            'max_blood_sugar': float(request.POST.get('max_blood_sugar', 180)),
            'min_spo2': float(request.POST.get('min_spo2', 90)),
        }
    except (TypeError, ValueError):
        messages.error(request, 'Enter numeric values for every threshold.')
        return redirect('patient_case_sheet', patient_id=patient.id)

    if thresholds_data['min_systolic_bp'] >= thresholds_data['max_systolic_bp']:
        messages.error(request, 'Minimum systolic BP must be lower than its maximum.')
        return redirect('patient_case_sheet', patient_id=patient.id)
    if thresholds_data['min_diastolic_bp'] >= thresholds_data['max_diastolic_bp']:
        messages.error(request, 'Minimum diastolic BP must be lower than its maximum.')
        return redirect('patient_case_sheet', patient_id=patient.id)
    if thresholds_data['min_blood_sugar'] >= thresholds_data['max_blood_sugar']:
        messages.error(request, 'Minimum blood sugar must be lower than its maximum.')
        return redirect('patient_case_sheet', patient_id=patient.id)
    if not 50 <= thresholds_data['min_spo2'] <= 100:
        messages.error(request, 'Minimum SpO2 must be between 50 and 100 percent.')
        return redirect('patient_case_sheet', patient_id=patient.id)

    PatientThreshold.objects.update_or_create(patient=patient, defaults=thresholds_data)
    messages.success(request, 'Patient threshold targets updated successfully.')
    return redirect('patient_case_sheet', patient_id=patient.id)


@login_required
def export_case_sheet_pdf(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        messages.error(request, 'PDF export is unavailable. Install the project requirements and try again.')
        return redirect('patient_case_sheet', patient_id=patient.id)

    vital_history = PatientVital.objects.filter(patient=patient).order_by('-logged_at')
    case_notes = PatientCaseSheetNote.objects.filter(patient=patient).order_by('-created_at')

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=25 * mm,
        leftMargin=25 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'TitleStyle',
        parent=styles['Title'],
        fontSize=18,
        leading=24,
        textColor='#0f172a',
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        'SectionStyle',
        parent=styles['Heading2'],
        fontSize=12,
        leading=16,
        textColor='#0f172a',
        spaceBefore=14,
        spaceAfter=8,
    )
    body_style = ParagraphStyle(
        'BodyStyle',
        parent=styles['BodyText'],
        fontSize=9,
        leading=13,
        textColor='#0f172a',
    )

    story = []
    story.append(Paragraph('MediSense | Patient Case Sheet', title_style))
    story.append(Paragraph(f'Patient Summary', section_style))

    patient_info = [
        ['Name', str(patient.name)],
        ['Age', str(getattr(patient, 'age', 'Not recorded'))],
        ['Phone', str(getattr(patient, 'phone', 'Not recorded'))],
        ['Condition', str(getattr(patient, 'condition', 'General'))],
    ]

    patient_table = Table(patient_info, colWidths=[55 * mm, 110 * mm])
    patient_table.setStyle(
        TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), '#f8fafc'),
            ('GRID', (0, 0), (-1, -1), 0.5, '#cbd5e1'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWBACKGROUNDS', (0, 0), (-1, -1), ['#ffffff', '#f8fafc']),
        ])
    )
    story.append(patient_table)
    story.append(Spacer(1, 10))

    story.append(Paragraph('Clinical Notes History', section_style))
    if case_notes.exists():
        note_rows = []
        for note in case_notes:
            note_rows.append([
                Paragraph(f"{note.created_at.strftime('%Y-%m-%d %H:%M')}<br/>Dr. {note.doctor.user.get_full_name() or note.doctor.user.username if note.doctor else 'Clinical Team'}", body_style),
                Paragraph(escape(note.clinical_impression), body_style),
                Paragraph(escape(note.recommended_action or 'No action recorded'), body_style),
            ])
        notes_table = Table(note_rows, colWidths=[38 * mm, 82 * mm, 38 * mm])
        notes_table.setStyle(
            TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), '#e2e8f0'),
                ('GRID', (0, 0), (-1, -1), 0.5, '#cbd5e1'),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), ['#ffffff', '#f8fafc']),
            ])
        )
        story.append(notes_table)
    else:
        story.append(Paragraph('No clinical notes recorded.', body_style))

    story.append(Spacer(1, 10))
    story.append(Paragraph('Historical Vitals Table', section_style))

    vital_rows = [['Date / Time', 'BP', 'Blood Sugar', 'Heart Rate', 'SpO2']]
    for vital in vital_history:
        vital_rows.append([
            vital.logged_at.strftime('%Y-%m-%d %H:%M'),
            f"{vital.systolic_bp} / {vital.diastolic_bp} mmHg",
            f"{vital.blood_sugar} mg/dL",
            f"{vital.heart_rate} BPM",
            f"{vital.spo2_level}%",
        ])

    vitals_table = Table(vital_rows, colWidths=[28 * mm, 32 * mm, 30 * mm, 26 * mm, 20 * mm])
    vitals_table.setStyle(
        TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), '#e2e8f0'),
            ('GRID', (0, 0), (-1, -1), 0.5, '#cbd5e1'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 7),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWBACKGROUNDS', (1, 1), (-1, -1), ['#ffffff', '#f8fafc']),
        ])
    )
    story.append(vitals_table)

    doc.build(story)
    pdf = buffer.getvalue()
    buffer.close()

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="CaseSheet_Patient_{patient_id}.pdf"'
    return response
    
@login_required
@require_POST
def add_medication_view(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    med_name = request.POST.get('medicine_name', '').strip()
    dosage = request.POST.get('dosage', '').strip()
    timing = request.POST.get('timing', 'Morning')
    schedule_type = request.POST.get('dose_schedule_type', 'NOT_SPECIFIED')
    scheduled_time_value = request.POST.get('scheduled_time', '').strip()
    allowed_schedule_types = {
        value for value, _label in Medication.DOSE_SCHEDULE_CHOICES
    }
    scheduled_time = parse_time(scheduled_time_value) if scheduled_time_value else None
    try:
        total_quantity = max(int(request.POST.get('total_quantity', 30)), 1)
    except (TypeError, ValueError):
        total_quantity = 30
    today = timezone.now().date()

    if schedule_type not in allowed_schedule_types:
        messages.error(request, 'Choose a valid dose schedule.')
    elif scheduled_time_value and scheduled_time is None:
        messages.error(request, 'Enter a valid clock time.')
    elif schedule_type == 'FIXED_TIME' and scheduled_time is None:
        messages.error(request, 'Enter the prescribed time for a fixed-time schedule.')
    elif schedule_type != 'FIXED_TIME' and scheduled_time is not None:
        messages.error(request, 'Only fixed-time schedules use a clock time.')
    elif med_name and dosage:
        Medication.objects.create(
            patient=patient,
            prescribed_by=request.user.doctor_profile,
            total_quantity=total_quantity,
            remaining_pills=total_quantity,
            last_refilled_date=today,
            refill_due_date=today + timedelta(days=total_quantity),
            pharmacy_status='IN_STOCK',
            medicine_name=med_name,
            dosage=dosage,
            timing=timing,
            dose_schedule_type=schedule_type,
            scheduled_time=scheduled_time,
        )
        messages.success(request, f"Prescription added for {patient.name}!")
    else:
        messages.error(request, "Please fill in all medication details.")
    return redirect('patient_detail', patient_id=patient_id)


@login_required
@require_POST
def delete_medication_view(request, patient_id, med_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    medication = get_object_or_404(Medication, id=med_id, patient=patient)
    med_name = medication.medicine_name
    medication.delete()
    messages.success(request, f"Removed {med_name} from {patient.name}'s prescriptions.")
    return redirect('patient_detail', patient_id=patient_id)


@login_required
@require_POST
def log_medication_dose_view(request, med_id):
    medication = get_object_or_404(Medication, id=med_id)
    if not hasattr(request.user, 'patient_profile') or medication.patient != request.user.patient_profile:
        raise Http404

    dose_slot = request.POST.get('dose_slot', '')
    scheduled_slots = dict(medication_dose_slots(medication))
    if dose_slot not in scheduled_slots:
        raise Http404

    today = timezone.localdate()
    with transaction.atomic():
        _dose_log, created = MedicationDoseLog.objects.get_or_create(
            medication=medication,
            dose_date=today,
            dose_slot=dose_slot,
        )
        if created:
            if medication.remaining_pills > 0:
                medication.remaining_pills -= 1
            medication.refresh_refill_status(today=today)
            taken_slots = set(
                MedicationDoseLog.objects.filter(
                    medication=medication,
                    dose_date=today,
                ).values_list('dose_slot', flat=True)
            )
            prescribed_slots = set(scheduled_slots)
            completed = bool(prescribed_slots) and prescribed_slots.issubset(taken_slots)
            medication.is_taken_today = completed
            medication.last_taken_date = today if completed else None
            medication.save(update_fields=[
                'remaining_pills',
                'pharmacy_status',
                'is_taken_today',
                'last_taken_date',
            ])
            messages.success(
                request,
                f"Marked the {scheduled_slots[dose_slot].lower()} dose of "
                f"{medication.medicine_name} as taken.",
            )
        else:
            messages.info(request, 'That dose has already been recorded today.')

    return redirect('patient_dashboard')


@login_required
@require_POST
def toggle_medication_view(request, med_id):
    medication = get_object_or_404(Medication, id=med_id)
    today = timezone.now().date()

    if not hasattr(request.user, 'patient_profile') or medication.patient != request.user.patient_profile:
        raise Http404

    # Enforce single click per day: if already taken today, prevent re-clicking
    if medication.is_taken_today and medication.last_taken_date == today:
        messages.info(request, f"{medication.medicine_name} has already been logged as taken for today. It will be enabled again tomorrow.")
        return redirect('patient_dashboard')

    # Mark as taken today
    medication.is_taken_today = True
    if medication.remaining_pills > 0:
        medication.remaining_pills -= 1
    medication.refresh_refill_status(today=today)
    medication.last_taken_date = today
    medication.save()

    messages.success(request, f"✓ Marked {medication.medicine_name} as taken for today!")
    return redirect('patient_dashboard')


@login_required
@require_POST
def request_refill_view(request, med_id):
    medication = get_object_or_404(Medication, id=med_id)
    if not hasattr(request.user, 'patient_profile') or medication.patient != request.user.patient_profile:
        raise Http404

    medication.pharmacy_status = 'REFILL_REQUESTED'
    medication.save(update_fields=['pharmacy_status'])
    messages.success(request, f"Refill requested for {medication.medicine_name}. Pharmacy verification is pending.")
    return redirect('patient_dashboard')


@login_required
@require_POST
def verify_pharmacy_refill_view(request, med_id):
    if not request.user.is_staff and not request.user.is_superuser:
        return HttpResponseForbidden()

    medication = get_object_or_404(Medication, id=med_id)
    today = timezone.now().date()
    medication.remaining_pills = medication.total_quantity
    medication.last_refilled_date = today
    medication.refill_due_date = today + timedelta(days=medication.total_quantity)
    medication.pharmacy_status = 'VERIFIED_DISPENSED'
    medication.save()

    messages.success(request, f"Verified refill pickup for {medication.patient.name} ({medication.medicine_name}).")
    return redirect('admin_dashboard')


@login_required
@require_POST
def create_appointment_view(request, patient_id):
    patient = _get_doctor_patient_or_404(request, patient_id)
    appointment = Appointment(
        doctor=request.user.doctor_profile,
        patient=patient,
        scheduled_date=request.POST.get('scheduled_date'),
        scheduled_time=request.POST.get('scheduled_time'),
        appointment_type=request.POST.get('appointment_type', 'ROUTINE'),
        reason=request.POST.get('reason', '').strip(),
    )
    try:
        appointment.full_clean()
        if appointment.scheduled_date < timezone.localdate():
            raise ValidationError('Appointment date must be today or later.')
        appointment.save()
        messages.success(request, f"Appointment scheduled for {patient.name} successfully!")
    except ValidationError:
        messages.error(request, 'Please check the appointment date, time, and type.')
    return redirect('patient_detail', patient_id=patient.id)

@login_required
@require_POST
def schedule_appointment_view(request):
    try:
        current_doctor = request.user.doctor_profile
    except DoctorProfile.DoesNotExist:
        raise Http404

    patient = get_object_or_404(
        Patient,
        id=request.POST.get('patient_id'),
        doctor=current_doctor,
    )
    appointment = Appointment(
        doctor=current_doctor,
        patient=patient,
        scheduled_date=request.POST.get('scheduled_date'),
        scheduled_time=request.POST.get('scheduled_time'),
        appointment_type=request.POST.get('appointment_type', 'ROUTINE'),
        reason=request.POST.get('reason', '').strip(),
    )
    try:
        appointment.full_clean()
        if appointment.scheduled_date < timezone.localdate():
            raise ValidationError('Appointment date must be today or later.')
        appointment.save()
        messages.success(request, "Schedule created successfully!")
    except ValidationError:
        messages.error(request, 'Please check the appointment date, time, and type.')
    return redirect('doctor_dashboard')


@csrf_exempt
@login_required
def trigger_sos_alert(request):
    if request.method == "POST":
        try:
            patient = Patient.objects.get(user=request.user)
            doctor = patient.doctor

            # If patient is not linked to a doctor, assign first available doctor or default
            if not doctor:
                doctor = DoctorProfile.objects.first()

            if doctor:
                EmergencyAlert.objects.create(
                    patient=patient,
                    doctor=doctor,
                    alert_type='SOS',
                    message=f"EMERGENCY: {patient.name} pressed the SOS button!"
                )
                messages.error(request, "SOS Alert sent to Doctor!")
        except Exception as e:
            messages.error(request, f"Failed to send SOS: {str(e)}")

    return redirect(request.META.get('HTTP_REFERER', '/'))


@login_required
def check_emergencies(request):
    try:
        doctor = request.user.doctor_profile
        active_alerts = EmergencyAlert.objects.filter(doctor=doctor, is_resolved=False).order_by('-created_at')

        if active_alerts.exists():
            alerts_html = ""
            for alert in active_alerts:
                local_time = timezone.localtime(alert.created_at)
                formatted_time = local_time.strftime('%b %d, %Y - %I:%M %p')
                alerts_html += f"""
                <div id="alert-card-{alert.id}" class="mb-4 p-4 bg-red-600/20 border-2 border-red-500 rounded-2xl flex items-center justify-between shadow-lg shadow-red-500/20">
                    <div class="flex items-center space-x-3">
                        <span class="text-3xl animate-bounce">🚨</span>
                        <div>
                            <h4 class="font-extrabold text-red-400 text-sm uppercase tracking-wide">EMERGENCY SOS ALERT!</h4>
                            <p class="text-xs text-white font-medium">{alert.message}</p>
                            <p class="text-[10px] text-slate-400 mt-0.5">{formatted_time}</p>
                        </div>
                    </div>
                    <button onclick="resolveSosAlert({alert.id})" 
                            class="px-3.5 py-1.5 bg-red-600 hover:bg-red-500 text-white font-bold rounded-xl text-xs transition shadow-md cursor-pointer">
                        Acknowledge & Resolve
                    </button>
                </div>
                """
            return HttpResponse(alerts_html)
    except DoctorProfile.DoesNotExist:
        pass
    return HttpResponse("")

@login_required
def resolve_alert(request, alert_id):
    alert = get_object_or_404(EmergencyAlert, id=alert_id)
    alert.is_resolved = True
    alert.save()
    return JsonResponse({'status': 'success', 'alert_id': alert_id})


@login_required
def inbox_view(request, patient_id=None):
    user = request.user
    is_doctor = hasattr(user, 'doctor_profile')
    is_patient = hasattr(user, 'patient_profile')

    selected_patient = None
    other_user = None
    threads = []
    messages_list = []
    default_subjects = [
        'General Health Question',
        'Medication Question',
        'Prescription Refill',
        'Lab Report Discussion',
        'Symptoms Update',
        'Treatment Progress',
        'Appointment Follow-up',
    ]

    # Handle sending a message via POST inside the Messenger UI
    if request.method == 'POST':
        target_patient_id = request.POST.get('patient_id') or patient_id
        subject = request.POST.get('subject', 'General Health Question').strip()
        body = request.POST.get('body', '').strip()

        if not body:
            messages.error(request, "Message cannot be empty.")
            if target_patient_id:
                return redirect('inbox_thread', patient_id=target_patient_id)
            return redirect('inbox')

        if is_doctor:
            patient_obj = get_object_or_404(Patient, id=target_patient_id, doctor=user.doctor_profile)
            receiver_user = patient_obj.user
            if not receiver_user:
                messages.error(request, "This patient does not have an active user login.")
                return redirect('inbox')
        elif is_patient:
            patient_obj = user.patient_profile
            if not patient_obj.doctor or not patient_obj.doctor.user:
                messages.error(request, "You do not have an assigned doctor to message yet.")
                return redirect('inbox')
            receiver_user = patient_obj.doctor.user
        else:
            messages.error(request, "Unauthorized to send messages.")
            return redirect('inbox')

        SecureMessage.objects.create(
            patient=patient_obj,
            sender=user,
            receiver=receiver_user,
            subject=subject or 'General Health Question',
            body=body,
            is_read=False
        )
        messages.success(request, "Message sent successfully.")
        return redirect('inbox_thread', patient_id=patient_obj.id)

    # GET Request: Populate conversation threads and active chat
    if is_doctor:
        doctor_profile = user.doctor_profile
        assigned_patients = Patient.objects.filter(doctor=doctor_profile).select_related('user')

        target_id = patient_id or request.GET.get('patient_id')
        if target_id:
            selected_patient = assigned_patients.filter(id=target_id).first()

        for p in assigned_patients:
            last_msg = SecureMessage.objects.filter(patient=p).order_by('-created_at').first()
            unread_count = SecureMessage.objects.filter(
                patient=p,
                receiver=user,
                is_read=False
            ).count()

            threads.append({
                'patient': p,
                'patient_id': p.id,
                'contact_name': p.name or (p.user.get_full_name() if p.user else 'Patient'),
                'contact_sub': f"Age: {p.age} • {p.condition.capitalize() if p.condition else 'General'}",
                'avatar_letter': (p.name[0] if p.name else 'P').upper(),
                'last_message': last_msg,
                'unread_count': unread_count,
            })

        # Sort threads so the most recently active or unread threads appear at the top
        threads.sort(
            key=lambda t: (
                t['last_message'].created_at.timestamp() if t['last_message'] else 0
            ),
            reverse=True
        )

        if not selected_patient and threads:
            selected_patient = threads[0]['patient']

        if selected_patient:
            other_user = selected_patient.user

    elif is_patient:
        patient_profile = user.patient_profile
        selected_patient = patient_profile
        doctor_profile = patient_profile.doctor

        if doctor_profile and doctor_profile.user:
            other_user = doctor_profile.user
            last_msg = SecureMessage.objects.filter(patient=patient_profile).order_by('-created_at').first()
            unread_count = SecureMessage.objects.filter(
                patient=patient_profile,
                receiver=user,
                is_read=False
            ).count()

            threads.append({
                'patient': patient_profile,
                'patient_id': patient_profile.id,
                'contact_name': f"Dr. {other_user.get_full_name() or other_user.username}",
                'contact_sub': f"{doctor_profile.specialization} • Primary Care",
                'avatar_letter': 'Dr',
                'last_message': last_msg,
                'unread_count': unread_count,
            })

    # Load messages for the selected thread and mark incoming messages as read
    if selected_patient and other_user:
        SecureMessage.objects.filter(
            patient=selected_patient,
            sender=other_user,
            receiver=user,
            is_read=False
        ).update(is_read=True)

        messages_list = SecureMessage.objects.filter(
            patient=selected_patient
        ).filter(
            (Q(sender=user) & Q(receiver=other_user)) |
            (Q(sender=other_user) & Q(receiver=user))
        ).select_related('sender').order_by('created_at')

    total_unread_messages = SecureMessage.objects.filter(
        receiver=user,
        is_read=False
    ).count()

    context = {
        'is_doctor': is_doctor,
        'is_patient': is_patient,
        'threads': threads,
        'selected_patient': selected_patient,
        'other_user': other_user,
        'messages_list': messages_list,
        'default_subjects': default_subjects,
        'total_unread_messages': total_unread_messages,
    }
    return render(request, 'inbox.html', context)


@login_required
def message_detail_view(request, message_id):
    message = get_object_or_404(
        SecureMessage.objects.select_related('patient', 'sender', 'receiver'),
        Q(sender=request.user) | Q(receiver=request.user),
        id=message_id,
    )

    if not message.is_read and request.user == message.receiver:
        message.is_read = True
        message.save(update_fields=['is_read'])

    return redirect('inbox_thread', patient_id=message.patient.id)


@login_required
def send_message_view(request, patient_id):
    return redirect('inbox_thread', patient_id=patient_id)

