from django.test import SimpleTestCase

from core_app.ai_services import extract_report_offline_rules


class OfflineReportAnalysisTests(SimpleTestCase):
    def test_unreadable_report_does_not_invent_biomarkers(self):
        result = extract_report_offline_rules(
            b'This document contains no laboratory measurements.',
            'unreadable.pdf',
        )

        self.assertEqual(result['status_flag'], 'Unable to Extract Results')
        self.assertEqual(result['flagged_data'], [])
        self.assertIn('could not be reliably parsed', result['summary'])

    def test_extracted_measurement_is_still_classified(self):
        result = extract_report_offline_rules(
            b'Fasting Blood Sugar: 145 mg/dL',
            'lab.txt',
        )

        self.assertEqual(len(result['flagged_data']), 1)
        self.assertEqual(result['flagged_data'][0]['status'], 'HIGH')