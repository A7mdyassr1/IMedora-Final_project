"""Words printed for stored codes, (Arabic, English): the same words as the web app (frontend/src/locales/displayLabels.ts)."""
from typing import Dict, Optional, Tuple

Pair = Tuple[str, str]
MAINTENANCE_TYPE: Dict[str, Pair] = {"preventive": ("صيانة وقائية", "Preventive maintenance"), "corrective": ("صيانة تصحيحية", "Corrective maintenance")}
TICKET_STATUS: Dict[str, Pair] = {
    "open": ("مفتوح", "Open"), "assigned": ("مسند", "Assigned"), "in_progress": ("قيد التنفيذ", "In progress"),
    "waiting_for_parts": ("بانتظار قطع الغيار", "Waiting for parts"), "resolved": ("تم الحل", "Resolved"),
    "closed": ("مغلق", "Closed"), "cancelled": ("ملغي", "Cancelled")}
LEVEL: Dict[str, Pair] = {"low": ("منخفضة", "Low"), "medium": ("متوسطة", "Medium"), "high": ("مرتفعة", "High"), "critical": ("حرجة", "Critical")}
CATEGORY: Dict[str, Pair] = {
    "Device not working": ("الجهاز لا يعمل", "Device not working"), "Abnormal reading": ("قراءة غير طبيعية", "Abnormal reading"),
    "Physical damage": ("تلف أو ضرر مادي", "Physical damage"), "Alarm/problem": ("إنذار أو مشكلة", "Alarm / problem"),
    "Power issue": ("مشكلة في الطاقة", "Power issue"), "Other": ("أخرى", "Other")}
DEVICE_STATUS: Dict[str, Pair] = {
    "active": ("يعمل", "Operational"), "under_maintenance": ("تحت الصيانة", "Under maintenance"),
    "out_of_service": ("خارج الخدمة", "Out of service"), "decommissioned": ("مؤرشف", "Archived")}
QA_TYPE: Dict[str, Pair] = {"inspection": ("فحص", "Inspection"), "calibration": ("معايرة", "Calibration"), "compliance": ("امتثال", "Compliance")}
QA_STATUS: Dict[str, Pair] = {"pending": ("قيد الانتظار", "Pending"), "pass": ("ناجح", "Pass"), "fail": ("غير ناجح", "Fail")}
CONTRACT_STATUS: Dict[str, Pair] = {
    "draft": ("مسودة", "Draft"), "upcoming": ("لم يبدأ بعد", "Upcoming"), "active": ("ساري", "Active"),
    "expiring_soon": ("ينتهي قريبًا", "Ending soon"), "expired": ("منتهي", "Ended"), "cancelled": ("ملغى", "Cancelled")}
CONTRACT_TYPE: Dict[str, Pair] = {
    "full_service": ("خدمة شاملة", "Full service"), "preventive_only": ("صيانة وقائية فقط", "Preventive only"),
    "labour_only": ("أعمال فنية فقط", "Labour only"), "warranty": ("ضمان", "Warranty")}
ROLE: Dict[str, Pair] = {
    "admin": ("مسؤول النظام", "Administrator"), "biomedical_engineer": ("مهندس الأجهزة الطبية", "Biomedical engineer"),
    "technician": ("فني الأجهزة الطبية", "Technician"), "department_user": ("مستخدم القسم", "Department user")}
SCHEDULE_STATE: Dict[str, Pair] = {
    "active": ("نشط", "Active"), "inactive": ("غير نشط", "Inactive"), "upcoming": ("قادم", "Upcoming"),
    "due_today": ("مستحق اليوم", "Due today"), "overdue": ("متأخر", "Overdue")}


def label(table: Dict[str, Pair], value: Optional[object], language: str) -> str:
    """A value without a word of its own (e.g. a maintenance type someone added) is printed as it is."""
    if value is None:
        return "—"
    key = str(getattr(value, "value", value))
    pair = table.get(key)
    return pair[0 if language == "ar" else 1] if pair else key
