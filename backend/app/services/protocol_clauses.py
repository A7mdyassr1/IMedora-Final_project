"""Clauses of the maintenance protocol: the built-in template, placeholders, and what is still missing.

A clause is {"title", "text"}; a set is {"ar": [...], "en": [...]}. Which set a contract uses:
its own (edited in the draft, or frozen when it was signed) -> the organization's template -> DEFAULT_CLAUSES.
Texts may contain the placeholders below, filled from the contract. A value that is not recorded is never
invented: a draft shows it as [missing: ...], and `missing_data` blocks signing until it is there.
The built-in texts are a starting point; the organization's legal adviser should review them.
"""
import re
from decimal import Decimal
from typing import Dict, List, Optional

from app.core.enums import ContractType
from app.documents.layout import long_date
from app.models.contract import MaintenanceContract

PLACEHOLDERS = ("hospital", "company", "title", "number", "start_date", "end_date", "device_count", "visits", "response",
                "repair", "parts", "exclusions", "value", "payment_terms", "penalties", "renewal_days")
_TOKEN = re.compile(r"\{([^{}]*)\}")

DEFAULT_CLAUSES: Dict[str, List[dict]] = {
    "ar": [
        {"title": "موضوع البروتوكول", "text": "يلتزم الطرف الثاني بصيانة الأجهزة الطبية الخاصة بالطرف الأول والمبينة في الملحق رقم (1)، وفقًا للشروط الواردة في هذا البروتوكول، وموضوعه: {title}."},
        {"title": "مدة البروتوكول", "text": "يبدأ العمل بهذا البروتوكول في {start_date} وينتهي في {end_date}. ويُخطر أي من الطرفين الآخر كتابةً برغبته في التجديد قبل الانتهاء بمدة لا تقل عن {renewal_days} يومًا."},
        {"title": "الأجهزة المشمولة", "text": "عدد الأجهزة المشمولة: {device_count}، وبياناتها في الملحق رقم (1) الذي يُعد جزءًا لا يتجزأ من هذا البروتوكول. وتكون إضافة جهاز أو استبعاده بملحق تعديل موقع من الطرفين."},
        {"title": "التزامات الطرف الأول", "text": "يلتزم الطرف الأول بتشغيل الأجهزة وفق تعليمات الشركة المصنعة، والإبلاغ عن الأعطال فور اكتشافها، وتمكين مندوبي الطرف الثاني من الوصول إلى الأجهزة في المواعيد المتفق عليها، وعدم السماح لغير المختصين بإصلاحها."},
        {"title": "التزامات الطرف الثاني", "text": "يلتزم الطرف الثاني بتنفيذ الأعمال بواسطة فنيين مؤهلين، ووفق تعليمات الشركة المصنعة وقواعد السلامة المتبعة لدى الطرف الأول، وتسليم تقرير فني موقع بعد كل زيارة يبين الأعمال المنفذة وحالة الجهاز."},
        {"title": "الزيارات الدورية", "text": "{visits}"},
        {"title": "زمن الاستجابة والإصلاح", "text": "{response} {repair}"},
        {"title": "قطع الغيار", "text": "{parts} {exclusions}"},
        {"title": "القيمة وطريقة السداد", "text": "القيمة الإجمالية لهذا البروتوكول: {value}. طريقة السداد: {payment_terms}."},
        {"title": "الغرامات", "text": "{penalties}"},
        {"title": "السرية", "text": "يلتزم الطرف الثاني بالحفاظ على سرية جميع البيانات والمعلومات التي يطلع عليها بسبب تنفيذ هذا البروتوكول، وبخاصة بيانات المرضى، ويستمر هذا الالتزام بعد انتهاء البروتوكول."},
        {"title": "إنهاء البروتوكول", "text": "يجوز لأي من الطرفين إنهاء هذا البروتوكول إذا أخل الطرف الآخر بأحد التزاماته الجوهرية ولم يصحح الإخلال خلال خمسة عشر يومًا من تاريخ إخطاره كتابةً، مع تسوية المستحقات عن الأعمال المنفذة فعلًا."},
        {"title": "تسوية المنازعات", "text": "يسعى الطرفان إلى تسوية أي خلاف ينشأ عن هذا البروتوكول وديًا، فإذا تعذر ذلك خلال ثلاثين يومًا يُحال النزاع إلى الجهة القضائية المختصة التي يقع في دائرتها مقر الطرف الأول."},
        {"title": "أحكام عامة", "text": "لا يُعتد بأي تعديل على هذا البروتوكول إلا إذا كان مكتوبًا وموقعًا من الطرفين. حُرر هذا البروتوكول من نسختين، بيد كل طرف نسخة للعمل بموجبها."},
    ],
    "en": [
        {"title": "Subject", "text": "The Second Party shall maintain the medical devices of the First Party listed in Annex 1, under the terms of this protocol. Subject: {title}."},
        {"title": "Duration", "text": "This protocol takes effect on {start_date} and ends on {end_date}. A party that wishes to renew it shall notify the other in writing at least {renewal_days} days before it ends."},
        {"title": "Covered devices", "text": "Number of covered devices: {device_count}. They are listed in Annex 1, which is an integral part of this protocol. A device is added or removed only by an amendment signed by both parties."},
        {"title": "Obligations of the First Party", "text": "The First Party shall operate the devices according to the manufacturer's instructions, report faults as soon as they are found, give the Second Party's staff access to the devices at the agreed times, and not allow unqualified persons to repair them."},
        {"title": "Obligations of the Second Party", "text": "The Second Party shall carry out the work with qualified technicians, following the manufacturer's instructions and the First Party's safety rules, and shall deliver a signed technical report after every visit showing the work done and the condition of the device."},
        {"title": "Preventive visits", "text": "{visits}"},
        {"title": "Response and repair times", "text": "{response} {repair}"},
        {"title": "Spare parts", "text": "{parts} {exclusions}"},
        {"title": "Value and payment", "text": "Total value of this protocol: {value}. Payment terms: {payment_terms}."},
        {"title": "Penalties", "text": "{penalties}"},
        {"title": "Confidentiality", "text": "The Second Party shall keep confidential all data and information it learns while carrying out this protocol, in particular patient data. This obligation continues after the protocol ends."},
        {"title": "Termination", "text": "Either party may terminate this protocol if the other breaches a material obligation and does not remedy the breach within fifteen days of written notice. Work actually carried out shall be settled."},
        {"title": "Disputes", "text": "The parties shall try to settle any dispute arising from this protocol amicably. Failing that within thirty days, the dispute shall be referred to the competent court of the First Party's place of business."},
        {"title": "General terms", "text": "No change to this protocol is valid unless it is in writing and signed by both parties. This protocol is made in two copies, one for each party."},
    ],
}

# key -> (Arabic, English) name of what is missing
LABELS = {
    "hospital_address": ("عنوان المستشفى", "hospital address"),
    "company_address": ("عنوان الشركة", "company address"),
    "company_phone": ("هاتف الشركة", "company phone"),
    "company_commercial_register": ("رقم السجل التجاري للشركة", "company commercial register number"),
    "company_tax_number": ("الرقم الضريبي للشركة", "company tax number"),
    "devices": ("الأجهزة المشمولة", "covered devices"),
    "value": ("قيمة العقد", "contract value"),
    "payment_terms": ("شروط السداد", "payment terms"),
    "preventive_visits_per_year": ("عدد الزيارات الوقائية سنويًا", "preventive visits per year"),
    "response_time_hours": ("زمن الاستجابة", "response time"),
    "repair_time_hours": ("زمن الإصلاح", "repair time"),
    "penalties": ("الغرامات", "penalties"),
}


def missing_data(c: MaintenanceContract, device_count: int) -> List[str]:
    """What must still be recorded before the protocol can be final (keys of LABELS, in reading order)."""
    checks = [
        ("hospital_address", c.hospital.address), ("company_address", c.company.address),
        ("company_phone", c.company.phone), ("company_commercial_register", c.company.commercial_register),
        ("company_tax_number", c.company.tax_number), ("devices", device_count or None), ("value", c.value),
        ("payment_terms", c.payment_terms),
    ]
    if c.contract_type in (ContractType.FULL_SERVICE, ContractType.PREVENTIVE_ONLY):
        checks.append(("preventive_visits_per_year", c.preventive_visits_per_year))
    if c.contract_type != ContractType.PREVENTIVE_ONLY:
        checks += [("response_time_hours", c.response_time_hours), ("repair_time_hours", c.repair_time_hours)]
    checks.append(("penalties", c.penalties))
    return [key for key, value in checks if value is None or value == ""]


def unknown_placeholders(clauses: Dict[str, List[dict]]) -> List[str]:
    return sorted({token for items in clauses.values() for clause in items for part in (clause["title"], clause["text"])
                   for token in _TOKEN.findall(part) if token not in PLACEHOLDERS})


def money(value: Decimal, currency: str, language: str) -> str:
    names = {"EGP": ("جنيه مصري", "EGP")}
    return f"{value:,.2f} {names.get(currency, (currency, currency))[0 if language == 'ar' else 1]}"


def _values(c: MaintenanceContract, device_count: int, language: str) -> Dict[str, str]:
    ar = language == "ar"

    def say(arabic: str, english: str) -> str:
        return arabic if ar else english

    def gap(key: str) -> str:
        return f"[{say('غير مسجل', 'missing')}: {LABELS[key][0 if ar else 1]}]"

    needed = set(missing_data(c, device_count))

    def phrase(key: str, value: Optional[int], arabic: str, english: str, none_ar: str, none_en: str) -> str:
        if value is None:
            return gap(key) if key in needed else say(none_ar, none_en)
        return say(arabic, english).format(n=value)

    return {
        "hospital": c.hospital.name, "company": c.company.name_ar if ar else c.company.name_en or c.company.name_ar,
        "title": c.title, "number": c.contract_number, "start_date": long_date(c.start_date, language),
        "end_date": long_date(c.end_date, language), "device_count": str(device_count) if device_count else gap("devices"),
        "renewal_days": str(c.renewal_notice_days),
        "visits": phrase("preventive_visits_per_year", c.preventive_visits_per_year,
                         "عدد زيارات الصيانة الوقائية المتفق عليها سنويًا: {n}. تُحدد مواعيدها بالاتفاق بين الطرفين.",
                         "Agreed preventive maintenance visits per year: {n}, on dates agreed by both parties.",
                         "لا يتضمن هذا البروتوكول عددًا محددًا من الزيارات الوقائية.",
                         "This protocol does not set a number of preventive visits."),
        "response": phrase("response_time_hours", c.response_time_hours,
                           "أقصى زمن للاستجابة بعد الإبلاغ عن العطل (بالساعات): {n}.",
                           "Maximum response time after a fault is reported (hours): {n}.",
                           "لا يحدد هذا البروتوكول زمنًا للاستجابة.", "This protocol does not set a response time."),
        "repair": phrase("repair_time_hours", c.repair_time_hours,
                         "أقصى زمن لإتمام الإصلاح بعد الإبلاغ عن العطل (بالساعات): {n}.",
                         "Maximum time to complete the repair after a fault is reported (hours): {n}.",
                         "لا يحدد هذا البروتوكول زمنًا للإصلاح.", "This protocol does not set a repair time."),
        "parts": say("تشمل قيمة البروتوكول قطع الغيار اللازمة للصيانة.", "The value of this protocol includes the spare parts needed.")
        if c.parts_included else say("لا تشمل قيمة البروتوكول قطع الغيار، ويتحملها الطرف الأول بعد موافقته الكتابية.",
                                     "The value of this protocol does not include spare parts; the First Party pays for them after approving them in writing."),
        "exclusions": f"{say('الاستثناءات', 'Exclusions')}: {c.exclusions}." if c.exclusions else "",
        "value": money(c.value, c.currency, language) if c.value is not None else gap("value"),
        "payment_terms": c.payment_terms or gap("payment_terms"), "penalties": c.penalties or gap("penalties"),
    }


def filled(clauses: List[dict], c: MaintenanceContract, device_count: int, language: str) -> List[dict]:
    """The clauses with their placeholders replaced. Values are inserted once: braces inside them stay text."""
    values = _values(c, device_count, language)

    def fill(value: str) -> str:
        text = _TOKEN.sub(lambda m: values.get(m.group(1), m.group(0)), value)
        return re.sub(r"\.\.(?=\s|$)", ".", re.sub(r"[ \t]+", " ", text)).strip()
    return [{"title": fill(clause["title"]), "text": fill(clause["text"])} for clause in clauses]
