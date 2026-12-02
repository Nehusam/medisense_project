from typing import List
from fastapi import FastAPI, File, UploadFile
from pydantic import BaseModel, Field

app = FastAPI(
    title="MediSense AI & OCR Microservice",
    description="Dedicated FastAPI microservice for ML adherence prediction and Prescription OCR.",
    version="0.1.0",
)


class AdherenceFeaturesRequest(BaseModel):
    dose_adherence_rate: float = Field(..., ge=0.0, le=1.0, description="30-day dose adherence ratio (0.0 - 1.0)")
    missed_streak: int = Field(0, ge=0, description="Consecutive missed doses")
    refill_latency_days: int = Field(0, ge=0, description="Days delayed past scheduled refill date")
    cancelled_appointments: int = Field(0, ge=0, description="Recent cancelled/missed appointments")
    vital_deviation_score: float = Field(0.0, ge=0.0, le=1.0, description="Normalized vital sign spike factor")
    age: int = Field(45, ge=0, le=120)


class AdherencePredictionResponse(BaseModel):
    risk_score: float
    risk_level: str
    source: str
    factors: List[str]


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "medisense-fastapi", "version": "0.1.0"}


@app.post("/api/ml/predict-adherence", response_model=AdherencePredictionResponse)
def predict_adherence(features: AdherenceFeaturesRequest):
    """
    Baseline adherence risk scoring endpoint.
    Will be upgraded to SMOTE-balanced XGBoost + Random Forest ensemble in Week 3-5.
    """
    missed_rate = 1.0 - features.dose_adherence_rate
    streak_factor = min(features.missed_streak / 7.0, 1.0)
    latency_factor = min(features.refill_latency_days / 14.0, 1.0)
    appt_factor = min(features.cancelled_appointments / 3.0, 1.0)

    raw_score = (
        0.40 * missed_rate
        + 0.25 * streak_factor
        + 0.20 * latency_factor
        + 0.10 * features.vital_deviation_score
        + 0.05 * appt_factor
    )
    risk_score = round(min(max(raw_score * 100.0, 0.0), 100.0), 2)

    if risk_score >= 60.0:
        risk_level = "HIGH"
    elif risk_score >= 30.0:
        risk_level = "MODERATE"
    else:
        risk_level = "LOW"

    factors = []
    if features.missed_streak >= 2:
        factors.append(f"{features.missed_streak} consecutive missed doses")
    if features.refill_latency_days > 0:
        factors.append(f"Refill {features.refill_latency_days} day(s) overdue")
    if features.cancelled_appointments > 0:
        factors.append(f"{features.cancelled_appointments} cancelled appointment(s)")
    if features.vital_deviation_score >= 0.5:
        factors.append("Elevated vital sign deviation")

    return AdherencePredictionResponse(
        risk_score=risk_score,
        risk_level=risk_level,
        source="baseline-heuristic-v1",
        factors=factors,
    )


@app.post("/api/ocr/prescription")
async def extract_prescription_ocr(file: UploadFile = File(...)):
    """
    Prescription OCR endpoint stub.
    Will be implemented with Tesseract OCR + OpenCV preprocessing in Week 6-8.
    """
    content = await file.read()
    return {
        "status": "stub",
        "filename": file.filename,
        "content_type": file.content_type,
        "size_bytes": len(content),
        "medications": [],
        "message": "OCR pipeline scheduled for Week 6-8 implementation.",
    }

