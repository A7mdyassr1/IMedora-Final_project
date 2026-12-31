import type { DeviceStatus, Criticality, RiskLevel } from '../types/device.types'
import { unknownValue } from '../utils/lookup'
import type { InventoryStockStatus } from '../types/inventory.types'
import type { QARecordType, QAStatus } from '../types/qualityAssurance.types'
import type { TicketCategory, TicketPriority, TicketStatus, TicketTimelineKind } from '../types/ticket.types'
import type { Language } from './translations'

const maintenanceTypesEn: Record<string, string> = {
  preventive: 'Preventive maintenance',
  corrective: 'Corrective maintenance',
  'صيانة وقائية': 'Preventive maintenance',
  'صيانة تصحيحية': 'Corrective maintenance',
  'وقائية': 'Preventive',
  'تصحيحية': 'Corrective',
}

const departmentsEn: Record<string, string> = {
  'قسم الأشعة': 'Radiology',
  'الأشعة': 'Radiology',
  'العناية المركزة': 'Intensive care',
  'قسم القلب': 'Cardiology',
  'القلب': 'Cardiology',
  'قسم العمليات': 'Surgery',
  'العمليات': 'Surgery',
  'قسم التعقيم': 'Sterilization',
  'التعقيم': 'Sterilization',
  'المعمل': 'Laboratory',
}

const demoDevicesEn: Record<string, string> = {
  'جهاز أشعة متنقل': 'Mobile X-ray unit',
  'جهاز أشعة سينية': 'X-ray unit',
  'جهاز أشعة': 'X-ray unit',
  'جهاز مراقبة العلامات الحيوية': 'Patient monitor',
  'جهاز مراقبة': 'Patient monitor',
  'جهاز تخطيط القلب': 'ECG machine',
  'جهاز تخدير': 'Anesthesia machine',
  'جهاز تعقيم بالبخار': 'Steam sterilizer',
  'جهاز أشعة متنقل قديم': 'Older mobile X-ray unit',
  'جهاز تعقيم مؤرشف': 'Archived sterilizer',
  'جهاز تنفس صناعي': 'Ventilator',
  'مضخة محاليل': 'Infusion pump',
  'جهاز موجات فوق صوتية': 'Ultrasound unit',
  'جهاز صدمات القلب': 'Defibrillator',
  'وحدة كي جراحي': 'Electrosurgical unit',
  'جهاز طرد مركزي': 'Centrifuge',
}

const deviceCategoriesEn: Record<string, string> = {
  'التصوير الطبي': 'Medical imaging',
  'مراقبة المرضى': 'Patient monitoring',
  'أجهزة القلب': 'Cardiology equipment',
  'التعقيم': 'Sterilization',
  'دعم الحياة': 'Life support',
  'أجهزة الجراحة': 'Surgical equipment',
  'أجهزة المعامل': 'Laboratory equipment',
}

const locationsEn: Record<string, string> = {
  'المبنى الرئيسي - الطابق الأول - غرفة 12': 'Main building · Floor 1 · Room 12',
  'المبنى الرئيسي - الطابق الثاني - غرفة 04': 'Main building · Floor 2 · Room 04',
  'المبنى الشرقي - الطابق الأرضي - غرفة 08': 'East building · Ground floor · Room 08',
}

const demoTicketTextEn: Record<string, string> = {
  'يصدر جهاز مراقبة العلامات الحيوية إنذارًا متكررًا أثناء التشغيل المعتاد.':
    'The patient monitor keeps issuing an alarm during normal operation.',
  'تعذّر تشغيل جهاز الأشعة المتنقل، إذ لا يستجيب عند الضغط على زر التشغيل.':
    'The mobile X-ray unit does not respond when the power button is pressed.',
  'عطل في جهاز مراقبة المريض': 'Patient monitor malfunction',
  'انخفاض كفاءة جهاز التعقيم': 'Reduced sterilizer efficiency',
  'طلب فحص جهاز تخطيط القلب': 'ECG machine inspection request',
  'إنذار بطارية متكرر أثناء تشغيل جهاز التنفس.': 'Repeated battery alarm while the ventilator is running.',
  'تشويش في إشارة تخطيط القلب مع أكثر من مريض.': 'Noisy ECG signal with more than one patient.',
  'تسرب بخار من باب جهاز التعقيم.': 'Steam leaks from the sterilizer door.',
  'مضخة المحاليل لا تعمل عند توصيلها بالكهرباء.': 'The infusion pump does not start when plugged in.',
  'قراءة تشبع الأكسجين غير مستقرة على جهاز المراقبة.': 'Unstable SpO2 reading on the patient monitor.',
  'وحدة الكي الجراحي لا تعطي خرجًا.': 'The electrosurgical unit gives no output.',
  'إنذار ضغط الزفير مستمر على جهاز التنفس.': 'Continuous expiratory pressure alarm on the ventilator.',
  'شاشة جهاز المراقبة تنطفئ من وقت لآخر.': 'The patient monitor screen turns off from time to time.',
  'صوت غير معتاد عند تحريك ذراع جهاز الأشعة.': 'Unusual noise when the X-ray arm is moved.',
  'جهاز الصدمات يطلب فحصًا ذاتيًا عند كل تشغيل.': 'The defibrillator asks for a self-test at every start.',
  'خدش في غلاف مجس الموجات فوق الصوتية.': 'Scratch on the ultrasound probe housing.',
  'إنذار عدم اتزان في جهاز الطرد المركزي.': 'Imbalance alarm on the centrifuge.',
  'بلاغ مكرر عن جهاز التخدير.': 'Duplicate report about the anesthesia machine.',
}

const demoMaintenanceTextEn: Record<string, string> = {
  'فحص الجهاز والتحقق من جاهزيته للتشغيل.': 'Inspected the device and verified operational readiness.',
  'فحص دوري': 'Routine inspection',
  'صيانة وقائية: تنظيف وفحص الكابلات واختبار الإنذارات والتحقق من الجاهزية.': 'Preventive maintenance: cleaning, cable inspection, alarm test and readiness check.',
  'زيارة الشركة: فحص شامل واختبار الأداء وتسليم تقرير الزيارة.': 'Company visit: full inspection, performance test and visit report.',
  'تم استبدال البطارية واختبار التشغيل على البطارية لمدة 30 دقيقة.': 'Replaced the battery and tested battery operation for 30 minutes.',
  'تم استبدال الكابل والأقطاب والتحقق من الإشارة بجهاز محاكاة.': 'Replaced the cable and electrodes and verified the signal with a simulator.',
  'تم استبدال حشية الباب وإجراء دورة اختبار كاملة بدون تسرب.': 'Replaced the door gasket and ran a full test cycle without a leak.',
  'تم استبدال المصهر واختبار معدل التدفق.': 'Replaced the fuse and tested the flow rate.',
  'تم استبدال كابل قياس الأكسجين ومقارنة القراءة بجهاز مرجعي.': 'Replaced the SpO2 cable and compared the reading with a reference device.',
  'تم استبدال وحدة إمداد الطاقة وقياس القدرة الخارجة.': 'Replaced the power supply unit and measured the output power.',
  'التشخيص: تلف صمام الزفير. تم استبدال حساس الأكسجين، والصمام غير متوفر بالمخزون.': 'Diagnosis: damaged exhalation valve. Replaced the oxygen sensor; the valve is out of stock.',
  'التشخيص الأولي: فحص كابل الشاشة ومصدر الطاقة. العمل مستمر.': 'Initial diagnosis: checked the display cable and power source. Work continues.',
}

const ticketStatusesEn: Record<string, string> = {
  open: 'Open',
  assigned: 'Assigned',
  in_progress: 'In progress',
  waiting_for_parts: 'Waiting for parts',
  resolved: 'Resolved',
  closed: 'Closed',
  cancelled: 'Cancelled',
  'مفتوح': 'Open',
  'مفتوحة': 'Open',
  'مسند': 'Assigned',
  'مسندة': 'Assigned',
  'قيد التنفيذ': 'In progress',
  'قيد المعالجة': 'In progress',
  'بانتظار قطع الغيار': 'Waiting for parts',
  'تم الحل': 'Resolved',
  'محلولة': 'Resolved',
  'مغلق': 'Closed',
  'مغلقة': 'Closed',
  'ملغي': 'Cancelled',
  'ملغى': 'Cancelled',
  'ملغاة': 'Cancelled',
}

const ticketStatusesAr: Record<TicketStatus, string> = {
  open: 'مفتوح',
  assigned: 'مسند',
  in_progress: 'قيد التنفيذ',
  waiting_for_parts: 'بانتظار قطع الغيار',
  resolved: 'تم الحل',
  closed: 'مغلق',
  cancelled: 'ملغي',
}

const ticketPrioritiesEn: Record<string, string> = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  critical: 'Critical',
  'منخفضة': 'Low',
  'متوسطة': 'Medium',
  'مرتفعة': 'High',
  'عالية': 'High',
  'حرجة': 'Critical',
}

const ticketPrioritiesAr: Record<TicketPriority, string> = {
  low: 'منخفضة',
  medium: 'متوسطة',
  high: 'مرتفعة',
  critical: 'حرجة',
}

const ticketCategoriesAr: Record<TicketCategory, string> = {
  'Device not working': 'الجهاز لا يعمل',
  'Abnormal reading': 'قراءة غير طبيعية',
  'Physical damage': 'تلف أو ضرر مادي',
  'Alarm/problem': 'إنذار أو مشكلة',
  'Power issue': 'مشكلة في الطاقة',
  Other: 'أخرى',
}

const ticketCategoriesEn: Record<TicketCategory, string> = {
  'Device not working': 'Device not working',
  'Abnormal reading': 'Abnormal reading',
  'Physical damage': 'Physical damage',
  'Alarm/problem': 'Alarm / problem',
  'Power issue': 'Power issue',
  Other: 'Other',
}

const demoPeopleEn: Record<string, string> = {
  'مدير النظام': 'System administrator',
  'مدير النظام التجريبي': 'Demo system administrator',
  'مدير': 'Administrator',
  'فني تجريبي للتذاكر': 'Demo ticket technician',
  'مهندس أجهزة طبية تجريبي للتذاكر': 'Demo biomedical engineer',
  'فني أجهزة طبية تجريبي ثانٍ': 'Second demo biomedical technician',
  'فني أجهزة طبية تجريبي للمستشفى الثاني': 'Hospital 2 demo biomedical technician',
}

const demoPeopleAr: Record<string, string> = {
  Administrator: 'مدير النظام',
  'Biomedical engineer': 'مهندس أجهزة طبية',
  Technician: 'فني',
  'Department staff': 'موظف القسم',
}

const partsEn: Record<string, string> = {
  'مصهر تجريبي': 'Demo fuse',
  'فلتر تجريبي': 'Demo filter',
  'بطارية': 'Battery',
  'حساس أكسجين': 'Oxygen sensor',
  'فلتر': 'Filter',
}

const partsAr: Record<string, string> = {
  'Demo fuse': 'مصهر تجريبي',
  'Demo filter': 'فلتر تجريبي',
}

const roleLabelsAr: Record<string, string> = {
  admin: 'مسؤول النظام',
  biomedical_engineer: 'مهندس الأجهزة الطبية',
  technician: 'فني الأجهزة الطبية',
  department_user: 'مستخدم القسم',
}

const roleLabelsEn: Record<string, string> = {
  admin: 'Administrator',
  biomedical_engineer: 'Biomedical engineer',
  technician: 'Technician',
  department_user: 'Department user',
}

export function displayMaintenanceType(name: string, language: Language): string {
  const normalized = name.trim().toLowerCase()
  if (language === 'ar') {
    if (normalized === 'preventive') return 'صيانة وقائية'
    if (normalized === 'corrective') return 'صيانة تصحيحية'
    return name
  }
  return maintenanceTypesEn[normalized] ?? maintenanceTypesEn[name] ?? name
}

export function displayDepartmentName(name: string, language: Language): string {
  return language === 'en' ? departmentsEn[name] ?? name : name
}

export function displayDeviceName(name: string, language: Language): string {
  return language === 'en' ? demoDevicesEn[name] ?? name : name
}

export function displayDeviceCategory(name: string, language: Language): string {
  return language === 'en' ? deviceCategoriesEn[name] ?? name : name
}

export function displayLocation(name: string, language: Language): string {
  return language === 'en' ? locationsEn[name] ?? name : name
}

export function displayDemoTicketText(value: string, language: Language): string {
  if (language === 'ar') return value
  const direct = demoTicketTextEn[value]
  if (direct) return direct
  return value
    .split(' · ')
    .map((part) => demoDevicesEn[part] ?? departmentsEn[part] ?? part)
    .join(' · ')
}

export function displayDemoMaintenanceText(value: string, language: Language): string {
  if (language === 'ar') return value
  return demoMaintenanceTextEn[value] ?? value
}

export function displayTicketStatus(value: string, language: Language): string {
  if (language === 'ar') {
    return ticketStatusesAr[value as TicketStatus] ?? value
  }
  return ticketStatusesEn[value] ?? value
}

export function displayTicketPriority(value: string, language: Language): string {
  if (language === 'ar') {
    return ticketPrioritiesAr[value as TicketPriority] ?? value
  }
  return ticketPrioritiesEn[value] ?? value
}

export function displayTicketCategory(value: TicketCategory, language: Language): string {
  return language === 'ar' ? ticketCategoriesAr[value] ?? value : ticketCategoriesEn[value] ?? value
}

/** Hospital names are data: shown as they are stored, in both languages. */
export function displayHospitalName(value: string, _language: Language): string {
  return value
}

export function displayDemoPersonName(value: string, language: Language): string {
  if (language === 'ar') return demoPeopleAr[value] ?? value
  return demoPeopleEn[value] ?? value
}

export function displayRoleLabel(role: string, language: Language): string {
  if (language === 'ar') return roleLabelsAr[role] ?? 'موظف'
  return roleLabelsEn[role] ?? 'Staff'
}

export function displayPartName(name: string, language: Language): string {
  if (language === 'ar') return partsAr[name] ?? name
  return partsEn[name] ?? name
}

/** The part's own English name, or the Arabic (main) one. */
export function displayPart(part: { name: string; name_en?: string | null }, language: Language): string {
  return language === 'en' && part.name_en ? part.name_en : displayPartName(part.name, language)
}

/** [one, two, 3 to 10, more] in Arabic; [one, more] in English. */
const partUnits: Record<string, { ar: readonly [string, string, string, string]; en: readonly [string, string] }> = {
  piece: { ar: ['قطعة', 'قطعتان', 'قطع', 'قطعة'], en: ['piece', 'pieces'] },
  metre: { ar: ['متر', 'متران', 'أمتار', 'متر'], en: ['metre', 'metres'] },
  box: { ar: ['علبة', 'علبتان', 'علب', 'علبة'], en: ['box', 'boxes'] },
}
const unitAliases: Record<string, string> = { 'قطعة': 'piece', 'قطع': 'piece', 'قطعتان': 'piece', pieces: 'piece', meter: 'metre', metres: 'metre', 'متر': 'metre', boxes: 'box', 'علبة': 'box' }
function partUnit(unit: string) {
  const normalized = unit.trim().toLowerCase()
  return partUnits[unitAliases[normalized] ?? normalized]
}

export function displayPartUnitLabel(unit: string, language: Language): string {
  const known = partUnit(unit)
  if (!known) return unit
  return language === 'ar' ? known.ar[0] : known.en[0][0].toUpperCase() + known.en[0].slice(1)
}

export function displayPartUnitWithQuantity(quantity: number, unit: string, language: Language): string {
  const known = partUnit(unit)
  if (!known) return unit
  if (language === 'en') return known.en[quantity === 1 ? 0 : 1]
  return known.ar[quantity === 1 ? 0 : quantity === 2 ? 1 : quantity >= 3 && quantity <= 10 ? 2 : 3]
}

export function displayDeviceStatus(status: DeviceStatus, language: Language): string {
  if (language === 'ar') {
    switch (status) {
      case 'active': return 'يعمل'
      case 'under_maintenance': return 'تحت الصيانة'
      case 'out_of_service': return 'خارج الخدمة'
      case 'decommissioned': return 'مؤرشف'
    }
  }
  switch (status) {
    case 'active': return 'Operational'
    case 'under_maintenance': return 'Under maintenance'
    case 'out_of_service': return 'Out of service'
    case 'decommissioned': return 'Archived'
  }
  return unknownValue(status, 'device status', language)
}

export function displayCriticality(criticality: Criticality, language: Language): string {
  if (language === 'ar') {
    switch (criticality) {
      case 'low': return 'منخفضة'
      case 'medium': return 'متوسطة'
      case 'high': return 'مرتفعة'
      case 'critical': return 'حرجة'
    }
  }
  switch (criticality) {
    case 'low': return 'Low'
    case 'medium': return 'Medium'
    case 'high': return 'High'
    case 'critical': return 'Critical'
  }
  return unknownValue(criticality, 'criticality', language)
}

export function displayRiskLevel(level: RiskLevel, language: Language): string {
  if (language === 'ar') {
    switch (level) {
      case 'low': return 'منخفض'
      case 'medium': return 'متوسط'
      case 'high': return 'مرتفع'
      case 'critical': return 'حرج'
    }
  }
  switch (level) {
    case 'low': return 'Low'
    case 'medium': return 'Medium'
    case 'high': return 'High'
    case 'critical': return 'Critical'
  }
  return unknownValue(level, 'risk level', language)
}

export function displayQAType(type: QARecordType, language: Language): string {
  if (language === 'ar') {
    switch (type) {
      case 'inspection': return 'فحص'
      case 'calibration': return 'معايرة'
      case 'compliance': return 'امتثال'
    }
  }
  switch (type) {
    case 'inspection': return 'Inspection'
    case 'calibration': return 'Calibration'
    case 'compliance': return 'Compliance'
  }
  return unknownValue(type, 'QA type', language)
}

export function displayQAStatus(status: QAStatus, language: Language): string {
  if (language === 'ar') {
    switch (status) {
      case 'pending': return 'قيد الانتظار'
      case 'pass': return 'ناجح'
      case 'fail': return 'غير ناجح'
    }
  }
  switch (status) {
    case 'pending': return 'Pending'
    case 'pass': return 'Pass'
    case 'fail': return 'Fail'
  }
  return unknownValue(status, 'QA status', language)
}

export function displayInventoryStatus(status: InventoryStockStatus, language: Language): string {
  if (language === 'ar') {
    switch (status) {
      case 'available': return 'متوفر'
      case 'low_stock': return 'مخزون منخفض'
      case 'out_of_stock': return 'نفد المخزون'
    }
  }
  switch (status) {
    case 'available': return 'In stock'
    case 'low_stock': return 'Low stock'
    case 'out_of_stock': return 'Out of stock'
  }
  return unknownValue(status, 'stock status', language)
}

/** The backend's status and priority labels ("In Progress") name the codes the translations use ("in_progress"). */
const labelCode = (label: string) => label.toLowerCase().replaceAll(' ', '_')
const assigneeAr = (name: string) => name === 'a staff member' ? 'أحد الموظفين' : displayDemoPersonName(name, 'ar')

/** The sentences of backend/app/services/ticket_timeline.py in Arabic. What staff wrote is kept as they wrote it. */
function timelineMessageAr(message: string, kind?: TicketTimelineKind): string | null {
  let match: RegExpMatchArray | null
  switch (kind) {
    case 'deleted': return message === 'Ticket deleted.' ? 'تم حذف البلاغ.' : null
    case 'status_changed':
      match = message.match(/^Status changed to (.+)\.$/)
      return match && `تم تغيير حالة البلاغ إلى «${displayTicketStatus(labelCode(match[1]), 'ar')}».`
    case 'priority_changed':
      match = message.match(/^Priority changed (?:from (.+) )?to (.+)\.$/)
      return match && `تم تغيير الأولوية ${match[1] ? `من «${displayTicketPriority(labelCode(match[1]), 'ar')}» ` : ''}إلى «${displayTicketPriority(labelCode(match[2]), 'ar')}».`
    case 'assigned':
      match = message.match(/^Assigned to (.+)\.$/)
      return match && `تم إسناد البلاغ إلى ${assigneeAr(match[1])}.`
    case 'unassigned':
      match = message.match(/^(.+) unassigned\.$/)
      return match && match[1] !== 'Ticket' ? `تم إلغاء إسناد البلاغ إلى ${assigneeAr(match[1])}.` : null
    case 'work_performed':
      match = message.match(/^Work performed: ([\s\S]*)$/)
      return match && `العمل المنفذ: ${displayDemoMaintenanceText(match[1], 'ar')}`
    default: return null
  }
}

export function displayTicketTimelineMessage(message: string, language: Language, kind?: TicketTimelineKind): string {
  if (language === 'ar') {
    const translated = timelineMessageAr(message, kind)
    if (translated) return translated
    if (message === 'Ticket created.') return 'تم إنشاء البلاغ.'
    if (message === 'Ticket assigned.') return 'تم إسناد البلاغ إلى الفريق المختص.'
    if (message === 'Ticket unassigned.') return 'تم إلغاء إسناد البلاغ.'
    return message
  }

  if (message === 'Ticket created.' || message === 'تم إنشاء البلاغ.') return 'Ticket created.'
  if (message === 'Ticket assigned.' || message === 'تم إسناد البلاغ إلى الفريق المختص.') {
    return 'Ticket assigned to the specialist team.'
  }
  if (message === 'Ticket unassigned.' || message === 'تم إلغاء إسناد البلاغ.') {
    return 'Ticket unassigned.'
  }

  const assignedMatch = message.match(/^تم إسناد البلاغ إلى (.+)\.$/)
  if (assignedMatch) {
    return `Ticket assigned to ${displayDemoPersonName(assignedMatch[1], 'en')}.`
  }

  const unassignedMatch = message.match(/^تم إلغاء إسناد البلاغ من (.+)\.$/)
  if (unassignedMatch) {
    return `Ticket unassigned from ${displayDemoPersonName(unassignedMatch[1], 'en')}.`
  }

  const statusMatch = message.match(/^تم تغيير حالة البلاغ من (.+) إلى (.+)\.$/)
  if (statusMatch) {
    return `Ticket status changed from ${displayTicketStatus(statusMatch[1], 'en')} to ${displayTicketStatus(statusMatch[2], 'en')}.`
  }

  const priorityMatch = message.match(/^تم تغيير الأولوية من (.+) إلى (.+)\.$/)
  if (priorityMatch) {
    return `Priority changed from ${displayTicketPriority(priorityMatch[1], 'en')} to ${displayTicketPriority(priorityMatch[2], 'en')}.`
  }

  return displayDemoMaintenanceText(message, language)
}

export function displayNotificationTitle(title: string, language: Language): string {
  if (language === 'ar') return title === 'Low stock' ? 'مخزون منخفض' : title === 'Out of stock' ? 'نفد المخزون' : title

  let match = title.match(/^بلاغ جديد (.+)$/)
  if (match) return `New ticket ${match[1]}`

  match = title.match(/^تم إسناد البلاغ (.+) إليك$/)
  if (match) return `Ticket ${match[1]} assigned to you`

  match = title.match(/^تحديث حالة البلاغ (.+)$/)
  if (match) return `Ticket ${match[1]} status updated`

  match = title.match(/^صيانة متأخرة: (.+)$/)
  if (match) return `Overdue maintenance: ${displayDeviceName(match[1], 'en')}`

  match = title.match(/^صيانة مستحقة اليوم: (.+)$/)
  if (match) return `Maintenance due today: ${displayDeviceName(match[1], 'en')}`

  match = title.match(/^فحص جودة متأخر: (.+)$/)
  if (match) return `Overdue QA check: ${displayDeviceName(match[1], 'en')}`

  match = title.match(/^فحص جودة مستحق قريبًا: (.+)$/)
  if (match) return `Upcoming QA check due: ${displayDeviceName(match[1], 'en')}`

  match = title.match(/^تنبيه مخاطر حرجة: (.+)$/)
  if (match) return `Critical risk alert: ${displayDeviceName(match[1], 'en')}`

  match = title.match(/^نفاد قطعة غيار: (.+)$/)
  if (match) return `Out of stock: ${displayPartName(match[1], 'en')}`

  match = title.match(/^انخفاض مخزون: (.+)$/)
  if (match) return `Low stock: ${displayPartName(match[1], 'en')}`

  return title
}

export function displayNotificationMessage(message: string, language: Language): string {
  if (language === 'ar') {
    const low = message.match(/^(.+) \((\S+)\) at (.+): (\d+) on hand(?:, minimum (\d+))?\.$/)
    return low ? `${low[1]} (${low[2]}) في ${low[3]}: المتاح ${low[4]}${low[5] ? `، والحد الأدنى ${low[5]}` : ''}.` : message
  }

  let match = message.match(/^(.+?) \((.+?)\): (.+)$/)
  if (match) {
    return `${displayDeviceName(match[1], 'en')} (${displayDepartmentName(match[2], 'en')}): ${displayDemoTicketText(match[3], 'en')}`
  }

  match = message.match(/^الجهاز: (.+?) · الأولوية: (.+?)\.$/)
  if (match) {
    return `Device: ${displayDeviceName(match[1], 'en')} · Priority: ${displayTicketPriority(match[2], 'en')}.`
  }

  match = message.match(/^أصبحت حالة بلاغ جهاز (.+?): (.+?)\.$/)
  if (match) {
    return `Ticket status for ${displayDeviceName(match[1], 'en')} is now: ${displayTicketStatus(match[2], 'en')}.`
  }

  match = message.match(/^تجاوز جدول الصيانة \((.+?)\) تاريخ الاستحقاق (.+?)\.$/)
  if (match) {
    return `Maintenance schedule (${displayMaintenanceType(match[1], 'en')}) passed due date ${match[2]}.`
  }

  match = message.match(/^موعد الصيانة الدورية \((.+?)\) مستحق اليوم\.$/)
  if (match) {
    return `Maintenance schedule (${displayMaintenanceType(match[1], 'en')}) is due today.`
  }

  match = message.match(/^تاريخ المتابعة المقرر: (.+?)\.$/)
  if (match) {
    return `Scheduled follow-up date: ${match[1]}.`
  }

  match = message.match(/^تم تسجيل تقييم مخاطر بمستوى حرج للجهاز \((.+?)\)\.$/)
  if (match) {
    return `A critical risk assessment was recorded for device (${match[1]}).`
  }

  match = message.match(/^الكمية المتاحة حاليًا: (\d+) \((.+?)\)\.$/)
  if (match) {
    return `Current quantity on hand: ${match[1]} (${match[2]}).`
  }

  return message
}

export function formatLocalizedFileSize(bytes: number | null, language: Language): string {
  if (bytes === null || !Number.isFinite(bytes) || bytes < 0) {
    return language === 'ar' ? 'غير محدد' : 'Not specified'
  }
  if (bytes < 1024) return language === 'ar' ? `${bytes} بايت` : `${bytes} B`
  if (bytes < 1024 * 1024) return language === 'ar' ? `${(bytes / 1024).toFixed(1)} ك.ب` : `${(bytes / 1024).toFixed(1)} KB`
  return language === 'ar' ? `${(bytes / (1024 * 1024)).toFixed(2)} م.ب` : `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

