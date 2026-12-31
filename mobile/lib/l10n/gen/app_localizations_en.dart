// ignore: unused_import
import 'package:intl/intl.dart' as intl;

import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get appName => 'IMedora';

  @override
  String get email => 'Email';

  @override
  String get password => 'Password';

  @override
  String get showPassword => 'Show password';

  @override
  String get hidePassword => 'Hide password';

  @override
  String get tryAgain => 'Try again';

  @override
  String get cancel => 'Cancel';

  @override
  String get loginSubtitle => 'Sign in to report and track device issues';

  @override
  String get enterEmail => 'Please enter your email';

  @override
  String get enterPassword => 'Please enter your password';

  @override
  String get forgotPassword => 'Forgot password?';

  @override
  String get signIn => 'Sign in';

  @override
  String get demoAccounts =>
      'Demo mode (password Demo123!)\ndemo@imedora.local - hospital staff\ntech@imedora.local - technician\nengineer@imedora.local - biomedical engineer\nadmin@imedora.local - administrator';

  @override
  String get resetPassword => 'Reset password';

  @override
  String get backToSignIn => 'Back to sign in';

  @override
  String get resetIntro =>
      'Enter your email and we will ask your administrator to reset your password.';

  @override
  String get enterValidEmail => 'Enter a valid email';

  @override
  String get requestReset => 'Request reset';

  @override
  String get changePassword => 'Change password';

  @override
  String get changePasswordFailed =>
      'Unable to change the password. Please try again.';

  @override
  String get changePasswordIntro =>
      'After the change you will be signed out on every device and must sign in again with the new password.';

  @override
  String get currentPassword => 'Current password';

  @override
  String get enterCurrentPassword => 'Enter your current password';

  @override
  String get newPassword => 'New password';

  @override
  String passwordLengthHint(String min, String max) {
    return '$min to $max characters';
  }

  @override
  String atLeastChars(String min) {
    return 'At least $min characters';
  }

  @override
  String atMostChars(String max) {
    return 'At most $max characters';
  }

  @override
  String get mustDiffer => 'Must be different from the current password';

  @override
  String get repeatPassword => 'Repeat the new password';

  @override
  String get passwordsDontMatch => 'The passwords do not match';

  @override
  String get showPasswords => 'Show passwords';

  @override
  String get changing => 'Changing...';

  @override
  String get notificationSettings => 'Notification settings';

  @override
  String get ticketUpdates => 'Ticket updates';

  @override
  String get ticketUpdatesHint =>
      'When your tickets are received, assigned, updated or resolved.';

  @override
  String get deviceAlerts => 'Device alerts';

  @override
  String get deviceAlertsHint =>
      'Important notices about devices in your department.';

  @override
  String get notificationSettingsNote =>
      'Saved on this device. They will control push alerts once the app is connected to the hospital server.';

  @override
  String get logOutQuestion => 'Log out?';

  @override
  String get logOut => 'Log out';

  @override
  String get profile => 'Profile';

  @override
  String get hospital => 'Hospital';

  @override
  String get department => 'Department';

  @override
  String get appearance => 'Appearance';

  @override
  String get themeSystem => 'System';

  @override
  String get themeLight => 'Light';

  @override
  String get themeDark => 'Dark';

  @override
  String get language => 'Language';

  @override
  String get languageSystem => 'Phone language';

  @override
  String get settings => 'Settings';

  @override
  String appVersion(String version) {
    return 'IMedora Mobile v$version';
  }

  @override
  String get demoData => ' (demo data)';

  @override
  String get takePhoto => 'Take a photo';

  @override
  String get chooseFromGallery => 'Choose from gallery';

  @override
  String get removePicture => 'Remove picture';

  @override
  String get cameraFailed => 'Could not open the camera or gallery.';

  @override
  String get pictureRemoved => 'Profile picture removed.';

  @override
  String get pictureUpdated => 'Profile picture updated.';

  @override
  String get somethingWrongShort => 'Something went wrong. Try again.';

  @override
  String get profilePicture => 'Profile picture';

  @override
  String get changeProfilePicture => 'Change profile picture';

  @override
  String get scanDevice => 'Scan device';

  @override
  String get loadListFailed => 'Unable to load this list.';

  @override
  String errorTryAgain(String message) {
    return '$message Try again';
  }

  @override
  String get loading => 'Loading...';

  @override
  String comingIn(String phase) {
    return 'Coming in $phase';
  }

  @override
  String get justNow => 'Just now';

  @override
  String minutesAgo(String n) {
    return '$n min ago';
  }

  @override
  String hoursAgo(String n) {
    return '$n h ago';
  }

  @override
  String daysAgo(String n) {
    return '$n d ago';
  }

  @override
  String get navHome => 'Home';

  @override
  String get navScan => 'Scan';

  @override
  String get navTickets => 'Tickets';

  @override
  String get navDevices => 'Devices';

  @override
  String get navAi => 'AI';

  @override
  String get navProfile => 'Profile';

  @override
  String get roleAdmin => 'Administrator';

  @override
  String get roleEngineer => 'Biomedical Engineer';

  @override
  String get roleTechnician => 'Technician';

  @override
  String get roleStaff => 'Hospital staff';

  @override
  String get statusOpen => 'Open';

  @override
  String get statusAssigned => 'Assigned';

  @override
  String get statusInProgress => 'In Progress';

  @override
  String get statusWaitingForParts => 'Waiting for Parts';

  @override
  String get statusResolved => 'Resolved';

  @override
  String get statusClosed => 'Closed';

  @override
  String get statusCancelled => 'Cancelled';

  @override
  String get levelLow => 'Low';

  @override
  String get levelMedium => 'Medium';

  @override
  String get levelHigh => 'High';

  @override
  String get levelCritical => 'Critical';

  @override
  String get categoryNotWorking => 'Device not working';

  @override
  String get categoryAbnormalReading => 'Abnormal reading';

  @override
  String get categoryPhysicalDamage => 'Physical damage';

  @override
  String get categoryAlarm => 'Alarm/problem';

  @override
  String get categoryPowerIssue => 'Power issue';

  @override
  String get categoryOther => 'Other';

  @override
  String get deviceOperational => 'Operational';

  @override
  String get deviceUnderMaintenance => 'Under maintenance';

  @override
  String get deviceOutOfService => 'Out of service';

  @override
  String get deviceDecommissioned => 'Decommissioned';

  @override
  String get warrantyActive => 'Under warranty';

  @override
  String get warrantyExpiringSoon => 'Expires soon';

  @override
  String get warrantyExpired => 'Expired';

  @override
  String get warrantyUnknown => 'Unknown';

  @override
  String get qaInspection => 'Inspection';

  @override
  String get qaCalibration => 'Calibration';

  @override
  String get qaCompliance => 'Compliance';

  @override
  String get qaPending => 'Pending';

  @override
  String get qaPass => 'Pass';

  @override
  String get qaFail => 'Fail';

  @override
  String get maintenancePreventive => 'Preventive';

  @override
  String get maintenanceCorrective => 'Corrective';

  @override
  String criticalityBadge(String level) {
    return '$level criticality';
  }

  @override
  String priorityBadge(String level) {
    return '$level priority';
  }

  @override
  String get msgSessionEnded => 'Your session has ended. Please sign in again.';

  @override
  String get msgNoServer => 'Unable to reach the server.';

  @override
  String get msgNotFound => 'Not found.';

  @override
  String get msgNotAvailable => 'Not found or not available to you.';

  @override
  String get msgUploadTimeout => 'The upload took too long. Please try again.';

  @override
  String get msgFileUnreadable =>
      'The file could not be read from this device.';

  @override
  String get msgServerTimeout => 'The server took too long to answer.';

  @override
  String get msgTlsFailed => 'Secure connection to the server failed.';

  @override
  String get msgBadAnswer => 'The server sent an unexpected answer.';

  @override
  String get msgBadRequest => 'The request could not be completed.';

  @override
  String get msgForbidden => 'You are not allowed to do this.';

  @override
  String get msgConflict =>
      'This item was changed by someone else. Please reload.';

  @override
  String get msgFileTooLarge => 'The file is too large.';

  @override
  String get msgFileType => 'This file type is not supported.';

  @override
  String get msgCheckFields => 'Please check the highlighted fields.';

  @override
  String get msgTooMany => 'Too many requests. Please wait a moment.';

  @override
  String get msgUnavailable => 'The service is temporarily unavailable.';

  @override
  String get msgGeneric => 'Something went wrong. Please try again.';

  @override
  String get msgPasswordChanged =>
      'Your password was changed. Please sign in again.';

  @override
  String get msgLoadTickets => 'Unable to load tickets.';

  @override
  String get msgLoadNotifications => 'Unable to load notifications.';

  @override
  String get goodMorning => 'Good morning';

  @override
  String get goodAfternoon => 'Good afternoon';

  @override
  String get goodEvening => 'Good evening';

  @override
  String get browseDevices => 'Browse devices';

  @override
  String get quickActions => 'Quick actions';

  @override
  String get reportProblem => 'Report problem';

  @override
  String get dueWork => 'Due work';

  @override
  String get ticketQueue => 'Ticket queue';

  @override
  String get myTickets => 'My tickets';

  @override
  String get aiAssistant => 'AI Assistant';

  @override
  String get needsTriage => 'Needs triage';

  @override
  String get triage => 'Triage';

  @override
  String get noTriage => 'No open ticket waits for an assignee.';

  @override
  String get assignedToMe => 'Assigned to me';

  @override
  String get seeAll => 'See all';

  @override
  String get noAssigned => 'No tickets are assigned to you.';

  @override
  String get queueEmpty => 'The queue is empty.';

  @override
  String get open => 'Open';

  @override
  String get ticketsIReported => 'Tickets I reported';

  @override
  String get recentTickets => 'Recent tickets';

  @override
  String get notifications => 'Notifications';

  @override
  String get loadingTickets => 'Loading tickets...';

  @override
  String get noTicketsYet =>
      'No tickets yet. Problems you report will appear here.';

  @override
  String notificationsUnread(String count) {
    return 'Notifications, $count unread';
  }

  @override
  String get loadingNotifications => 'Loading notifications...';

  @override
  String get retry => 'Retry';

  @override
  String inTotal(String count) {
    return '$count in total';
  }

  @override
  String get loadDueWorkFailed => 'Unable to load due work.';

  @override
  String get overdueMaintenance => 'Overdue\nmaintenance';

  @override
  String get maintenanceDue30 => 'Maintenance\ndue (30 d)';

  @override
  String get qaDue30 => 'QA checks\ndue (30 d)';

  @override
  String get tickets => 'Tickets';

  @override
  String get queue => 'Queue';

  @override
  String get reported => 'Reported';

  @override
  String get noAssignedTakeOne =>
      'No tickets are assigned to you.\nTake one from the queue.';

  @override
  String get queueEmptyLong =>
      'The queue is empty: no open or assigned tickets.';

  @override
  String get searchTickets => 'Search description or device';

  @override
  String get noTicketMatches => 'No ticket matches these filters.';

  @override
  String get noTicketsFound =>
      'No tickets found.\nProblems you report will appear here.';

  @override
  String get ticketHistory => 'Ticket history';

  @override
  String get noTicketsForDevice => 'No tickets for this device.';

  @override
  String get assignTo => 'Assign to';

  @override
  String get close => 'Close';

  @override
  String get searchStaff => 'Search name or e-mail';

  @override
  String get loadStaffFailed => 'Unable to load staff.';

  @override
  String get noStaffMatches => 'No technician or engineer matches.';

  @override
  String alreadyAssigned(String role) {
    return '$role - already assigned';
  }

  @override
  String openAssignments(String role, String count) {
    return '$role - $count open tickets';
  }

  @override
  String get markAllRead => 'Mark all read';

  @override
  String get noNotifications => 'No notifications yet.';

  @override
  String get loadMore => 'Load more';

  @override
  String get unread => 'Unread';

  @override
  String get loadDevicesFailed => 'Unable to load devices.';

  @override
  String get searchDevices => 'Search name, code, serial or department';

  @override
  String get loadingDevices => 'Loading devices...';

  @override
  String get noDevices => 'No devices are available to you.';

  @override
  String noDevicesMatch(String query) {
    return 'No devices match \"$query\".';
  }

  @override
  String get archived => 'Archived';

  @override
  String get loadDeviceFailed => 'Unable to load device information.';

  @override
  String get flashlight => 'Flashlight';

  @override
  String get pointCamera => 'Point the camera at the device QR code';

  @override
  String get cameraDenied =>
      'The camera is not allowed. Allow it in the phone settings, or type the code below.';

  @override
  String get cameraUnavailable =>
      'The camera cannot be used. Type the code below.';

  @override
  String get lookingUpDevice => 'Looking up device...';

  @override
  String get orEnterCode => 'Or enter the device code';

  @override
  String get deviceCodeExample => 'e.g. IMEDORA-DEV-001';

  @override
  String get findDevice => 'Find device';

  @override
  String quantityUnit(String unit) {
    return 'Quantity ($unit)';
  }

  @override
  String inStock(String count) {
    return '$count in stock';
  }

  @override
  String get back => 'Back';

  @override
  String get add => 'Add';

  @override
  String get searchParts => 'Search part name or number';

  @override
  String get noParts => 'No stocked parts found at this hospital.';

  @override
  String partStockLine(String number, String count, String unit) {
    return '$number - $count $unit in stock';
  }

  @override
  String get lowStock => ' (low)';

  @override
  String get recordWork => 'Record work';

  @override
  String get cancelTicketQuestion => 'Cancel this ticket?';

  @override
  String cancelTicketBody(String number) {
    return '$number will be closed as cancelled. This cannot be undone.';
  }

  @override
  String get cancelTicket => 'Cancel ticket';

  @override
  String get ticketCancelled => 'Ticket cancelled.';

  @override
  String youTook(String number) {
    return 'You took $number.';
  }

  @override
  String get leaveTicketQuestion => 'Leave this ticket?';

  @override
  String leaveTicketBody(String number) {
    return 'You will no longer be assigned to $number.';
  }

  @override
  String get leave => 'Leave';

  @override
  String youLeft(String number) {
    return 'You left $number.';
  }

  @override
  String personAssigned(String name, String number) {
    return '$name assigned to $number.';
  }

  @override
  String get removeFromTicket => 'Remove from the ticket';

  @override
  String unassignQuestion(String name) {
    return 'Unassign $name?';
  }

  @override
  String unassignBody(String name, String number) {
    return '$name will no longer be assigned to $number.';
  }

  @override
  String get unassign => 'Unassign';

  @override
  String personUnassigned(String name) {
    return '$name unassigned.';
  }

  @override
  String get priority => 'Priority';

  @override
  String priorityChanged(String value) {
    return 'Priority changed to $value.';
  }

  @override
  String get closeTicketQuestion => 'Close this ticket?';

  @override
  String closeTicketBody(String number) {
    return '$number will be closed. Closed tickets cannot change.';
  }

  @override
  String get reopenQuestion => 'Reopen this ticket?';

  @override
  String reopenBody(String number) {
    return '$number goes back to In progress for its assignees.';
  }

  @override
  String get reopen => 'Reopen';

  @override
  String statusChanged(String value) {
    return 'Status changed to $value.';
  }

  @override
  String get recordWorkFirst => 'Record the work first';

  @override
  String get recordWorkFirstBody =>
      'A ticket can be resolved only after the maintenance work is recorded on it.';

  @override
  String get resolveQuestion => 'Resolve this ticket?';

  @override
  String resolveBody(String number) {
    return '$number will be marked as resolved.';
  }

  @override
  String get resolve => 'Resolve';

  @override
  String get photoAdded => 'Photo added.';

  @override
  String get ticket => 'Ticket';

  @override
  String get loadingTicket => 'Loading ticket...';

  @override
  String get ticketNotFound =>
      'This ticket was not found or is not available to you.';

  @override
  String get loadTicketFailed => 'Unable to load ticket.';

  @override
  String get takeTicket => 'Take ticket';

  @override
  String get startWork => 'Start work';

  @override
  String get resumeWork => 'Resume work';

  @override
  String get waitingForParts => 'Waiting for parts';

  @override
  String get addPhoto => 'Add photo';

  @override
  String get closeTicket => 'Close ticket';

  @override
  String get assignStaff => 'Assign staff';

  @override
  String get leaveTicket => 'Leave ticket';

  @override
  String get workRecords => 'Work records';

  @override
  String get loadRecordsFailed => 'Unable to load records.';

  @override
  String get noWorkYet => 'No work recorded yet.';

  @override
  String partsCount(String count) {
    return ' - $count part(s)';
  }

  @override
  String reportedAt(String date) {
    return 'Reported $date';
  }

  @override
  String resolvedAt(String date) {
    return 'Resolved $date';
  }

  @override
  String reportedBy(String name) {
    return 'Reported by $name';
  }

  @override
  String assignedToNames(String names) {
    return 'Assigned to $names';
  }

  @override
  String deviceCodeLine(String code) {
    return 'Device code: $code';
  }

  @override
  String get problem => 'Problem';

  @override
  String get attachments => 'Attachments';

  @override
  String get timelineCreated => 'Ticket created.';

  @override
  String get timelineDeleted => 'Ticket deleted.';

  @override
  String timelineStatus(String status) {
    return 'Status changed to $status.';
  }

  @override
  String timelinePriority(String to) {
    return 'Priority changed to $to.';
  }

  @override
  String timelinePriorityFrom(String from, String to) {
    return 'Priority changed from $from to $to.';
  }

  @override
  String timelineAssigned(String name) {
    return 'Assigned to $name.';
  }

  @override
  String timelineUnassigned(String name) {
    return '$name unassigned.';
  }

  @override
  String timelineWork(String description) {
    return 'Work performed: $description';
  }

  @override
  String get timelineSomeone => 'a staff member';

  @override
  String get updates => 'Updates';

  @override
  String get noUpdates => 'No updates yet.';

  @override
  String get followTicket =>
      'You can follow this ticket here. The biomedical team will update its status.';

  @override
  String openPhoto(String name) {
    return 'Open photo $name';
  }

  @override
  String maxPhotos(String count) {
    return 'You can attach up to $count photos.';
  }

  @override
  String get cameraFailedReport => 'Unable to open the camera or gallery.';

  @override
  String get deviceArchived =>
      'This device is archived. New problems cannot be reported.';

  @override
  String get sendReportFailed =>
      'Could not send your report. Please try again.';

  @override
  String get uploadFailedDot => 'Upload failed.';

  @override
  String get draftRestored => 'Draft restored';

  @override
  String get draftRestoredBody => 'Your unsent report was kept on this device.';

  @override
  String get discard => 'Discard';

  @override
  String get device => 'Device';

  @override
  String get selectDeviceError => 'Please select the device';

  @override
  String get whatProblem => 'What is the problem?';

  @override
  String get chooseCategory => 'Please choose a category';

  @override
  String get description => 'Description';

  @override
  String get descriptionHint =>
      'What happened? Mention any alarm or error message.';

  @override
  String get descriptionError =>
      'Please describe the problem (at least 10 characters)';

  @override
  String get priorityOptional => 'Priority (optional)';

  @override
  String get priorityHint =>
      'Not sure? Leave it empty - the biomedical team will decide.';

  @override
  String get photosOptional => 'Photos (optional)';

  @override
  String get sending => 'Sending...';

  @override
  String get submitReport => 'Submit report';

  @override
  String get loadingDevice => 'Loading device...';

  @override
  String get change => 'Change';

  @override
  String get selectDevice => 'Select a device';

  @override
  String get chooseDeviceHint => 'Choose the device that has a problem';

  @override
  String get removePhoto => 'Remove photo';

  @override
  String get searchNameOrCode => 'Search by name or code';

  @override
  String get noDevicesSearch => 'No devices match your search.';

  @override
  String get problemReported => 'Problem reported';

  @override
  String ticketCreated(String number, String device, String code) {
    return 'Ticket $number was created for $device ($code).\nThe biomedical team has been notified.';
  }

  @override
  String get retryFailedPhotos => 'Retry failed photos';

  @override
  String get uploadingKeepOpen =>
      'Uploading photos... please keep this screen open.';

  @override
  String get backToHome => 'Back to Home';

  @override
  String get viewMyTickets => 'View my tickets';

  @override
  String get waiting => 'Waiting';

  @override
  String get uploading => 'Uploading...';

  @override
  String get uploaded => 'Uploaded';

  @override
  String get uploadFailed => 'Upload failed';

  @override
  String photoN(String n) {
    return 'Photo $n';
  }

  @override
  String get deviceNotFound =>
      'This device was not found or is not available to you.';

  @override
  String get deviceStatus => 'Device status';

  @override
  String get otherDepartmentNotice =>
      'This device belongs to another department. Only basic information is shown. You can still report a problem.';

  @override
  String get archivedNotice =>
      'This device is archived. Its history can be read, but new problems cannot be reported.';

  @override
  String get changeStatus => 'Change status';

  @override
  String get manufacturer => 'Manufacturer';

  @override
  String get model => 'Model';

  @override
  String get location => 'Location';

  @override
  String get notSpecified => 'Not specified';

  @override
  String get serialNumber => 'Serial number';

  @override
  String get riskLevel => 'Risk level';

  @override
  String get nextMaintenance => 'Next maintenance';

  @override
  String get warranty => 'Warranty';

  @override
  String untilDate(String date) {
    return 'until $date';
  }

  @override
  String get technicalFile => 'Technical file';

  @override
  String get viewTicketHistory => 'View ticket history';

  @override
  String get askAi => 'Ask AI';

  @override
  String riskSaved(String level) {
    return 'Risk assessment saved: $level.';
  }

  @override
  String get riskCorrected => 'Risk assessment corrected.';

  @override
  String qaSaved(String type, String result) {
    return '$type check saved: $result.';
  }

  @override
  String qaUpdated(String result) {
    return 'QA record updated: $result.';
  }

  @override
  String get history => 'History';

  @override
  String get maintenance => 'Maintenance';

  @override
  String get schedules => 'Schedules';

  @override
  String get risk => 'Risk';

  @override
  String get qa => 'QA';

  @override
  String get documents => 'Documents';

  @override
  String get noHistory => 'No history yet.';

  @override
  String get noMaintenance => 'No maintenance recorded.';

  @override
  String get noSchedules => 'No maintenance schedules.';

  @override
  String get newRiskAssessment => 'New risk assessment';

  @override
  String riskLine(String level) {
    return 'Risk: $level';
  }

  @override
  String get noRisk => 'No risk assessments.';

  @override
  String get newQaCheck => 'New QA check';

  @override
  String get noQa => 'No QA checks.';

  @override
  String get documentAdded => 'Document added.';

  @override
  String get deleteDocumentQuestion => 'Delete this document?';

  @override
  String deleteDocumentBody(String name) {
    return '$name will be removed from the device. This cannot be undone.';
  }

  @override
  String get delete => 'Delete';

  @override
  String get documentDeleted => 'Document deleted.';

  @override
  String get loadDocumentsFailed => 'Unable to load documents.';

  @override
  String get choosePhoto => 'Choose a photo';

  @override
  String get noDocuments => 'No documents.';

  @override
  String get partAdded => 'Part added.';

  @override
  String get recordCorrected => 'Record corrected.';

  @override
  String quantityOf(String name) {
    return 'Quantity of $name';
  }

  @override
  String get save => 'Save';

  @override
  String get quantityChanged =>
      'Quantity changed: the difference was taken from / returned to stock.';

  @override
  String removePartQuestion(String name) {
    return 'Remove $name?';
  }

  @override
  String removePartBody(String qty, String unit) {
    return '$qty $unit will go back to stock. The change is kept in the stock history.';
  }

  @override
  String get remove => 'Remove';

  @override
  String get partRemoved => 'Part removed.';

  @override
  String get workRecord => 'Work record';

  @override
  String get recordNotFound =>
      'This record was not found or is not available to you.';

  @override
  String get loadRecordFailed => 'Unable to load the record.';

  @override
  String typeMaintenance(String type) {
    return '$type maintenance';
  }

  @override
  String get correctRecord => 'Correct the record';

  @override
  String get spareParts => 'Spare parts';

  @override
  String get addPart => 'Add part';

  @override
  String get none => 'None';

  @override
  String get correctPart => 'Correct this part';

  @override
  String get changeQuantity => 'Change quantity';

  @override
  String get removePart => 'Remove part';

  @override
  String get photosAndDocuments => 'Photos and documents';

  @override
  String get whatWasDone => 'What was done';

  @override
  String get performedAt => 'Performed at';

  @override
  String scheduledDateFixed(String date) {
    return '$date\nScheduled work: the date cannot change.';
  }

  @override
  String get saveRecordFailed => 'Unable to save the work record.';

  @override
  String get unableToLoad => 'Unable to load.';

  @override
  String get noMaintenanceTypes =>
      'No maintenance types exist yet. Ask an administrator to add them.';

  @override
  String get archivedNoWork =>
      'This device is archived: work cannot be recorded.';

  @override
  String get partsNotKept => 'Spare parts are not kept: add them again.';

  @override
  String get forTicket => 'for a ticket';

  @override
  String get scheduledMaintenance => 'scheduled maintenance';

  @override
  String get typeOfWork => 'Type of work';

  @override
  String get chooseTypeOfWork => 'Choose the type of work';

  @override
  String get describeWork => 'Describe the work';

  @override
  String get now => 'Now';

  @override
  String get sparePartsUsed => 'Spare parts used';

  @override
  String get saving => 'Saving...';

  @override
  String get saveWorkRecord => 'Save work record';

  @override
  String get workRecorded => 'Work recorded';

  @override
  String workOnDevice(String type, String device) {
    return '$type work on $device';
  }

  @override
  String withParts(String count) {
    return ' with $count part(s)';
  }

  @override
  String get addPhotosOrOpen => 'Add photos or open the record';

  @override
  String get done => 'Done';

  @override
  String overdueSince(String date) {
    return 'Overdue since $date';
  }

  @override
  String dueOn(String date) {
    return 'Due $date';
  }

  @override
  String everyDays(String count) {
    return 'every $count days';
  }

  @override
  String overdueByDays(String count) {
    return 'Overdue by $count day(s)';
  }

  @override
  String get dueToday => 'Due today';

  @override
  String dueInDays(String count) {
    return 'Due in $count day(s)';
  }

  @override
  String nextDue(String date) {
    return 'Next due $date';
  }

  @override
  String lastResult(String type, String result) {
    return '$type - last result $result';
  }

  @override
  String partCount(String count) {
    return '$count part(s)';
  }

  @override
  String get qaChecks => 'QA checks';

  @override
  String noMaintenanceDue(String days) {
    return 'No maintenance due in the next $days days.';
  }

  @override
  String noQaDue(String days) {
    return 'No QA checks due in the next $days days.';
  }

  @override
  String get saveQaFailed => 'Unable to save the QA check.';

  @override
  String get qaResult => 'QA result';

  @override
  String get typeOfCheck => 'Type of check';

  @override
  String get result => 'Result';

  @override
  String get finalResultFixed => 'A final result cannot change.';

  @override
  String get passFailFinal => 'Pass and fail are final.';

  @override
  String get findings => 'Findings';

  @override
  String get nextDueDate => 'Next due date';

  @override
  String get saveRiskFailed => 'Unable to save the risk assessment.';

  @override
  String get correctAssessment => 'Correct the assessment';

  @override
  String get notes => 'Notes';

  @override
  String get newChat => 'New chat';

  @override
  String get aiUnavailable => 'The assistant is unavailable right now';

  @override
  String get aiDataAccessOffTitle => 'No access to hospital records';

  @override
  String get aiDataAccessOff =>
      'The assistant has no access to live hospital records, so it cannot answer this. It can still help with general questions and manuals.';

  @override
  String aboutDevice(String name, String code) {
    return 'About: $name ($code)';
  }

  @override
  String get you => 'You';

  @override
  String get assistant => 'Assistant';

  @override
  String get assistantTyping => 'Assistant is typing';

  @override
  String get thinking => 'Thinking...';

  @override
  String get askQuestion => 'Ask a question...';

  @override
  String get send => 'Send';

  @override
  String get aiSafetyNotice =>
      'Informational only. I can\'t replace biomedical engineers or technicians. In an emergency, follow your hospital\'s procedures.';

  @override
  String get aiDisclaimer =>
      'Informational only. Not a replacement for biomedical engineers.';

  @override
  String get aiQDeviceStatus => 'What is the status of this device?';

  @override
  String get aiQLastService => 'When was this device last serviced?';

  @override
  String get aiQReport => 'How can I report a problem?';

  @override
  String get aiQStops => 'What should I do if the device stops working?';

  @override
  String get aiQDev001 => 'What is the status of DEV-001?';

  @override
  String get aiQMyTickets => 'What is the status of my tickets?';

  @override
  String get aiWelcomeDevice =>
      'Hi! Ask me about this device: its status, service history, or what to do if something goes wrong.';

  @override
  String get aiWelcome =>
      'Hi! I\'m the IMedora assistant. I can answer simple questions about devices, tickets and how to use this app.';

  @override
  String aiWait(String message, String seconds) {
    return '$message You can ask again in $seconds s.';
  }

  @override
  String get aiNoticeVerified => 'Verified against IMedora records';

  @override
  String get aiNoticeDocumentsReview =>
      'This answer has not been verified. Check the document before relying on it';

  @override
  String get aiSources => 'Sources';

  @override
  String get aiDetails => 'Details';

  @override
  String get aiNoticeReview =>
      'This answer has not been verified. Check the record before relying on it';

  @override
  String get aiNoticeNoData => 'The needed data is not available in IMedora.';

  @override
  String get aiNoticeGeneral =>
      'General information, not from the hospital\'s records';

  @override
  String get aiNoticeBlocked =>
      'Answer withheld: the automatic check could not confirm it. Ask again, or check the manual or a colleague.';

  @override
  String get aiNoticeDocuments => 'From the reference documents';

  @override
  String get msgDepartmentRequired =>
      'An administrator must assign you to a department before you can access devices.';
}
