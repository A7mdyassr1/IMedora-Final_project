// ignore: unused_import
import 'package:intl/intl.dart' as intl;

import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Arabic (`ar`).
class AppLocalizationsAr extends AppLocalizations {
  AppLocalizationsAr([String locale = 'ar']) : super(locale);

  @override
  String get appName => 'IMedora';

  @override
  String get email => 'البريد الإلكتروني';

  @override
  String get password => 'كلمة المرور';

  @override
  String get showPassword => 'إظهار كلمة المرور';

  @override
  String get hidePassword => 'إخفاء كلمة المرور';

  @override
  String get tryAgain => 'حاول مرة أخرى';

  @override
  String get cancel => 'إلغاء';

  @override
  String get loginSubtitle => 'سجّل الدخول للإبلاغ عن أعطال الأجهزة ومتابعتها';

  @override
  String get enterEmail => 'من فضلك أدخل بريدك الإلكتروني';

  @override
  String get enterPassword => 'من فضلك أدخل كلمة المرور';

  @override
  String get forgotPassword => 'نسيت كلمة المرور؟';

  @override
  String get signIn => 'تسجيل الدخول';

  @override
  String get demoAccounts =>
      'الوضع التجريبي (كلمة المرور Demo123!)\ndemo@imedora.local - موظف المستشفى\ntech@imedora.local - فني\nengineer@imedora.local - مهندس طبي حيوي\nadmin@imedora.local - مدير النظام';

  @override
  String get resetPassword => 'إعادة تعيين كلمة المرور';

  @override
  String get backToSignIn => 'العودة لتسجيل الدخول';

  @override
  String get resetIntro =>
      'أدخل بريدك الإلكتروني وسنطلب من مدير النظام إعادة تعيين كلمة المرور.';

  @override
  String get enterValidEmail => 'أدخل بريدًا إلكترونيًا صحيحًا';

  @override
  String get requestReset => 'طلب إعادة التعيين';

  @override
  String get changePassword => 'تغيير كلمة المرور';

  @override
  String get changePasswordFailed => 'تعذّر تغيير كلمة المرور. حاول مرة أخرى.';

  @override
  String get changePasswordIntro =>
      'بعد التغيير سيتم تسجيل خروجك من كل الأجهزة، وعليك تسجيل الدخول مرة أخرى بكلمة المرور الجديدة.';

  @override
  String get currentPassword => 'كلمة المرور الحالية';

  @override
  String get enterCurrentPassword => 'أدخل كلمة المرور الحالية';

  @override
  String get newPassword => 'كلمة المرور الجديدة';

  @override
  String passwordLengthHint(String min, String max) {
    return 'من $min إلى $max حرفًا';
  }

  @override
  String atLeastChars(String min) {
    return '$min أحرف على الأقل';
  }

  @override
  String atMostChars(String max) {
    return '$max حرفًا كحد أقصى';
  }

  @override
  String get mustDiffer => 'يجب أن تختلف عن كلمة المرور الحالية';

  @override
  String get repeatPassword => 'أعد كتابة كلمة المرور الجديدة';

  @override
  String get passwordsDontMatch => 'كلمتا المرور غير متطابقتين';

  @override
  String get showPasswords => 'إظهار كلمات المرور';

  @override
  String get changing => 'جارٍ التغيير...';

  @override
  String get notificationSettings => 'إعدادات الإشعارات';

  @override
  String get ticketUpdates => 'تحديثات البلاغات';

  @override
  String get ticketUpdatesHint =>
      'عند استلام بلاغاتك أو إسنادها أو تحديثها أو حلّها.';

  @override
  String get deviceAlerts => 'تنبيهات الأجهزة';

  @override
  String get deviceAlertsHint => 'تنبيهات مهمة عن أجهزة قسمك.';

  @override
  String get notificationSettingsNote =>
      'محفوظة على هذا الجهاز. ستتحكم في الإشعارات الفورية بمجرد ربط التطبيق بخادم المستشفى.';

  @override
  String get logOutQuestion => 'تسجيل الخروج؟';

  @override
  String get logOut => 'تسجيل الخروج';

  @override
  String get profile => 'الملف الشخصي';

  @override
  String get hospital => 'المستشفى';

  @override
  String get department => 'القسم';

  @override
  String get appearance => 'المظهر';

  @override
  String get themeSystem => 'حسب الجهاز';

  @override
  String get themeLight => 'فاتح';

  @override
  String get themeDark => 'داكن';

  @override
  String get language => 'اللغة';

  @override
  String get languageSystem => 'لغة الهاتف';

  @override
  String get settings => 'الإعدادات';

  @override
  String appVersion(String version) {
    return 'IMedora Mobile إصدار $version';
  }

  @override
  String get demoData => ' (بيانات تجريبية)';

  @override
  String get takePhoto => 'التقاط صورة';

  @override
  String get chooseFromGallery => 'اختيار من المعرض';

  @override
  String get removePicture => 'حذف الصورة';

  @override
  String get cameraFailed => 'تعذّر فتح الكاميرا أو المعرض.';

  @override
  String get pictureRemoved => 'تم حذف صورة الملف الشخصي.';

  @override
  String get pictureUpdated => 'تم تحديث صورة الملف الشخصي.';

  @override
  String get somethingWrongShort => 'حدث خطأ ما. حاول مرة أخرى.';

  @override
  String get profilePicture => 'صورة الملف الشخصي';

  @override
  String get changeProfilePicture => 'تغيير صورة الملف الشخصي';

  @override
  String get scanDevice => 'مسح جهاز';

  @override
  String get loadListFailed => 'تعذّر تحميل هذه القائمة.';

  @override
  String errorTryAgain(String message) {
    return '$message حاول مرة أخرى';
  }

  @override
  String get loading => 'جارٍ التحميل...';

  @override
  String comingIn(String phase) {
    return 'قريبًا في $phase';
  }

  @override
  String get justNow => 'الآن';

  @override
  String minutesAgo(String n) {
    return 'منذ $n دقيقة';
  }

  @override
  String hoursAgo(String n) {
    return 'منذ $n ساعة';
  }

  @override
  String daysAgo(String n) {
    return 'منذ $n يوم';
  }

  @override
  String get navHome => 'الرئيسية';

  @override
  String get navScan => 'مسح';

  @override
  String get navTickets => 'البلاغات';

  @override
  String get navDevices => 'الأجهزة';

  @override
  String get navAi => 'المساعد';

  @override
  String get navProfile => 'حسابي';

  @override
  String get roleAdmin => 'مدير النظام';

  @override
  String get roleEngineer => 'مهندس طبي حيوي';

  @override
  String get roleTechnician => 'فني';

  @override
  String get roleStaff => 'موظف المستشفى';

  @override
  String get statusOpen => 'مفتوح';

  @override
  String get statusAssigned => 'تم الإسناد';

  @override
  String get statusInProgress => 'قيد التنفيذ';

  @override
  String get statusWaitingForParts => 'بانتظار قطع الغيار';

  @override
  String get statusResolved => 'تم الحل';

  @override
  String get statusClosed => 'مغلق';

  @override
  String get statusCancelled => 'ملغى';

  @override
  String get levelLow => 'منخفضة';

  @override
  String get levelMedium => 'متوسطة';

  @override
  String get levelHigh => 'عالية';

  @override
  String get levelCritical => 'حرجة';

  @override
  String get categoryNotWorking => 'الجهاز لا يعمل';

  @override
  String get categoryAbnormalReading => 'قراءة غير طبيعية';

  @override
  String get categoryPhysicalDamage => 'تلف مادي';

  @override
  String get categoryAlarm => 'إنذار/مشكلة';

  @override
  String get categoryPowerIssue => 'مشكلة في الكهرباء';

  @override
  String get categoryOther => 'أخرى';

  @override
  String get deviceOperational => 'يعمل';

  @override
  String get deviceUnderMaintenance => 'تحت الصيانة';

  @override
  String get deviceOutOfService => 'خارج الخدمة';

  @override
  String get deviceDecommissioned => 'مُخرَج من الخدمة نهائيًا';

  @override
  String get warrantyActive => 'تحت الضمان';

  @override
  String get warrantyExpiringSoon => 'ينتهي قريبًا';

  @override
  String get warrantyExpired => 'منتهي';

  @override
  String get warrantyUnknown => 'غير معروف';

  @override
  String get qaInspection => 'فحص';

  @override
  String get qaCalibration => 'معايرة';

  @override
  String get qaCompliance => 'مطابقة';

  @override
  String get qaPending => 'قيد الانتظار';

  @override
  String get qaPass => 'ناجح';

  @override
  String get qaFail => 'راسب';

  @override
  String get maintenancePreventive => 'وقائية';

  @override
  String get maintenanceCorrective => 'تصحيحية';

  @override
  String criticalityBadge(String level) {
    return 'أهمية $level';
  }

  @override
  String priorityBadge(String level) {
    return 'أولوية $level';
  }

  @override
  String get msgSessionEnded => 'انتهت جلستك. من فضلك سجّل الدخول مرة أخرى.';

  @override
  String get msgNoServer => 'تعذّر الوصول إلى الخادم.';

  @override
  String get msgNotFound => 'غير موجود.';

  @override
  String get msgNotAvailable => 'غير موجود أو غير متاح لك.';

  @override
  String get msgUploadTimeout => 'استغرق الرفع وقتًا طويلًا. حاول مرة أخرى.';

  @override
  String get msgFileUnreadable => 'تعذّرت قراءة الملف من هذا الجهاز.';

  @override
  String get msgServerTimeout => 'استغرق الخادم وقتًا طويلًا في الرد.';

  @override
  String get msgTlsFailed => 'فشل الاتصال الآمن بالخادم.';

  @override
  String get msgBadAnswer => 'أرسل الخادم ردًا غير متوقع.';

  @override
  String get msgBadRequest => 'تعذّر إتمام الطلب.';

  @override
  String get msgForbidden => 'غير مسموح لك بهذا الإجراء.';

  @override
  String get msgConflict =>
      'قام شخص آخر بتعديل هذا العنصر. من فضلك أعد التحميل.';

  @override
  String get msgFileTooLarge => 'حجم الملف كبير جدًا.';

  @override
  String get msgFileType => 'نوع الملف غير مدعوم.';

  @override
  String get msgCheckFields => 'من فضلك راجع الحقول المحددة.';

  @override
  String get msgTooMany => 'طلبات كثيرة. من فضلك انتظر قليلًا.';

  @override
  String get msgUnavailable => 'الخدمة غير متاحة مؤقتًا.';

  @override
  String get msgGeneric => 'حدث خطأ ما. من فضلك حاول مرة أخرى.';

  @override
  String get msgPasswordChanged =>
      'تم تغيير كلمة المرور. من فضلك سجّل الدخول مرة أخرى.';

  @override
  String get msgLoadTickets => 'تعذّر تحميل البلاغات.';

  @override
  String get msgLoadNotifications => 'تعذّر تحميل الإشعارات.';

  @override
  String get goodMorning => 'صباح الخير';

  @override
  String get goodAfternoon => 'مساء الخير';

  @override
  String get goodEvening => 'مساء الخير';

  @override
  String get browseDevices => 'تصفح الأجهزة';

  @override
  String get quickActions => 'إجراءات سريعة';

  @override
  String get reportProblem => 'الإبلاغ عن مشكلة';

  @override
  String get dueWork => 'الأعمال المستحقة';

  @override
  String get ticketQueue => 'قائمة البلاغات';

  @override
  String get myTickets => 'بلاغاتي';

  @override
  String get aiAssistant => 'المساعد الذكي';

  @override
  String get needsTriage => 'بحاجة إلى فرز';

  @override
  String get triage => 'الفرز';

  @override
  String get noTriage => 'لا توجد بلاغات مفتوحة بانتظار الإسناد.';

  @override
  String get assignedToMe => 'مُسندة إليّ';

  @override
  String get seeAll => 'عرض الكل';

  @override
  String get noAssigned => 'لا توجد بلاغات مُسندة إليك.';

  @override
  String get queueEmpty => 'القائمة فارغة.';

  @override
  String get open => 'فتح';

  @override
  String get ticketsIReported => 'بلاغات قدّمتها';

  @override
  String get recentTickets => 'أحدث البلاغات';

  @override
  String get notifications => 'الإشعارات';

  @override
  String get loadingTickets => 'جارٍ تحميل البلاغات...';

  @override
  String get noTicketsYet =>
      'لا توجد بلاغات بعد. ستظهر هنا المشكلات التي تبلغ عنها.';

  @override
  String notificationsUnread(String count) {
    return 'الإشعارات، $count غير مقروءة';
  }

  @override
  String get loadingNotifications => 'جارٍ تحميل الإشعارات...';

  @override
  String get retry => 'إعادة المحاولة';

  @override
  String inTotal(String count) {
    return '$count إجمالًا';
  }

  @override
  String get loadDueWorkFailed => 'تعذّر تحميل الأعمال المستحقة.';

  @override
  String get overdueMaintenance => 'صيانة\nمتأخرة';

  @override
  String get maintenanceDue30 => 'صيانة مستحقة\n(30 يومًا)';

  @override
  String get qaDue30 => 'فحوص جودة\n(30 يومًا)';

  @override
  String get tickets => 'البلاغات';

  @override
  String get queue => 'القائمة';

  @override
  String get reported => 'المُبلَّغ عنها';

  @override
  String get noAssignedTakeOne =>
      'لا توجد بلاغات مُسندة إليك.\nخذ بلاغًا من القائمة.';

  @override
  String get queueEmptyLong =>
      'القائمة فارغة: لا توجد بلاغات مفتوحة أو مُسندة.';

  @override
  String get searchTickets => 'ابحث في الوصف أو الجهاز';

  @override
  String get noTicketMatches => 'لا توجد بلاغات تطابق هذه الفلاتر.';

  @override
  String get noTicketsFound =>
      'لا توجد بلاغات.\nستظهر هنا المشكلات التي تبلغ عنها.';

  @override
  String get ticketHistory => 'سجل البلاغات';

  @override
  String get noTicketsForDevice => 'لا توجد بلاغات لهذا الجهاز.';

  @override
  String get assignTo => 'إسناد إلى';

  @override
  String get close => 'إغلاق';

  @override
  String get searchStaff => 'ابحث بالاسم أو البريد الإلكتروني';

  @override
  String get loadStaffFailed => 'تعذّر تحميل الموظفين.';

  @override
  String get noStaffMatches => 'لا يوجد فني أو مهندس مطابق.';

  @override
  String alreadyAssigned(String role) {
    return '$role - مُسند بالفعل';
  }

  @override
  String openAssignments(String role, String count) {
    return '$role - بلاغات مفتوحة: $count';
  }

  @override
  String get markAllRead => 'تعليم الكل كمقروء';

  @override
  String get noNotifications => 'لا توجد إشعارات بعد.';

  @override
  String get loadMore => 'تحميل المزيد';

  @override
  String get unread => 'غير مقروء';

  @override
  String get loadDevicesFailed => 'تعذّر تحميل الأجهزة.';

  @override
  String get searchDevices => 'ابحث بالاسم أو الكود أو الرقم التسلسلي أو القسم';

  @override
  String get loadingDevices => 'جارٍ تحميل الأجهزة...';

  @override
  String get noDevices => 'لا توجد أجهزة متاحة لك.';

  @override
  String noDevicesMatch(String query) {
    return 'لا توجد أجهزة تطابق \"$query\".';
  }

  @override
  String get archived => 'مؤرشف';

  @override
  String get loadDeviceFailed => 'تعذّر تحميل بيانات الجهاز.';

  @override
  String get flashlight => 'الكشاف';

  @override
  String get pointCamera => 'وجّه الكاميرا إلى رمز QR الخاص بالجهاز';

  @override
  String get cameraDenied =>
      'الكاميرا غير مسموح بها. اسمح بها من إعدادات الهاتف، أو اكتب الكود بالأسفل.';

  @override
  String get cameraUnavailable => 'تعذّر استخدام الكاميرا. اكتب الكود بالأسفل.';

  @override
  String get lookingUpDevice => 'جارٍ البحث عن الجهاز...';

  @override
  String get orEnterCode => 'أو أدخل كود الجهاز';

  @override
  String get deviceCodeExample => 'مثال: IMEDORA-DEV-001';

  @override
  String get findDevice => 'بحث عن الجهاز';

  @override
  String quantityUnit(String unit) {
    return 'الكمية ($unit)';
  }

  @override
  String inStock(String count) {
    return '$count في المخزون';
  }

  @override
  String get back => 'رجوع';

  @override
  String get add => 'إضافة';

  @override
  String get searchParts => 'ابحث باسم القطعة أو رقمها';

  @override
  String get noParts => 'لا توجد قطع غيار في مخزون هذا المستشفى.';

  @override
  String partStockLine(String number, String count, String unit) {
    return '$number - $count $unit في المخزون';
  }

  @override
  String get lowStock => ' (منخفض)';

  @override
  String get recordWork => 'تسجيل العمل';

  @override
  String get cancelTicketQuestion => 'إلغاء هذا البلاغ؟';

  @override
  String cancelTicketBody(String number) {
    return 'سيُغلق البلاغ $number كبلاغ ملغى. لا يمكن التراجع عن ذلك.';
  }

  @override
  String get cancelTicket => 'إلغاء البلاغ';

  @override
  String get ticketCancelled => 'تم إلغاء البلاغ.';

  @override
  String youTook(String number) {
    return 'استلمت البلاغ $number.';
  }

  @override
  String get leaveTicketQuestion => 'ترك هذا البلاغ؟';

  @override
  String leaveTicketBody(String number) {
    return 'لن تكون مُسندًا إلى البلاغ $number بعد الآن.';
  }

  @override
  String get leave => 'ترك';

  @override
  String youLeft(String number) {
    return 'تركت البلاغ $number.';
  }

  @override
  String personAssigned(String name, String number) {
    return 'تم إسناد البلاغ $number إلى $name.';
  }

  @override
  String get removeFromTicket => 'إزالة من البلاغ';

  @override
  String unassignQuestion(String name) {
    return 'إلغاء إسناد $name؟';
  }

  @override
  String unassignBody(String name, String number) {
    return 'لن يكون $name مُسندًا إلى البلاغ $number بعد الآن.';
  }

  @override
  String get unassign => 'إلغاء الإسناد';

  @override
  String personUnassigned(String name) {
    return 'تم إلغاء إسناد $name.';
  }

  @override
  String get priority => 'الأولوية';

  @override
  String priorityChanged(String value) {
    return 'تم تغيير الأولوية إلى $value.';
  }

  @override
  String get closeTicketQuestion => 'إغلاق هذا البلاغ؟';

  @override
  String closeTicketBody(String number) {
    return 'سيُغلق البلاغ $number. البلاغات المغلقة لا يمكن تعديلها.';
  }

  @override
  String get reopenQuestion => 'إعادة فتح هذا البلاغ؟';

  @override
  String reopenBody(String number) {
    return 'سيعود البلاغ $number إلى «قيد التنفيذ» للمُسندين إليه.';
  }

  @override
  String get reopen => 'إعادة فتح';

  @override
  String statusChanged(String value) {
    return 'تم تغيير الحالة إلى $value.';
  }

  @override
  String get recordWorkFirst => 'سجّل العمل أولًا';

  @override
  String get recordWorkFirstBody =>
      'لا يمكن حل البلاغ إلا بعد تسجيل أعمال الصيانة عليه.';

  @override
  String get resolveQuestion => 'حل هذا البلاغ؟';

  @override
  String resolveBody(String number) {
    return 'سيتم تعليم البلاغ $number كمحلول.';
  }

  @override
  String get resolve => 'حل';

  @override
  String get photoAdded => 'تمت إضافة الصورة.';

  @override
  String get ticket => 'البلاغ';

  @override
  String get loadingTicket => 'جارٍ تحميل البلاغ...';

  @override
  String get ticketNotFound => 'هذا البلاغ غير موجود أو غير متاح لك.';

  @override
  String get loadTicketFailed => 'تعذّر تحميل البلاغ.';

  @override
  String get takeTicket => 'استلام البلاغ';

  @override
  String get startWork => 'بدء العمل';

  @override
  String get resumeWork => 'استئناف العمل';

  @override
  String get waitingForParts => 'بانتظار قطع الغيار';

  @override
  String get addPhoto => 'إضافة صورة';

  @override
  String get closeTicket => 'إغلاق البلاغ';

  @override
  String get assignStaff => 'إسناد موظف';

  @override
  String get leaveTicket => 'ترك البلاغ';

  @override
  String get workRecords => 'سجلات العمل';

  @override
  String get loadRecordsFailed => 'تعذّر تحميل السجلات.';

  @override
  String get noWorkYet => 'لم يُسجَّل أي عمل بعد.';

  @override
  String partsCount(String count) {
    return ' - قطع الغيار: $count';
  }

  @override
  String reportedAt(String date) {
    return 'تم الإبلاغ $date';
  }

  @override
  String resolvedAt(String date) {
    return 'تم الحل $date';
  }

  @override
  String reportedBy(String name) {
    return 'أبلغ عنه $name';
  }

  @override
  String assignedToNames(String names) {
    return 'مُسند إلى $names';
  }

  @override
  String deviceCodeLine(String code) {
    return 'كود الجهاز: $code';
  }

  @override
  String get problem => 'المشكلة';

  @override
  String get attachments => 'المرفقات';

  @override
  String get timelineCreated => 'تم إنشاء البلاغ.';

  @override
  String get timelineDeleted => 'تم حذف البلاغ.';

  @override
  String timelineStatus(String status) {
    return 'تم تغيير حالة البلاغ إلى «$status».';
  }

  @override
  String timelinePriority(String to) {
    return 'تم تغيير الأولوية إلى «$to».';
  }

  @override
  String timelinePriorityFrom(String from, String to) {
    return 'تم تغيير الأولوية من «$from» إلى «$to».';
  }

  @override
  String timelineAssigned(String name) {
    return 'تم إسناد البلاغ إلى $name.';
  }

  @override
  String timelineUnassigned(String name) {
    return 'تم إلغاء إسناد البلاغ إلى $name.';
  }

  @override
  String timelineWork(String description) {
    return 'العمل المنفذ: $description';
  }

  @override
  String get timelineSomeone => 'أحد الموظفين';

  @override
  String get updates => 'التحديثات';

  @override
  String get noUpdates => 'لا توجد تحديثات بعد.';

  @override
  String get followTicket =>
      'يمكنك متابعة هذا البلاغ هنا. سيحدّث الفريق الطبي الحيوي حالته.';

  @override
  String openPhoto(String name) {
    return 'فتح الصورة $name';
  }

  @override
  String maxPhotos(String count) {
    return 'يمكنك إرفاق $count صور كحد أقصى.';
  }

  @override
  String get cameraFailedReport => 'تعذّر فتح الكاميرا أو المعرض.';

  @override
  String get deviceArchived =>
      'هذا الجهاز مؤرشف. لا يمكن الإبلاغ عن مشكلات جديدة له.';

  @override
  String get sendReportFailed => 'تعذّر إرسال البلاغ. حاول مرة أخرى.';

  @override
  String get uploadFailedDot => 'فشل الرفع.';

  @override
  String get draftRestored => 'تمت استعادة المسودة';

  @override
  String get draftRestoredBody =>
      'تم الاحتفاظ ببلاغك غير المُرسل على هذا الجهاز.';

  @override
  String get discard => 'تجاهل';

  @override
  String get device => 'الجهاز';

  @override
  String get selectDeviceError => 'من فضلك اختر الجهاز';

  @override
  String get whatProblem => 'ما المشكلة؟';

  @override
  String get chooseCategory => 'من فضلك اختر نوع المشكلة';

  @override
  String get description => 'الوصف';

  @override
  String get descriptionHint => 'ماذا حدث؟ اذكر أي إنذار أو رسالة خطأ.';

  @override
  String get descriptionError => 'من فضلك صِف المشكلة (10 أحرف على الأقل)';

  @override
  String get priorityOptional => 'الأولوية (اختياري)';

  @override
  String get priorityHint =>
      'غير متأكد؟ اتركها فارغة وسيحددها الفريق الطبي الحيوي.';

  @override
  String get photosOptional => 'الصور (اختياري)';

  @override
  String get sending => 'جارٍ الإرسال...';

  @override
  String get submitReport => 'إرسال البلاغ';

  @override
  String get loadingDevice => 'جارٍ تحميل الجهاز...';

  @override
  String get change => 'تغيير';

  @override
  String get selectDevice => 'اختر جهازًا';

  @override
  String get chooseDeviceHint => 'اختر الجهاز الذي به مشكلة';

  @override
  String get removePhoto => 'حذف الصورة';

  @override
  String get searchNameOrCode => 'ابحث بالاسم أو الكود';

  @override
  String get noDevicesSearch => 'لا توجد أجهزة تطابق بحثك.';

  @override
  String get problemReported => 'تم الإبلاغ عن المشكلة';

  @override
  String ticketCreated(String number, String device, String code) {
    return 'تم إنشاء البلاغ $number للجهاز $device ($code).\nتم إخطار الفريق الطبي الحيوي.';
  }

  @override
  String get retryFailedPhotos => 'إعادة رفع الصور الفاشلة';

  @override
  String get uploadingKeepOpen =>
      'جارٍ رفع الصور... من فضلك أبقِ هذه الشاشة مفتوحة.';

  @override
  String get backToHome => 'العودة للرئيسية';

  @override
  String get viewMyTickets => 'عرض بلاغاتي';

  @override
  String get waiting => 'في الانتظار';

  @override
  String get uploading => 'جارٍ الرفع...';

  @override
  String get uploaded => 'تم الرفع';

  @override
  String get uploadFailed => 'فشل الرفع';

  @override
  String photoN(String n) {
    return 'صورة $n';
  }

  @override
  String get deviceNotFound => 'هذا الجهاز غير موجود أو غير متاح لك.';

  @override
  String get deviceStatus => 'حالة الجهاز';

  @override
  String get otherDepartmentNotice =>
      'هذا الجهاز تابع لقسم آخر. تظهر المعلومات الأساسية فقط، ويمكنك مع ذلك الإبلاغ عن مشكلة.';

  @override
  String get archivedNotice =>
      'هذا الجهاز مؤرشف. يمكن قراءة سجله، لكن لا يمكن الإبلاغ عن مشكلات جديدة.';

  @override
  String get changeStatus => 'تغيير الحالة';

  @override
  String get manufacturer => 'الشركة المصنعة';

  @override
  String get model => 'الموديل';

  @override
  String get location => 'الموقع';

  @override
  String get notSpecified => 'غير محدد';

  @override
  String get serialNumber => 'الرقم التسلسلي';

  @override
  String get riskLevel => 'مستوى الخطورة';

  @override
  String get nextMaintenance => 'الصيانة القادمة';

  @override
  String get warranty => 'الضمان';

  @override
  String untilDate(String date) {
    return 'حتى $date';
  }

  @override
  String get technicalFile => 'الملف الفني';

  @override
  String get viewTicketHistory => 'عرض سجل البلاغات';

  @override
  String get askAi => 'اسأل المساعد';

  @override
  String riskSaved(String level) {
    return 'تم حفظ تقييم الخطورة: $level.';
  }

  @override
  String get riskCorrected => 'تم تصحيح تقييم الخطورة.';

  @override
  String qaSaved(String type, String result) {
    return 'تم حفظ $type: $result.';
  }

  @override
  String qaUpdated(String result) {
    return 'تم تحديث سجل الجودة: $result.';
  }

  @override
  String get history => 'السجل';

  @override
  String get maintenance => 'الصيانة';

  @override
  String get schedules => 'الجداول';

  @override
  String get risk => 'الخطورة';

  @override
  String get qa => 'الجودة';

  @override
  String get documents => 'المستندات';

  @override
  String get noHistory => 'لا يوجد سجل بعد.';

  @override
  String get noMaintenance => 'لا توجد صيانة مسجلة.';

  @override
  String get noSchedules => 'لا توجد جداول صيانة.';

  @override
  String get newRiskAssessment => 'تقييم خطورة جديد';

  @override
  String riskLine(String level) {
    return 'الخطورة: $level';
  }

  @override
  String get noRisk => 'لا توجد تقييمات خطورة.';

  @override
  String get newQaCheck => 'فحص جودة جديد';

  @override
  String get noQa => 'لا توجد فحوص جودة.';

  @override
  String get documentAdded => 'تمت إضافة المستند.';

  @override
  String get deleteDocumentQuestion => 'حذف هذا المستند؟';

  @override
  String deleteDocumentBody(String name) {
    return 'سيُحذف $name من الجهاز. لا يمكن التراجع عن ذلك.';
  }

  @override
  String get delete => 'حذف';

  @override
  String get documentDeleted => 'تم حذف المستند.';

  @override
  String get loadDocumentsFailed => 'تعذّر تحميل المستندات.';

  @override
  String get choosePhoto => 'اختيار صورة';

  @override
  String get noDocuments => 'لا توجد مستندات.';

  @override
  String get partAdded => 'تمت إضافة القطعة.';

  @override
  String get recordCorrected => 'تم تصحيح السجل.';

  @override
  String quantityOf(String name) {
    return 'كمية $name';
  }

  @override
  String get save => 'حفظ';

  @override
  String get quantityChanged =>
      'تم تغيير الكمية: أُخذ الفرق من المخزون أو أُعيد إليه.';

  @override
  String removePartQuestion(String name) {
    return 'إزالة $name؟';
  }

  @override
  String removePartBody(String qty, String unit) {
    return 'سيعود $qty $unit إلى المخزون. يُحفظ التغيير في سجل المخزون.';
  }

  @override
  String get remove => 'إزالة';

  @override
  String get partRemoved => 'تمت إزالة القطعة.';

  @override
  String get workRecord => 'سجل العمل';

  @override
  String get recordNotFound => 'هذا السجل غير موجود أو غير متاح لك.';

  @override
  String get loadRecordFailed => 'تعذّر تحميل السجل.';

  @override
  String typeMaintenance(String type) {
    return 'صيانة $type';
  }

  @override
  String get correctRecord => 'تصحيح السجل';

  @override
  String get spareParts => 'قطع الغيار';

  @override
  String get addPart => 'إضافة قطعة';

  @override
  String get none => 'لا يوجد';

  @override
  String get correctPart => 'تصحيح هذه القطعة';

  @override
  String get changeQuantity => 'تغيير الكمية';

  @override
  String get removePart => 'إزالة القطعة';

  @override
  String get photosAndDocuments => 'الصور والمستندات';

  @override
  String get whatWasDone => 'ما الذي تم';

  @override
  String get performedAt => 'تاريخ التنفيذ';

  @override
  String scheduledDateFixed(String date) {
    return '$date\nعمل مجدول: لا يمكن تغيير التاريخ.';
  }

  @override
  String get saveRecordFailed => 'تعذّر حفظ سجل العمل.';

  @override
  String get unableToLoad => 'تعذّر التحميل.';

  @override
  String get noMaintenanceTypes =>
      'لا توجد أنواع صيانة بعد. اطلب من مدير النظام إضافتها.';

  @override
  String get archivedNoWork => 'هذا الجهاز مؤرشف: لا يمكن تسجيل عمل عليه.';

  @override
  String get partsNotKept => 'قطع الغيار لا تُحفظ في المسودة: أضفها مرة أخرى.';

  @override
  String get forTicket => 'لبلاغ';

  @override
  String get scheduledMaintenance => 'صيانة مجدولة';

  @override
  String get typeOfWork => 'نوع العمل';

  @override
  String get chooseTypeOfWork => 'اختر نوع العمل';

  @override
  String get describeWork => 'صِف العمل';

  @override
  String get now => 'الآن';

  @override
  String get sparePartsUsed => 'قطع الغيار المستخدمة';

  @override
  String get saving => 'جارٍ الحفظ...';

  @override
  String get saveWorkRecord => 'حفظ سجل العمل';

  @override
  String get workRecorded => 'تم تسجيل العمل';

  @override
  String workOnDevice(String type, String device) {
    return 'عمل $type على $device';
  }

  @override
  String withParts(String count) {
    return ' مع $count من قطع الغيار';
  }

  @override
  String get addPhotosOrOpen => 'أضف صورًا أو افتح السجل';

  @override
  String get done => 'تم';

  @override
  String overdueSince(String date) {
    return 'متأخرة منذ $date';
  }

  @override
  String dueOn(String date) {
    return 'مستحقة $date';
  }

  @override
  String everyDays(String count) {
    return 'كل $count يومًا';
  }

  @override
  String overdueByDays(String count) {
    return 'متأخرة $count يوم';
  }

  @override
  String get dueToday => 'مستحقة اليوم';

  @override
  String dueInDays(String count) {
    return 'مستحقة خلال $count يوم';
  }

  @override
  String nextDue(String date) {
    return 'الاستحقاق القادم $date';
  }

  @override
  String lastResult(String type, String result) {
    return '$type - آخر نتيجة $result';
  }

  @override
  String partCount(String count) {
    return 'قطع الغيار: $count';
  }

  @override
  String get qaChecks => 'فحوص الجودة';

  @override
  String noMaintenanceDue(String days) {
    return 'لا توجد صيانة مستحقة خلال $days يومًا القادمة.';
  }

  @override
  String noQaDue(String days) {
    return 'لا توجد فحوص جودة مستحقة خلال $days يومًا القادمة.';
  }

  @override
  String get saveQaFailed => 'تعذّر حفظ فحص الجودة.';

  @override
  String get qaResult => 'نتيجة فحص الجودة';

  @override
  String get typeOfCheck => 'نوع الفحص';

  @override
  String get result => 'النتيجة';

  @override
  String get finalResultFixed => 'لا يمكن تغيير النتيجة النهائية.';

  @override
  String get passFailFinal => 'النجاح والرسوب نتائج نهائية.';

  @override
  String get findings => 'الملاحظات';

  @override
  String get nextDueDate => 'تاريخ الاستحقاق القادم';

  @override
  String get saveRiskFailed => 'تعذّر حفظ تقييم الخطورة.';

  @override
  String get correctAssessment => 'تصحيح التقييم';

  @override
  String get notes => 'ملاحظات';

  @override
  String get newChat => 'محادثة جديدة';

  @override
  String get aiUnavailable => 'المساعد غير متاح حاليًا';

  @override
  String get aiDataAccessOffTitle => 'لا يوجد وصول إلى سجلات المستشفى';

  @override
  String get aiDataAccessOff =>
      'لا يملك المساعد صلاحية الوصول إلى سجلات المستشفى المباشرة، لذلك لا يمكنه الإجابة عن هذا السؤال. ما زال بإمكانه المساعدة في الأسئلة العامة وأدلة الاستخدام.';

  @override
  String aboutDevice(String name, String code) {
    return 'عن: $name ($code)';
  }

  @override
  String get you => 'أنت';

  @override
  String get assistant => 'المساعد';

  @override
  String get assistantTyping => 'المساعد يكتب';

  @override
  String get thinking => 'يفكر...';

  @override
  String get askQuestion => 'اكتب سؤالك...';

  @override
  String get send => 'إرسال';

  @override
  String get aiSafetyNotice =>
      'للمعلومات فقط. لا أغني عن المهندسين الطبيين أو الفنيين. في حالات الطوارئ اتبع إجراءات المستشفى.';

  @override
  String get aiDisclaimer =>
      'للمعلومات فقط، ولا يغني عن المهندسين الطبيين الحيويين.';

  @override
  String get aiQDeviceStatus => 'ما حالة هذا الجهاز؟';

  @override
  String get aiQLastService => 'متى كانت آخر صيانة لهذا الجهاز؟';

  @override
  String get aiQReport => 'كيف أبلغ عن مشكلة؟';

  @override
  String get aiQStops => 'ماذا أفعل إذا توقف الجهاز عن العمل؟';

  @override
  String get aiQDev001 => 'ما حالة الجهاز DEV-001؟';

  @override
  String get aiQMyTickets => 'ما حالة بلاغاتي؟';

  @override
  String get aiWelcomeDevice =>
      'أهلًا! اسألني عن هذا الجهاز: حالته، أو سجل صيانته، أو ماذا تفعل إذا حدث عطل.';

  @override
  String get aiWelcome =>
      'أهلًا! أنا مساعد IMedora. أستطيع الإجابة عن أسئلة بسيطة عن الأجهزة والبلاغات وطريقة استخدام التطبيق.';

  @override
  String aiWait(String message, String seconds) {
    return '$message يمكنك السؤال مرة أخرى بعد $seconds ثانية.';
  }

  @override
  String get aiNoticeVerified => 'تم التحقق من سجلات IMedora';

  @override
  String get aiNoticeDocumentsReview =>
      'لم يتم التحقق من هذا الرد، راجع الوثيقة قبل الاعتماد عليه';

  @override
  String get aiSources => 'المصادر';

  @override
  String get aiDetails => 'التفاصيل';

  @override
  String get aiNoticeReview =>
      'لم يتم التحقق من هذا الرد، راجع السجل قبل الاعتماد عليه';

  @override
  String get aiNoticeNoData => 'البيانات المطلوبة غير متاحة في IMedora.';

  @override
  String get aiNoticeGeneral => 'معلومات عامة، وليست من سجلات المستشفى';

  @override
  String get aiNoticeBlocked =>
      'تم حجب الإجابة: لم يتمكن الفحص التلقائي من تأكيدها. أعد السؤال، أو راجع الدليل أو زميلًا.';

  @override
  String get aiNoticeDocuments => 'من الوثائق المرجعية';

  @override
  String get msgDepartmentRequired =>
      'يجب أن يعيّنك أحد المسؤولين في قسم قبل أن تتمكن من الوصول إلى الأجهزة.';
}
