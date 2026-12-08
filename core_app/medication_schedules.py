"""Helpers for expanding a prescription's timing into daily dose slots."""

DOSE_SLOTS = (
    ('MORNING', 'Morning'),
    ('AFTERNOON', 'Afternoon'),
    ('EVENING', 'Evening'),
    ('FIXED_TIME', 'Fixed time'),
)


def medication_dose_slots(medication):
    """Return the distinct dose slots represented by a medication's timing."""
    timing = (medication.timing or '').strip().lower()
    if 'twice daily' in timing or 'morning and evening' in timing:
        return [('MORNING', 'Morning'), ('EVENING', 'Evening')]

    slots = []
    if 'morning' in timing:
        slots.append(('MORNING', 'Morning'))
    if 'afternoon' in timing:
        slots.append(('AFTERNOON', 'Afternoon'))
    if 'evening' in timing or 'night' in timing:
        slots.append(('EVENING', 'Evening'))

    if not slots and medication.dose_schedule_type == 'FIXED_TIME':
        slots.append(('FIXED_TIME', 'Fixed time'))

    return slots
