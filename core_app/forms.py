from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .models import Patient, MedicationLog, DoctorProfile, SecureMessage, PatientSymptomEntry

class PatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = ['name', 'age', 'phone', 'condition', 'doctor']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Patient Name'}),
            'age': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Age'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Phone'}),
            'condition': forms.Select(attrs={'class': 'form-select'}),
            'doctor': forms.Select(attrs={'class': 'form-select'}),
        }

class MedicationLogForm(forms.ModelForm):
    class Meta:
        model = MedicationLog
        fields = ['patient', 'morning_dose', 'afternoon_dose']


class PatientSymptomEntryForm(forms.ModelForm):
    class Meta:
        model = PatientSymptomEntry
        fields = ['symptom', 'severity', 'notes']
        widgets = {
            'symptom': forms.TextInput(attrs={
                'class': 'w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-cyan-400',
                'placeholder': 'e.g. Headache',
                'maxlength': 120,
            }),
            'severity': forms.Select(attrs={
                'class': 'w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-cyan-400',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-cyan-400',
                'placeholder': 'Optional: when it started or what you noticed',
                'rows': 3,
            }),
        }


class DoctorPatientOnboardingForm(forms.Form):
    CONDITION_CHOICES = [
        ('general', 'General checkup'),
        ('hypertension', 'Hypertension'),
        ('diabetes', 'Diabetes'),
        ('cardiac', 'Cardiac concern'),
        ('critical', 'Critical care'),
    ]
    TIMING_CHOICES = [
        ('Morning', 'Morning'),
        ('Afternoon', 'Afternoon'),
        ('Evening', 'Evening'),
        ('Night', 'Night'),
        ('Morning and Evening', 'Morning and evening'),
    ]
    SCHEDULE_CHOICES = [
        ('BEFORE_MEAL', 'Before meal'),
        ('AFTER_MEAL', 'After meal'),
        ('FIXED_TIME', 'Fixed time'),
    ]

    name = forms.CharField(max_length=100, label='Patient full name')
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    age = forms.IntegerField(min_value=1, max_value=120)
    phone = forms.CharField(max_length=15)
    condition = forms.ChoiceField(choices=CONDITION_CHOICES)
    temporary_password = forms.CharField(
        widget=forms.PasswordInput,
        label='Temporary password',
        min_length=8,
    )
    initial_medication_name = forms.CharField(max_length=100, required=False)
    initial_medication_dosage = forms.CharField(max_length=50, required=False)
    initial_medication_timing = forms.ChoiceField(
        choices=[('', 'Choose dose slot'), *TIMING_CHOICES], required=False
    )
    initial_medication_schedule_type = forms.ChoiceField(
        choices=[('', 'Choose schedule'), *SCHEDULE_CHOICES], required=False
    )
    initial_medication_time = forms.TimeField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        base_class = (
            'w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 '
            'text-sm text-slate-100 outline-none focus:border-cyan-400'
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', base_class)

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('That username is already in use.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('That email address is already in use.')
        return email

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        if not phone:
            raise forms.ValidationError('Enter a contact phone number.')
        return phone

    def clean(self):
        cleaned_data = super().clean()
        medication_fields = (
            'initial_medication_name',
            'initial_medication_dosage',
            'initial_medication_timing',
            'initial_medication_schedule_type',
        )
        medication_values = [cleaned_data.get(field) for field in medication_fields]
        if any(medication_values) and not all(medication_values):
            for field in medication_fields:
                if not cleaned_data.get(field):
                    self.add_error(field, 'Complete all initial prescription fields or leave them blank.')

        if cleaned_data.get('initial_medication_schedule_type') == 'FIXED_TIME':
            if not cleaned_data.get('initial_medication_time'):
                self.add_error('initial_medication_time', 'Enter the prescribed fixed time.')
        elif cleaned_data.get('initial_medication_time'):
            self.add_error('initial_medication_time', 'A clock time is only used for a fixed-time schedule.')

        password = cleaned_data.get('temporary_password')
        if password:
            user = User(
                username=cleaned_data.get('username', ''),
                email=cleaned_data.get('email', ''),
                first_name=cleaned_data.get('name', ''),
            )
            try:
                validate_password(password, user=user)
            except ValidationError as error:
                self.add_error('temporary_password', error)
        return cleaned_data

class UserRegistrationForm(forms.ModelForm):
    ROLE_CHOICES = (
        ('doctor', 'Doctor/Medical Professional'),
        ('patient', 'Patient'),
    )
    
    password = forms.CharField(widget=forms.PasswordInput(attrs={
        'class': 'form-control',
        'placeholder': 'Enter password'
    }))
    confirm_password = forms.CharField(widget=forms.PasswordInput(attrs={
        'class': 'form-control',
        'placeholder': 'Confirm password'
    }))
    role = forms.ChoiceField(choices=ROLE_CHOICES, widget=forms.Select(attrs={
        'class': 'form-select'
    }))

    lab_report = forms.FileField(
        required=False,
        label="Upload Lab Report (PDF/Images)",
        widget=forms.ClearableFileInput(attrs={
            'class': 'form-control-file text-sm text-slate-400',
            'accept': 'application/pdf,image/*'
        })
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Username'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email address'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password != confirm_password:
            raise forms.ValidationError("Passwords do not match!")
        return cleaned_data


class SecureMessageForm(forms.ModelForm):
    SUBJECT_CHOICES = [
        ('Appointment follow-up', 'Appointment follow-up'),
        ('Medication question', 'Medication question'),
        ('Prescription refill', 'Prescription refill'),
        ('Lab report discussion', 'Lab report discussion'),
        ('Symptoms update', 'Symptoms update'),
        ('Treatment progress', 'Treatment progress'),
        ('General health question', 'General health question'),
    ]

    subject = forms.ChoiceField(
        choices=SUBJECT_CHOICES,
        widget=forms.Select(attrs={
            'class': 'w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-slate-100 outline-none focus:border-cyan-400',
        }),
    )

    class Meta:
        model = SecureMessage
        fields = ['subject', 'body']
        widgets = {
            'body': forms.Textarea(attrs={
                'class': 'w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-slate-100 outline-none focus:border-cyan-400',
                'placeholder': 'Write your secure message...',
                'rows': 8,
            }),
        }
