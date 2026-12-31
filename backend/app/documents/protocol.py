"""The maintenance protocol of a contract, and its numbered amendments.

A draft carries the mark "مسودة" and lists what is still missing; nothing is invented. The final version is drawn
once, when the contract is signed, and stored (ContractService.sign): it is never drawn again.
"""
from typing import List, Optional, Sequence

from app.documents.layout import Brand, Document, long_date, render
from app.models.contract import ContractAmendment, MaintenanceContract
from app.models.device import Device
from app.services.protocol_clauses import LABELS, filled, money

FIELDS = {
    "title": ("العنوان", "Title"), "end_date": ("تاريخ النهاية", "End date"), "value": ("القيمة", "Value"),
    "payment_terms": ("شروط السداد", "Payment terms"),
    "preventive_visits_per_year": ("الزيارات الوقائية سنويًا", "Preventive visits per year"),
    "response_time_hours": ("زمن الاستجابة (ساعة)", "Response time (hours)"),
    "repair_time_hours": ("زمن الإصلاح (ساعة)", "Repair time (hours)"),
    "parts_included": ("قطع الغيار مشمولة", "Spare parts included"), "exclusions": ("الاستثناءات", "Exclusions"),
    "penalties": ("الغرامات", "Penalties"), "renewal_notice_days": ("التنبيه قبل الانتهاء (يوم)", "Notice before the end (days)"),
}


def protocol_number(c: MaintenanceContract) -> str:
    return f"MP-{c.contract_number}"


def company_name(c: MaintenanceContract, language: str) -> str:
    return (c.company.name_en if language == "en" else None) or c.company.name_ar


def _signatures(doc: Document, c: MaintenanceContract, source) -> None:
    """`source`: the contract or the amendment that was signed."""
    def box(heading: str, name: Optional[str], title: Optional[str]):
        facts = [(doc.say("الاسم", "Name"), name), (doc.say("الصفة", "Position"), title)] if name else []
        blanks = [] if name else [doc.say("الاسم", "Name"), doc.say("الصفة", "Position")]
        return heading, facts, [*blanks, doc.say("التوقيع", "Signature"), doc.say("الختم", "Stamp")]
    signed = source.signed_date is not None
    doc.signatures([
        box(doc.say("الطرف الأول: ", "First party: ") + c.hospital.name, source.first_party_name if signed else None, source.first_party_title),
        box(doc.say("الطرف الثاني: ", "Second party: ") + company_name(c, doc.language), source.second_party_name if signed else None,
            source.second_party_title)])


def _device_table(doc: Document, devices: Sequence[Device]) -> None:
    doc.table([doc.say("م", "No."), doc.say("الجهاز", "Device"), doc.say("الكود", "Code"), doc.say("الشركة المصنعة", "Manufacturer"),
               doc.say("الطراز", "Model"), doc.say("الرقم التسلسلي", "Serial number"), doc.say("القسم", "Department")],
              [[i, d.name, d.device_code, d.model.manufacturer.name, d.model.name, d.serial_number, d.department.name]
               for i, d in enumerate(devices, 1)], [6, 28, 17, 19, 15, 18, 20])


def protocol_pdf(c: MaintenanceContract, devices: Sequence[Device], clauses: dict, language: str, hospital: Brand, company: Brand,
                 missing: Sequence[str]) -> bytes:
    draft = c.signed_date is None

    def build(pages: Optional[int]) -> Document:
        ar = language == "ar"
        doc = Document(language=language, title="بروتوكول صيانة أجهزة طبية" if ar else "Medical Equipment Maintenance Protocol",
                       subtitle=c.title, number=protocol_number(c), start=hospital, end=company, pages=pages,
                       watermark=("مسودة" if ar else "DRAFT") if draft else None)
        gap = doc.say("[غير مسجل]", "[not recorded]")
        doc.facts([(doc.say("رقم البروتوكول", "Protocol number"), protocol_number(c)),
                   (doc.say("تاريخ التوقيع", "Signing date"), long_date(c.signed_date, language) if c.signed_date else doc.say("لم يوقع بعد", "Not signed yet"))])
        if draft and missing:
            doc.notice(doc.say("بيانات ناقصة تمنع إصدار النسخة النهائية:", "Missing data blocks the final version:"),
                       [LABELS[key][0 if ar else 1] for key in missing])
        doc.heading(doc.say("الطرف الأول (المستشفى)", "First party (the hospital)"))
        first = [(doc.say("الاسم", "Name"), c.hospital.name), (doc.say("العنوان", "Address"), c.hospital.address or gap)]
        if not draft:
            first += [(doc.say("ويمثله", "Represented by"), c.first_party_name), (doc.say("بصفته", "Position"), c.first_party_title)]
        doc.facts(first)
        doc.heading(doc.say("الطرف الثاني (الشركة)", "Second party (the company)"))
        second = [(doc.say("الاسم", "Name"), company_name(c, language)), (doc.say("العنوان", "Address"), c.company.address or gap),
                  (doc.say("السجل التجاري", "Commercial register"), c.company.commercial_register or gap),
                  (doc.say("الرقم الضريبي", "Tax number"), c.company.tax_number or gap),
                  (doc.say("الهاتف", "Phone"), c.company.phone or gap)]
        if c.company.email:
            second.append((doc.say("البريد الإلكتروني", "Email"), c.company.email))
        if not draft:
            second += [(doc.say("ويمثلها", "Represented by"), c.second_party_name), (doc.say("بصفته", "Position"), c.second_party_title)]
        doc.facts(second)
        doc.paragraph(doc.say("اتفق الطرفان على البنود الآتية:", "Both parties agree on the following clauses:"), bold=True)
        for i, clause in enumerate(filled(clauses[language], c, len(devices), language), 1):
            doc.room(17)
            doc.paragraph(doc.say(f"البند {i}: ", f"Clause {i}: ") + clause["title"], 10.5, True, (17, 125, 100))
            doc.paragraph(clause["text"], 10)
            doc.ln(1)
        _signatures(doc, c, c)
        doc.add_page()
        doc.heading(doc.say("ملحق رقم (1): الأجهزة المشمولة", "Annex 1: Covered devices"))
        if devices:
            _device_table(doc, devices)
        else:
            doc.empty()
        return doc
    return render(build)


def _shown(doc: Document, field: str, value, currency: str) -> str:
    from datetime import date
    from decimal import Decimal
    if value is None:
        return "—"
    if isinstance(value, bool):
        return doc.say("نعم", "Yes") if value else doc.say("لا", "No")
    if field == "value":
        return money(Decimal(str(value)), currency, doc.language)
    return long_date(date.fromisoformat(value), doc.language) if field.endswith("_date") else str(value)


def amendment_pdf(c: MaintenanceContract, a: ContractAmendment, language: str, hospital: Brand, company: Brand) -> bytes:
    def build(pages: Optional[int]) -> Document:
        ar = language == "ar"
        doc = Document(language=language, title=f"ملحق تعديل رقم ({a.number})" if ar else f"Amendment No. {a.number}",
                       subtitle=c.title, number=f"{protocol_number(c)}-A{a.number}", start=hospital, end=company, pages=pages)
        doc.facts([(doc.say("رقم البروتوكول", "Protocol number"), protocol_number(c)),
                   (doc.say("تاريخ توقيع البروتوكول", "Protocol signed on"), long_date(c.signed_date, language)),
                   (doc.say("رقم الملحق", "Amendment number"), a.number),
                   (doc.say("تاريخ توقيع الملحق", "Amendment signed on"), long_date(a.signed_date, language)),
                   (doc.say("الطرف الأول", "First party"), c.hospital.name), (doc.say("الطرف الثاني", "Second party"), company_name(c, language))])
        doc.heading(doc.say("موضوع الملحق", "Subject"))
        doc.paragraph(a.description, 10)
        changed = a.changes["fields"]
        if changed:
            doc.heading(doc.say("التعديلات", "Changes"))
            doc.table([doc.say("البند", "Term"), doc.say("قبل التعديل", "Before"), doc.say("بعد التعديل", "After")],
                      [[FIELDS[f][0 if ar else 1] if f in FIELDS else f, _shown(doc, f, v["from"], c.currency), _shown(doc, f, v["to"], c.currency)]
                       for f, v in changed.items()], [24, 38, 38])
        for key, ar_title, en_title in (("devices_added", "أجهزة أضيفت", "Devices added"), ("devices_removed", "أجهزة استُبعدت", "Devices removed")):
            items: List[dict] = a.changes[key]
            if items:
                doc.heading(doc.say(ar_title, en_title))
                doc.table([doc.say("الكود", "Code"), doc.say("الجهاز", "Device")], [[d["device_code"], d["name"]] for d in items], [30, 70])
        doc.paragraph(doc.say("تبقى باقي بنود البروتوكول سارية دون تغيير.", "All other clauses of the protocol remain in force unchanged."), 10)
        _signatures(doc, c, a)
        return doc
    return render(build)
