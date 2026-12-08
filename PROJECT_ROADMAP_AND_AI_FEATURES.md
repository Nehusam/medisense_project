# MediSense — AI Features & Project Roadmap Reference

## 1. Completed in Current Phase (Mini-Project Milestone)
* **AI Diagnostic Lab Report Analysis ([core_app/ai_services.py](file:///c:/Users/hp/MediSense/core_app/ai_services.py))**:
  * **Multimodal Google Gemini Vision** (`gemini-2.5-flash` via `google-genai` SDK) for automated extraction of lab report parameters, units, reference intervals, and status flags (`NORMAL`, `LOW`, `ELEVATED`, `HIGH`, `CRITICAL`).
  * **Offline Clinical Parser Fallback** using `pypdf` text extraction and clinical range classification for zero-dependency local operation.
  * **End-to-End View & UI Integration**:
    * Integrated into `upload_report_view` in `core_app/views.py`.
    * Status-colored biomarker card display in `patient_dashboard.html`.
    * Direct clinical report insight view in `patient_detail.html` for doctors.
    * Automated test suite: `core_app/tests/test_report_analysis.py`.

---

## 2. Delivered: Heuristic Adherence Risk Estimate
* **Interpretation**: A project heuristic for prioritizing review. It is not clinically validated and is not a probability of non-compliance or health deterioration.
* **Core Heuristic Formula**:
  $$\text{Adherence Risk Score} = (0.45 \times \text{Missed Dose Rate}) + (0.35 \times \text{Missed Streak Penalty}) + (0.20 \times \text{Vital Spike Factor})$$
  * Missed Dose Rate = 1 minus the 30-day dose adherence rate.
  * Missed Streak Penalty = consecutive missed days divided by the lookback window, capped at 1.
  * Vital Spike Factor = normalized deviation from configured or default vital ranges.
* **Tiers**:
  * 🟢 **Low (0–25%)**
  * 🟡 **Moderate (26–59%)**
  * 🔴 **High (60–100%)**

---

## 3. Main Project Phase Roadmap
1. **Machine Learning Pipeline**:
   * **SMOTE** (Synthetic Minority Over-sampling Technique) to handle class imbalance in medical datasets.
   * **XGBoost Classifier** replacing/enhancing baseline risk prediction.
2. **Web Speech API**:
   * Voice-to-text clinical progress notes for doctors.
   * Voice logging for patients.
3. **Enhanced Medication Logging & Drug-Drug Interaction Safety**:
   * Pharmacology cross-checks when prescribing new medications.

---

## 4. Mobile App Conversion Strategy for Final Presentation
* **Recommended Approach**: **Capacitor / Android TWA (Trusted Web Activity)** wrapper.
* **Overhead**: Minimal (~1–2 days) because existing templates are built with responsive Tailwind CSS.
* **Workflow**:
  1. Complete ML/AI features in the Django backend.
  2. Package the responsive web portal into a native `.apk` using Capacitor.
  3. Install and run live on an Android device / emulator during final project defense.

---
*Created on: October 6, 2026 for MediSense Project Reference.*
