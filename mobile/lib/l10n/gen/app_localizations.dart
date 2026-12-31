import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_ar.dart';
import 'app_localizations_en.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'gen/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
    : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations)!;
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
        delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[
    Locale('ar'),
    Locale('en'),
  ];

  /// No description provided for @appName.
  ///
  /// In en, this message translates to:
  /// **'IMedora'**
  String get appName;

  /// No description provided for @email.
  ///
  /// In en, this message translates to:
  /// **'Email'**
  String get email;

  /// No description provided for @password.
  ///
  /// In en, this message translates to:
  /// **'Password'**
  String get password;

  /// No description provided for @showPassword.
  ///
  /// In en, this message translates to:
  /// **'Show password'**
  String get showPassword;

  /// No description provided for @hidePassword.
  ///
  /// In en, this message translates to:
  /// **'Hide password'**
  String get hidePassword;

  /// No description provided for @tryAgain.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get tryAgain;

  /// No description provided for @cancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get cancel;

  /// No description provided for @loginSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Sign in to report and track device issues'**
  String get loginSubtitle;

  /// No description provided for @enterEmail.
  ///
  /// In en, this message translates to:
  /// **'Please enter your email'**
  String get enterEmail;

  /// No description provided for @enterPassword.
  ///
  /// In en, this message translates to:
  /// **'Please enter your password'**
  String get enterPassword;

  /// No description provided for @forgotPassword.
  ///
  /// In en, this message translates to:
  /// **'Forgot password?'**
  String get forgotPassword;

  /// No description provided for @signIn.
  ///
  /// In en, this message translates to:
  /// **'Sign in'**
  String get signIn;

  /// No description provided for @demoAccounts.
  ///
  /// In en, this message translates to:
  /// **'Demo mode (password Demo123!)\ndemo@imedora.local - hospital staff\ntech@imedora.local - technician\nengineer@imedora.local - biomedical engineer\nadmin@imedora.local - administrator'**
  String get demoAccounts;

  /// No description provided for @resetPassword.
  ///
  /// In en, this message translates to:
  /// **'Reset password'**
  String get resetPassword;

  /// No description provided for @backToSignIn.
  ///
  /// In en, this message translates to:
  /// **'Back to sign in'**
  String get backToSignIn;

  /// No description provided for @resetIntro.
  ///
  /// In en, this message translates to:
  /// **'Enter your email and we will ask your administrator to reset your password.'**
  String get resetIntro;

  /// No description provided for @enterValidEmail.
  ///
  /// In en, this message translates to:
  /// **'Enter a valid email'**
  String get enterValidEmail;

  /// No description provided for @requestReset.
  ///
  /// In en, this message translates to:
  /// **'Request reset'**
  String get requestReset;

  /// No description provided for @changePassword.
  ///
  /// In en, this message translates to:
  /// **'Change password'**
  String get changePassword;

  /// No description provided for @changePasswordFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to change the password. Please try again.'**
  String get changePasswordFailed;

  /// No description provided for @changePasswordIntro.
  ///
  /// In en, this message translates to:
  /// **'After the change you will be signed out on every device and must sign in again with the new password.'**
  String get changePasswordIntro;

  /// No description provided for @currentPassword.
  ///
  /// In en, this message translates to:
  /// **'Current password'**
  String get currentPassword;

  /// No description provided for @enterCurrentPassword.
  ///
  /// In en, this message translates to:
  /// **'Enter your current password'**
  String get enterCurrentPassword;

  /// No description provided for @newPassword.
  ///
  /// In en, this message translates to:
  /// **'New password'**
  String get newPassword;

  /// No description provided for @passwordLengthHint.
  ///
  /// In en, this message translates to:
  /// **'{min} to {max} characters'**
  String passwordLengthHint(String min, String max);

  /// No description provided for @atLeastChars.
  ///
  /// In en, this message translates to:
  /// **'At least {min} characters'**
  String atLeastChars(String min);

  /// No description provided for @atMostChars.
  ///
  /// In en, this message translates to:
  /// **'At most {max} characters'**
  String atMostChars(String max);

  /// No description provided for @mustDiffer.
  ///
  /// In en, this message translates to:
  /// **'Must be different from the current password'**
  String get mustDiffer;

  /// No description provided for @repeatPassword.
  ///
  /// In en, this message translates to:
  /// **'Repeat the new password'**
  String get repeatPassword;

  /// No description provided for @passwordsDontMatch.
  ///
  /// In en, this message translates to:
  /// **'The passwords do not match'**
  String get passwordsDontMatch;

  /// No description provided for @showPasswords.
  ///
  /// In en, this message translates to:
  /// **'Show passwords'**
  String get showPasswords;

  /// No description provided for @changing.
  ///
  /// In en, this message translates to:
  /// **'Changing...'**
  String get changing;

  /// No description provided for @notificationSettings.
  ///
  /// In en, this message translates to:
  /// **'Notification settings'**
  String get notificationSettings;

  /// No description provided for @ticketUpdates.
  ///
  /// In en, this message translates to:
  /// **'Ticket updates'**
  String get ticketUpdates;

  /// No description provided for @ticketUpdatesHint.
  ///
  /// In en, this message translates to:
  /// **'When your tickets are received, assigned, updated or resolved.'**
  String get ticketUpdatesHint;

  /// No description provided for @deviceAlerts.
  ///
  /// In en, this message translates to:
  /// **'Device alerts'**
  String get deviceAlerts;

  /// No description provided for @deviceAlertsHint.
  ///
  /// In en, this message translates to:
  /// **'Important notices about devices in your department.'**
  String get deviceAlertsHint;

  /// No description provided for @notificationSettingsNote.
  ///
  /// In en, this message translates to:
  /// **'Saved on this device. They will control push alerts once the app is connected to the hospital server.'**
  String get notificationSettingsNote;

  /// No description provided for @logOutQuestion.
  ///
  /// In en, this message translates to:
  /// **'Log out?'**
  String get logOutQuestion;

  /// No description provided for @logOut.
  ///
  /// In en, this message translates to:
  /// **'Log out'**
  String get logOut;

  /// No description provided for @profile.
  ///
  /// In en, this message translates to:
  /// **'Profile'**
  String get profile;

  /// No description provided for @hospital.
  ///
  /// In en, this message translates to:
  /// **'Hospital'**
  String get hospital;

  /// No description provided for @department.
  ///
  /// In en, this message translates to:
  /// **'Department'**
  String get department;

  /// No description provided for @appearance.
  ///
  /// In en, this message translates to:
  /// **'Appearance'**
  String get appearance;

  /// No description provided for @themeSystem.
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get themeSystem;

  /// No description provided for @themeLight.
  ///
  /// In en, this message translates to:
  /// **'Light'**
  String get themeLight;

  /// No description provided for @themeDark.
  ///
  /// In en, this message translates to:
  /// **'Dark'**
  String get themeDark;

  /// No description provided for @language.
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get language;

  /// No description provided for @languageSystem.
  ///
  /// In en, this message translates to:
  /// **'Phone language'**
  String get languageSystem;

  /// No description provided for @settings.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settings;

  /// No description provided for @appVersion.
  ///
  /// In en, this message translates to:
  /// **'IMedora Mobile v{version}'**
  String appVersion(String version);

  /// No description provided for @demoData.
  ///
  /// In en, this message translates to:
  /// **' (demo data)'**
  String get demoData;

  /// No description provided for @takePhoto.
  ///
  /// In en, this message translates to:
  /// **'Take a photo'**
  String get takePhoto;

  /// No description provided for @chooseFromGallery.
  ///
  /// In en, this message translates to:
  /// **'Choose from gallery'**
  String get chooseFromGallery;

  /// No description provided for @removePicture.
  ///
  /// In en, this message translates to:
  /// **'Remove picture'**
  String get removePicture;

  /// No description provided for @cameraFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not open the camera or gallery.'**
  String get cameraFailed;

  /// No description provided for @pictureRemoved.
  ///
  /// In en, this message translates to:
  /// **'Profile picture removed.'**
  String get pictureRemoved;

  /// No description provided for @pictureUpdated.
  ///
  /// In en, this message translates to:
  /// **'Profile picture updated.'**
  String get pictureUpdated;

  /// No description provided for @somethingWrongShort.
  ///
  /// In en, this message translates to:
  /// **'Something went wrong. Try again.'**
  String get somethingWrongShort;

  /// No description provided for @profilePicture.
  ///
  /// In en, this message translates to:
  /// **'Profile picture'**
  String get profilePicture;

  /// No description provided for @changeProfilePicture.
  ///
  /// In en, this message translates to:
  /// **'Change profile picture'**
  String get changeProfilePicture;

  /// No description provided for @scanDevice.
  ///
  /// In en, this message translates to:
  /// **'Scan device'**
  String get scanDevice;

  /// No description provided for @loadListFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load this list.'**
  String get loadListFailed;

  /// No description provided for @errorTryAgain.
  ///
  /// In en, this message translates to:
  /// **'{message} Try again'**
  String errorTryAgain(String message);

  /// No description provided for @loading.
  ///
  /// In en, this message translates to:
  /// **'Loading...'**
  String get loading;

  /// No description provided for @comingIn.
  ///
  /// In en, this message translates to:
  /// **'Coming in {phase}'**
  String comingIn(String phase);

  /// No description provided for @justNow.
  ///
  /// In en, this message translates to:
  /// **'Just now'**
  String get justNow;

  /// No description provided for @minutesAgo.
  ///
  /// In en, this message translates to:
  /// **'{n} min ago'**
  String minutesAgo(String n);

  /// No description provided for @hoursAgo.
  ///
  /// In en, this message translates to:
  /// **'{n} h ago'**
  String hoursAgo(String n);

  /// No description provided for @daysAgo.
  ///
  /// In en, this message translates to:
  /// **'{n} d ago'**
  String daysAgo(String n);

  /// No description provided for @navHome.
  ///
  /// In en, this message translates to:
  /// **'Home'**
  String get navHome;

  /// No description provided for @navScan.
  ///
  /// In en, this message translates to:
  /// **'Scan'**
  String get navScan;

  /// No description provided for @navTickets.
  ///
  /// In en, this message translates to:
  /// **'Tickets'**
  String get navTickets;

  /// No description provided for @navDevices.
  ///
  /// In en, this message translates to:
  /// **'Devices'**
  String get navDevices;

  /// No description provided for @navAi.
  ///
  /// In en, this message translates to:
  /// **'AI'**
  String get navAi;

  /// No description provided for @navProfile.
  ///
  /// In en, this message translates to:
  /// **'Profile'**
  String get navProfile;

  /// No description provided for @roleAdmin.
  ///
  /// In en, this message translates to:
  /// **'Administrator'**
  String get roleAdmin;

  /// No description provided for @roleEngineer.
  ///
  /// In en, this message translates to:
  /// **'Biomedical Engineer'**
  String get roleEngineer;

  /// No description provided for @roleTechnician.
  ///
  /// In en, this message translates to:
  /// **'Technician'**
  String get roleTechnician;

  /// No description provided for @roleStaff.
  ///
  /// In en, this message translates to:
  /// **'Hospital staff'**
  String get roleStaff;

  /// No description provided for @statusOpen.
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get statusOpen;

  /// No description provided for @statusAssigned.
  ///
  /// In en, this message translates to:
  /// **'Assigned'**
  String get statusAssigned;

  /// No description provided for @statusInProgress.
  ///
  /// In en, this message translates to:
  /// **'In Progress'**
  String get statusInProgress;

  /// No description provided for @statusWaitingForParts.
  ///
  /// In en, this message translates to:
  /// **'Waiting for Parts'**
  String get statusWaitingForParts;

  /// No description provided for @statusResolved.
  ///
  /// In en, this message translates to:
  /// **'Resolved'**
  String get statusResolved;

  /// No description provided for @statusClosed.
  ///
  /// In en, this message translates to:
  /// **'Closed'**
  String get statusClosed;

  /// No description provided for @statusCancelled.
  ///
  /// In en, this message translates to:
  /// **'Cancelled'**
  String get statusCancelled;

  /// No description provided for @levelLow.
  ///
  /// In en, this message translates to:
  /// **'Low'**
  String get levelLow;

  /// No description provided for @levelMedium.
  ///
  /// In en, this message translates to:
  /// **'Medium'**
  String get levelMedium;

  /// No description provided for @levelHigh.
  ///
  /// In en, this message translates to:
  /// **'High'**
  String get levelHigh;

  /// No description provided for @levelCritical.
  ///
  /// In en, this message translates to:
  /// **'Critical'**
  String get levelCritical;

  /// No description provided for @categoryNotWorking.
  ///
  /// In en, this message translates to:
  /// **'Device not working'**
  String get categoryNotWorking;

  /// No description provided for @categoryAbnormalReading.
  ///
  /// In en, this message translates to:
  /// **'Abnormal reading'**
  String get categoryAbnormalReading;

  /// No description provided for @categoryPhysicalDamage.
  ///
  /// In en, this message translates to:
  /// **'Physical damage'**
  String get categoryPhysicalDamage;

  /// No description provided for @categoryAlarm.
  ///
  /// In en, this message translates to:
  /// **'Alarm/problem'**
  String get categoryAlarm;

  /// No description provided for @categoryPowerIssue.
  ///
  /// In en, this message translates to:
  /// **'Power issue'**
  String get categoryPowerIssue;

  /// No description provided for @categoryOther.
  ///
  /// In en, this message translates to:
  /// **'Other'**
  String get categoryOther;

  /// No description provided for @deviceOperational.
  ///
  /// In en, this message translates to:
  /// **'Operational'**
  String get deviceOperational;

  /// No description provided for @deviceUnderMaintenance.
  ///
  /// In en, this message translates to:
  /// **'Under maintenance'**
  String get deviceUnderMaintenance;

  /// No description provided for @deviceOutOfService.
  ///
  /// In en, this message translates to:
  /// **'Out of service'**
  String get deviceOutOfService;

  /// No description provided for @deviceDecommissioned.
  ///
  /// In en, this message translates to:
  /// **'Decommissioned'**
  String get deviceDecommissioned;

  /// No description provided for @warrantyActive.
  ///
  /// In en, this message translates to:
  /// **'Under warranty'**
  String get warrantyActive;

  /// No description provided for @warrantyExpiringSoon.
  ///
  /// In en, this message translates to:
  /// **'Expires soon'**
  String get warrantyExpiringSoon;

  /// No description provided for @warrantyExpired.
  ///
  /// In en, this message translates to:
  /// **'Expired'**
  String get warrantyExpired;

  /// No description provided for @warrantyUnknown.
  ///
  /// In en, this message translates to:
  /// **'Unknown'**
  String get warrantyUnknown;

  /// No description provided for @qaInspection.
  ///
  /// In en, this message translates to:
  /// **'Inspection'**
  String get qaInspection;

  /// No description provided for @qaCalibration.
  ///
  /// In en, this message translates to:
  /// **'Calibration'**
  String get qaCalibration;

  /// No description provided for @qaCompliance.
  ///
  /// In en, this message translates to:
  /// **'Compliance'**
  String get qaCompliance;

  /// No description provided for @qaPending.
  ///
  /// In en, this message translates to:
  /// **'Pending'**
  String get qaPending;

  /// No description provided for @qaPass.
  ///
  /// In en, this message translates to:
  /// **'Pass'**
  String get qaPass;

  /// No description provided for @qaFail.
  ///
  /// In en, this message translates to:
  /// **'Fail'**
  String get qaFail;

  /// No description provided for @maintenancePreventive.
  ///
  /// In en, this message translates to:
  /// **'Preventive'**
  String get maintenancePreventive;

  /// No description provided for @maintenanceCorrective.
  ///
  /// In en, this message translates to:
  /// **'Corrective'**
  String get maintenanceCorrective;

  /// No description provided for @criticalityBadge.
  ///
  /// In en, this message translates to:
  /// **'{level} criticality'**
  String criticalityBadge(String level);

  /// No description provided for @priorityBadge.
  ///
  /// In en, this message translates to:
  /// **'{level} priority'**
  String priorityBadge(String level);

  /// No description provided for @msgSessionEnded.
  ///
  /// In en, this message translates to:
  /// **'Your session has ended. Please sign in again.'**
  String get msgSessionEnded;

  /// No description provided for @msgNoServer.
  ///
  /// In en, this message translates to:
  /// **'Unable to reach the server.'**
  String get msgNoServer;

  /// No description provided for @msgNotFound.
  ///
  /// In en, this message translates to:
  /// **'Not found.'**
  String get msgNotFound;

  /// No description provided for @msgNotAvailable.
  ///
  /// In en, this message translates to:
  /// **'Not found or not available to you.'**
  String get msgNotAvailable;

  /// No description provided for @msgUploadTimeout.
  ///
  /// In en, this message translates to:
  /// **'The upload took too long. Please try again.'**
  String get msgUploadTimeout;

  /// No description provided for @msgFileUnreadable.
  ///
  /// In en, this message translates to:
  /// **'The file could not be read from this device.'**
  String get msgFileUnreadable;

  /// No description provided for @msgServerTimeout.
  ///
  /// In en, this message translates to:
  /// **'The server took too long to answer.'**
  String get msgServerTimeout;

  /// No description provided for @msgTlsFailed.
  ///
  /// In en, this message translates to:
  /// **'Secure connection to the server failed.'**
  String get msgTlsFailed;

  /// No description provided for @msgBadAnswer.
  ///
  /// In en, this message translates to:
  /// **'The server sent an unexpected answer.'**
  String get msgBadAnswer;

  /// No description provided for @msgBadRequest.
  ///
  /// In en, this message translates to:
  /// **'The request could not be completed.'**
  String get msgBadRequest;

  /// No description provided for @msgForbidden.
  ///
  /// In en, this message translates to:
  /// **'You are not allowed to do this.'**
  String get msgForbidden;

  /// No description provided for @msgConflict.
  ///
  /// In en, this message translates to:
  /// **'This item was changed by someone else. Please reload.'**
  String get msgConflict;

  /// No description provided for @msgFileTooLarge.
  ///
  /// In en, this message translates to:
  /// **'The file is too large.'**
  String get msgFileTooLarge;

  /// No description provided for @msgFileType.
  ///
  /// In en, this message translates to:
  /// **'This file type is not supported.'**
  String get msgFileType;

  /// No description provided for @msgCheckFields.
  ///
  /// In en, this message translates to:
  /// **'Please check the highlighted fields.'**
  String get msgCheckFields;

  /// No description provided for @msgTooMany.
  ///
  /// In en, this message translates to:
  /// **'Too many requests. Please wait a moment.'**
  String get msgTooMany;

  /// No description provided for @msgUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The service is temporarily unavailable.'**
  String get msgUnavailable;

  /// No description provided for @msgGeneric.
  ///
  /// In en, this message translates to:
  /// **'Something went wrong. Please try again.'**
  String get msgGeneric;

  /// No description provided for @msgPasswordChanged.
  ///
  /// In en, this message translates to:
  /// **'Your password was changed. Please sign in again.'**
  String get msgPasswordChanged;

  /// No description provided for @msgLoadTickets.
  ///
  /// In en, this message translates to:
  /// **'Unable to load tickets.'**
  String get msgLoadTickets;

  /// No description provided for @msgLoadNotifications.
  ///
  /// In en, this message translates to:
  /// **'Unable to load notifications.'**
  String get msgLoadNotifications;

  /// No description provided for @goodMorning.
  ///
  /// In en, this message translates to:
  /// **'Good morning'**
  String get goodMorning;

  /// No description provided for @goodAfternoon.
  ///
  /// In en, this message translates to:
  /// **'Good afternoon'**
  String get goodAfternoon;

  /// No description provided for @goodEvening.
  ///
  /// In en, this message translates to:
  /// **'Good evening'**
  String get goodEvening;

  /// No description provided for @browseDevices.
  ///
  /// In en, this message translates to:
  /// **'Browse devices'**
  String get browseDevices;

  /// No description provided for @quickActions.
  ///
  /// In en, this message translates to:
  /// **'Quick actions'**
  String get quickActions;

  /// No description provided for @reportProblem.
  ///
  /// In en, this message translates to:
  /// **'Report problem'**
  String get reportProblem;

  /// No description provided for @dueWork.
  ///
  /// In en, this message translates to:
  /// **'Due work'**
  String get dueWork;

  /// No description provided for @ticketQueue.
  ///
  /// In en, this message translates to:
  /// **'Ticket queue'**
  String get ticketQueue;

  /// No description provided for @myTickets.
  ///
  /// In en, this message translates to:
  /// **'My tickets'**
  String get myTickets;

  /// No description provided for @aiAssistant.
  ///
  /// In en, this message translates to:
  /// **'AI Assistant'**
  String get aiAssistant;

  /// No description provided for @needsTriage.
  ///
  /// In en, this message translates to:
  /// **'Needs triage'**
  String get needsTriage;

  /// No description provided for @triage.
  ///
  /// In en, this message translates to:
  /// **'Triage'**
  String get triage;

  /// No description provided for @noTriage.
  ///
  /// In en, this message translates to:
  /// **'No open ticket waits for an assignee.'**
  String get noTriage;

  /// No description provided for @assignedToMe.
  ///
  /// In en, this message translates to:
  /// **'Assigned to me'**
  String get assignedToMe;

  /// No description provided for @seeAll.
  ///
  /// In en, this message translates to:
  /// **'See all'**
  String get seeAll;

  /// No description provided for @noAssigned.
  ///
  /// In en, this message translates to:
  /// **'No tickets are assigned to you.'**
  String get noAssigned;

  /// No description provided for @queueEmpty.
  ///
  /// In en, this message translates to:
  /// **'The queue is empty.'**
  String get queueEmpty;

  /// No description provided for @open.
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get open;

  /// No description provided for @ticketsIReported.
  ///
  /// In en, this message translates to:
  /// **'Tickets I reported'**
  String get ticketsIReported;

  /// No description provided for @recentTickets.
  ///
  /// In en, this message translates to:
  /// **'Recent tickets'**
  String get recentTickets;

  /// No description provided for @notifications.
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get notifications;

  /// No description provided for @loadingTickets.
  ///
  /// In en, this message translates to:
  /// **'Loading tickets...'**
  String get loadingTickets;

  /// No description provided for @noTicketsYet.
  ///
  /// In en, this message translates to:
  /// **'No tickets yet. Problems you report will appear here.'**
  String get noTicketsYet;

  /// No description provided for @notificationsUnread.
  ///
  /// In en, this message translates to:
  /// **'Notifications, {count} unread'**
  String notificationsUnread(String count);

  /// No description provided for @loadingNotifications.
  ///
  /// In en, this message translates to:
  /// **'Loading notifications...'**
  String get loadingNotifications;

  /// No description provided for @retry.
  ///
  /// In en, this message translates to:
  /// **'Retry'**
  String get retry;

  /// No description provided for @inTotal.
  ///
  /// In en, this message translates to:
  /// **'{count} in total'**
  String inTotal(String count);

  /// No description provided for @loadDueWorkFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load due work.'**
  String get loadDueWorkFailed;

  /// No description provided for @overdueMaintenance.
  ///
  /// In en, this message translates to:
  /// **'Overdue\nmaintenance'**
  String get overdueMaintenance;

  /// No description provided for @maintenanceDue30.
  ///
  /// In en, this message translates to:
  /// **'Maintenance\ndue (30 d)'**
  String get maintenanceDue30;

  /// No description provided for @qaDue30.
  ///
  /// In en, this message translates to:
  /// **'QA checks\ndue (30 d)'**
  String get qaDue30;

  /// No description provided for @tickets.
  ///
  /// In en, this message translates to:
  /// **'Tickets'**
  String get tickets;

  /// No description provided for @queue.
  ///
  /// In en, this message translates to:
  /// **'Queue'**
  String get queue;

  /// No description provided for @reported.
  ///
  /// In en, this message translates to:
  /// **'Reported'**
  String get reported;

  /// No description provided for @noAssignedTakeOne.
  ///
  /// In en, this message translates to:
  /// **'No tickets are assigned to you.\nTake one from the queue.'**
  String get noAssignedTakeOne;

  /// No description provided for @queueEmptyLong.
  ///
  /// In en, this message translates to:
  /// **'The queue is empty: no open or assigned tickets.'**
  String get queueEmptyLong;

  /// No description provided for @searchTickets.
  ///
  /// In en, this message translates to:
  /// **'Search description or device'**
  String get searchTickets;

  /// No description provided for @noTicketMatches.
  ///
  /// In en, this message translates to:
  /// **'No ticket matches these filters.'**
  String get noTicketMatches;

  /// No description provided for @noTicketsFound.
  ///
  /// In en, this message translates to:
  /// **'No tickets found.\nProblems you report will appear here.'**
  String get noTicketsFound;

  /// No description provided for @ticketHistory.
  ///
  /// In en, this message translates to:
  /// **'Ticket history'**
  String get ticketHistory;

  /// No description provided for @noTicketsForDevice.
  ///
  /// In en, this message translates to:
  /// **'No tickets for this device.'**
  String get noTicketsForDevice;

  /// No description provided for @assignTo.
  ///
  /// In en, this message translates to:
  /// **'Assign to'**
  String get assignTo;

  /// No description provided for @close.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get close;

  /// No description provided for @searchStaff.
  ///
  /// In en, this message translates to:
  /// **'Search name or e-mail'**
  String get searchStaff;

  /// No description provided for @loadStaffFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load staff.'**
  String get loadStaffFailed;

  /// No description provided for @noStaffMatches.
  ///
  /// In en, this message translates to:
  /// **'No technician or engineer matches.'**
  String get noStaffMatches;

  /// No description provided for @alreadyAssigned.
  ///
  /// In en, this message translates to:
  /// **'{role} - already assigned'**
  String alreadyAssigned(String role);

  /// No description provided for @openAssignments.
  ///
  /// In en, this message translates to:
  /// **'{role} - {count} open tickets'**
  String openAssignments(String role, String count);

  /// No description provided for @markAllRead.
  ///
  /// In en, this message translates to:
  /// **'Mark all read'**
  String get markAllRead;

  /// No description provided for @noNotifications.
  ///
  /// In en, this message translates to:
  /// **'No notifications yet.'**
  String get noNotifications;

  /// No description provided for @loadMore.
  ///
  /// In en, this message translates to:
  /// **'Load more'**
  String get loadMore;

  /// No description provided for @unread.
  ///
  /// In en, this message translates to:
  /// **'Unread'**
  String get unread;

  /// No description provided for @loadDevicesFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load devices.'**
  String get loadDevicesFailed;

  /// No description provided for @searchDevices.
  ///
  /// In en, this message translates to:
  /// **'Search name, code, serial or department'**
  String get searchDevices;

  /// No description provided for @loadingDevices.
  ///
  /// In en, this message translates to:
  /// **'Loading devices...'**
  String get loadingDevices;

  /// No description provided for @noDevices.
  ///
  /// In en, this message translates to:
  /// **'No devices are available to you.'**
  String get noDevices;

  /// No description provided for @noDevicesMatch.
  ///
  /// In en, this message translates to:
  /// **'No devices match \"{query}\".'**
  String noDevicesMatch(String query);

  /// No description provided for @archived.
  ///
  /// In en, this message translates to:
  /// **'Archived'**
  String get archived;

  /// No description provided for @loadDeviceFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load device information.'**
  String get loadDeviceFailed;

  /// No description provided for @flashlight.
  ///
  /// In en, this message translates to:
  /// **'Flashlight'**
  String get flashlight;

  /// No description provided for @pointCamera.
  ///
  /// In en, this message translates to:
  /// **'Point the camera at the device QR code'**
  String get pointCamera;

  /// No description provided for @cameraDenied.
  ///
  /// In en, this message translates to:
  /// **'The camera is not allowed. Allow it in the phone settings, or type the code below.'**
  String get cameraDenied;

  /// No description provided for @cameraUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The camera cannot be used. Type the code below.'**
  String get cameraUnavailable;

  /// No description provided for @lookingUpDevice.
  ///
  /// In en, this message translates to:
  /// **'Looking up device...'**
  String get lookingUpDevice;

  /// No description provided for @orEnterCode.
  ///
  /// In en, this message translates to:
  /// **'Or enter the device code'**
  String get orEnterCode;

  /// No description provided for @deviceCodeExample.
  ///
  /// In en, this message translates to:
  /// **'e.g. IMEDORA-DEV-001'**
  String get deviceCodeExample;

  /// No description provided for @findDevice.
  ///
  /// In en, this message translates to:
  /// **'Find device'**
  String get findDevice;

  /// No description provided for @quantityUnit.
  ///
  /// In en, this message translates to:
  /// **'Quantity ({unit})'**
  String quantityUnit(String unit);

  /// No description provided for @inStock.
  ///
  /// In en, this message translates to:
  /// **'{count} in stock'**
  String inStock(String count);

  /// No description provided for @back.
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get back;

  /// No description provided for @add.
  ///
  /// In en, this message translates to:
  /// **'Add'**
  String get add;

  /// No description provided for @searchParts.
  ///
  /// In en, this message translates to:
  /// **'Search part name or number'**
  String get searchParts;

  /// No description provided for @noParts.
  ///
  /// In en, this message translates to:
  /// **'No stocked parts found at this hospital.'**
  String get noParts;

  /// No description provided for @partStockLine.
  ///
  /// In en, this message translates to:
  /// **'{number} - {count} {unit} in stock'**
  String partStockLine(String number, String count, String unit);

  /// No description provided for @lowStock.
  ///
  /// In en, this message translates to:
  /// **' (low)'**
  String get lowStock;

  /// No description provided for @recordWork.
  ///
  /// In en, this message translates to:
  /// **'Record work'**
  String get recordWork;

  /// No description provided for @cancelTicketQuestion.
  ///
  /// In en, this message translates to:
  /// **'Cancel this ticket?'**
  String get cancelTicketQuestion;

  /// No description provided for @cancelTicketBody.
  ///
  /// In en, this message translates to:
  /// **'{number} will be closed as cancelled. This cannot be undone.'**
  String cancelTicketBody(String number);

  /// No description provided for @cancelTicket.
  ///
  /// In en, this message translates to:
  /// **'Cancel ticket'**
  String get cancelTicket;

  /// No description provided for @ticketCancelled.
  ///
  /// In en, this message translates to:
  /// **'Ticket cancelled.'**
  String get ticketCancelled;

  /// No description provided for @youTook.
  ///
  /// In en, this message translates to:
  /// **'You took {number}.'**
  String youTook(String number);

  /// No description provided for @leaveTicketQuestion.
  ///
  /// In en, this message translates to:
  /// **'Leave this ticket?'**
  String get leaveTicketQuestion;

  /// No description provided for @leaveTicketBody.
  ///
  /// In en, this message translates to:
  /// **'You will no longer be assigned to {number}.'**
  String leaveTicketBody(String number);

  /// No description provided for @leave.
  ///
  /// In en, this message translates to:
  /// **'Leave'**
  String get leave;

  /// No description provided for @youLeft.
  ///
  /// In en, this message translates to:
  /// **'You left {number}.'**
  String youLeft(String number);

  /// No description provided for @personAssigned.
  ///
  /// In en, this message translates to:
  /// **'{name} assigned to {number}.'**
  String personAssigned(String name, String number);

  /// No description provided for @removeFromTicket.
  ///
  /// In en, this message translates to:
  /// **'Remove from the ticket'**
  String get removeFromTicket;

  /// No description provided for @unassignQuestion.
  ///
  /// In en, this message translates to:
  /// **'Unassign {name}?'**
  String unassignQuestion(String name);

  /// No description provided for @unassignBody.
  ///
  /// In en, this message translates to:
  /// **'{name} will no longer be assigned to {number}.'**
  String unassignBody(String name, String number);

  /// No description provided for @unassign.
  ///
  /// In en, this message translates to:
  /// **'Unassign'**
  String get unassign;

  /// No description provided for @personUnassigned.
  ///
  /// In en, this message translates to:
  /// **'{name} unassigned.'**
  String personUnassigned(String name);

  /// No description provided for @priority.
  ///
  /// In en, this message translates to:
  /// **'Priority'**
  String get priority;

  /// No description provided for @priorityChanged.
  ///
  /// In en, this message translates to:
  /// **'Priority changed to {value}.'**
  String priorityChanged(String value);

  /// No description provided for @closeTicketQuestion.
  ///
  /// In en, this message translates to:
  /// **'Close this ticket?'**
  String get closeTicketQuestion;

  /// No description provided for @closeTicketBody.
  ///
  /// In en, this message translates to:
  /// **'{number} will be closed. Closed tickets cannot change.'**
  String closeTicketBody(String number);

  /// No description provided for @reopenQuestion.
  ///
  /// In en, this message translates to:
  /// **'Reopen this ticket?'**
  String get reopenQuestion;

  /// No description provided for @reopenBody.
  ///
  /// In en, this message translates to:
  /// **'{number} goes back to In progress for its assignees.'**
  String reopenBody(String number);

  /// No description provided for @reopen.
  ///
  /// In en, this message translates to:
  /// **'Reopen'**
  String get reopen;

  /// No description provided for @statusChanged.
  ///
  /// In en, this message translates to:
  /// **'Status changed to {value}.'**
  String statusChanged(String value);

  /// No description provided for @recordWorkFirst.
  ///
  /// In en, this message translates to:
  /// **'Record the work first'**
  String get recordWorkFirst;

  /// No description provided for @recordWorkFirstBody.
  ///
  /// In en, this message translates to:
  /// **'A ticket can be resolved only after the maintenance work is recorded on it.'**
  String get recordWorkFirstBody;

  /// No description provided for @resolveQuestion.
  ///
  /// In en, this message translates to:
  /// **'Resolve this ticket?'**
  String get resolveQuestion;

  /// No description provided for @resolveBody.
  ///
  /// In en, this message translates to:
  /// **'{number} will be marked as resolved.'**
  String resolveBody(String number);

  /// No description provided for @resolve.
  ///
  /// In en, this message translates to:
  /// **'Resolve'**
  String get resolve;

  /// No description provided for @photoAdded.
  ///
  /// In en, this message translates to:
  /// **'Photo added.'**
  String get photoAdded;

  /// No description provided for @ticket.
  ///
  /// In en, this message translates to:
  /// **'Ticket'**
  String get ticket;

  /// No description provided for @loadingTicket.
  ///
  /// In en, this message translates to:
  /// **'Loading ticket...'**
  String get loadingTicket;

  /// No description provided for @ticketNotFound.
  ///
  /// In en, this message translates to:
  /// **'This ticket was not found or is not available to you.'**
  String get ticketNotFound;

  /// No description provided for @loadTicketFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load ticket.'**
  String get loadTicketFailed;

  /// No description provided for @takeTicket.
  ///
  /// In en, this message translates to:
  /// **'Take ticket'**
  String get takeTicket;

  /// No description provided for @startWork.
  ///
  /// In en, this message translates to:
  /// **'Start work'**
  String get startWork;

  /// No description provided for @resumeWork.
  ///
  /// In en, this message translates to:
  /// **'Resume work'**
  String get resumeWork;

  /// No description provided for @waitingForParts.
  ///
  /// In en, this message translates to:
  /// **'Waiting for parts'**
  String get waitingForParts;

  /// No description provided for @addPhoto.
  ///
  /// In en, this message translates to:
  /// **'Add photo'**
  String get addPhoto;

  /// No description provided for @closeTicket.
  ///
  /// In en, this message translates to:
  /// **'Close ticket'**
  String get closeTicket;

  /// No description provided for @assignStaff.
  ///
  /// In en, this message translates to:
  /// **'Assign staff'**
  String get assignStaff;

  /// No description provided for @leaveTicket.
  ///
  /// In en, this message translates to:
  /// **'Leave ticket'**
  String get leaveTicket;

  /// No description provided for @workRecords.
  ///
  /// In en, this message translates to:
  /// **'Work records'**
  String get workRecords;

  /// No description provided for @loadRecordsFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load records.'**
  String get loadRecordsFailed;

  /// No description provided for @noWorkYet.
  ///
  /// In en, this message translates to:
  /// **'No work recorded yet.'**
  String get noWorkYet;

  /// No description provided for @partsCount.
  ///
  /// In en, this message translates to:
  /// **' - {count} part(s)'**
  String partsCount(String count);

  /// No description provided for @reportedAt.
  ///
  /// In en, this message translates to:
  /// **'Reported {date}'**
  String reportedAt(String date);

  /// No description provided for @resolvedAt.
  ///
  /// In en, this message translates to:
  /// **'Resolved {date}'**
  String resolvedAt(String date);

  /// No description provided for @reportedBy.
  ///
  /// In en, this message translates to:
  /// **'Reported by {name}'**
  String reportedBy(String name);

  /// No description provided for @assignedToNames.
  ///
  /// In en, this message translates to:
  /// **'Assigned to {names}'**
  String assignedToNames(String names);

  /// No description provided for @deviceCodeLine.
  ///
  /// In en, this message translates to:
  /// **'Device code: {code}'**
  String deviceCodeLine(String code);

  /// No description provided for @problem.
  ///
  /// In en, this message translates to:
  /// **'Problem'**
  String get problem;

  /// No description provided for @attachments.
  ///
  /// In en, this message translates to:
  /// **'Attachments'**
  String get attachments;

  /// No description provided for @timelineCreated.
  ///
  /// In en, this message translates to:
  /// **'Ticket created.'**
  String get timelineCreated;

  /// No description provided for @timelineDeleted.
  ///
  /// In en, this message translates to:
  /// **'Ticket deleted.'**
  String get timelineDeleted;

  /// No description provided for @timelineStatus.
  ///
  /// In en, this message translates to:
  /// **'Status changed to {status}.'**
  String timelineStatus(String status);

  /// No description provided for @timelinePriority.
  ///
  /// In en, this message translates to:
  /// **'Priority changed to {to}.'**
  String timelinePriority(String to);

  /// No description provided for @timelinePriorityFrom.
  ///
  /// In en, this message translates to:
  /// **'Priority changed from {from} to {to}.'**
  String timelinePriorityFrom(String from, String to);

  /// No description provided for @timelineAssigned.
  ///
  /// In en, this message translates to:
  /// **'Assigned to {name}.'**
  String timelineAssigned(String name);

  /// No description provided for @timelineUnassigned.
  ///
  /// In en, this message translates to:
  /// **'{name} unassigned.'**
  String timelineUnassigned(String name);

  /// No description provided for @timelineWork.
  ///
  /// In en, this message translates to:
  /// **'Work performed: {description}'**
  String timelineWork(String description);

  /// No description provided for @timelineSomeone.
  ///
  /// In en, this message translates to:
  /// **'a staff member'**
  String get timelineSomeone;

  /// No description provided for @updates.
  ///
  /// In en, this message translates to:
  /// **'Updates'**
  String get updates;

  /// No description provided for @noUpdates.
  ///
  /// In en, this message translates to:
  /// **'No updates yet.'**
  String get noUpdates;

  /// No description provided for @followTicket.
  ///
  /// In en, this message translates to:
  /// **'You can follow this ticket here. The biomedical team will update its status.'**
  String get followTicket;

  /// No description provided for @openPhoto.
  ///
  /// In en, this message translates to:
  /// **'Open photo {name}'**
  String openPhoto(String name);

  /// No description provided for @maxPhotos.
  ///
  /// In en, this message translates to:
  /// **'You can attach up to {count} photos.'**
  String maxPhotos(String count);

  /// No description provided for @cameraFailedReport.
  ///
  /// In en, this message translates to:
  /// **'Unable to open the camera or gallery.'**
  String get cameraFailedReport;

  /// No description provided for @deviceArchived.
  ///
  /// In en, this message translates to:
  /// **'This device is archived. New problems cannot be reported.'**
  String get deviceArchived;

  /// No description provided for @sendReportFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not send your report. Please try again.'**
  String get sendReportFailed;

  /// No description provided for @uploadFailedDot.
  ///
  /// In en, this message translates to:
  /// **'Upload failed.'**
  String get uploadFailedDot;

  /// No description provided for @draftRestored.
  ///
  /// In en, this message translates to:
  /// **'Draft restored'**
  String get draftRestored;

  /// No description provided for @draftRestoredBody.
  ///
  /// In en, this message translates to:
  /// **'Your unsent report was kept on this device.'**
  String get draftRestoredBody;

  /// No description provided for @discard.
  ///
  /// In en, this message translates to:
  /// **'Discard'**
  String get discard;

  /// No description provided for @device.
  ///
  /// In en, this message translates to:
  /// **'Device'**
  String get device;

  /// No description provided for @selectDeviceError.
  ///
  /// In en, this message translates to:
  /// **'Please select the device'**
  String get selectDeviceError;

  /// No description provided for @whatProblem.
  ///
  /// In en, this message translates to:
  /// **'What is the problem?'**
  String get whatProblem;

  /// No description provided for @chooseCategory.
  ///
  /// In en, this message translates to:
  /// **'Please choose a category'**
  String get chooseCategory;

  /// No description provided for @description.
  ///
  /// In en, this message translates to:
  /// **'Description'**
  String get description;

  /// No description provided for @descriptionHint.
  ///
  /// In en, this message translates to:
  /// **'What happened? Mention any alarm or error message.'**
  String get descriptionHint;

  /// No description provided for @descriptionError.
  ///
  /// In en, this message translates to:
  /// **'Please describe the problem (at least 10 characters)'**
  String get descriptionError;

  /// No description provided for @priorityOptional.
  ///
  /// In en, this message translates to:
  /// **'Priority (optional)'**
  String get priorityOptional;

  /// No description provided for @priorityHint.
  ///
  /// In en, this message translates to:
  /// **'Not sure? Leave it empty - the biomedical team will decide.'**
  String get priorityHint;

  /// No description provided for @photosOptional.
  ///
  /// In en, this message translates to:
  /// **'Photos (optional)'**
  String get photosOptional;

  /// No description provided for @sending.
  ///
  /// In en, this message translates to:
  /// **'Sending...'**
  String get sending;

  /// No description provided for @submitReport.
  ///
  /// In en, this message translates to:
  /// **'Submit report'**
  String get submitReport;

  /// No description provided for @loadingDevice.
  ///
  /// In en, this message translates to:
  /// **'Loading device...'**
  String get loadingDevice;

  /// No description provided for @change.
  ///
  /// In en, this message translates to:
  /// **'Change'**
  String get change;

  /// No description provided for @selectDevice.
  ///
  /// In en, this message translates to:
  /// **'Select a device'**
  String get selectDevice;

  /// No description provided for @chooseDeviceHint.
  ///
  /// In en, this message translates to:
  /// **'Choose the device that has a problem'**
  String get chooseDeviceHint;

  /// No description provided for @removePhoto.
  ///
  /// In en, this message translates to:
  /// **'Remove photo'**
  String get removePhoto;

  /// No description provided for @searchNameOrCode.
  ///
  /// In en, this message translates to:
  /// **'Search by name or code'**
  String get searchNameOrCode;

  /// No description provided for @noDevicesSearch.
  ///
  /// In en, this message translates to:
  /// **'No devices match your search.'**
  String get noDevicesSearch;

  /// No description provided for @problemReported.
  ///
  /// In en, this message translates to:
  /// **'Problem reported'**
  String get problemReported;

  /// No description provided for @ticketCreated.
  ///
  /// In en, this message translates to:
  /// **'Ticket {number} was created for {device} ({code}).\nThe biomedical team has been notified.'**
  String ticketCreated(String number, String device, String code);

  /// No description provided for @retryFailedPhotos.
  ///
  /// In en, this message translates to:
  /// **'Retry failed photos'**
  String get retryFailedPhotos;

  /// No description provided for @uploadingKeepOpen.
  ///
  /// In en, this message translates to:
  /// **'Uploading photos... please keep this screen open.'**
  String get uploadingKeepOpen;

  /// No description provided for @backToHome.
  ///
  /// In en, this message translates to:
  /// **'Back to Home'**
  String get backToHome;

  /// No description provided for @viewMyTickets.
  ///
  /// In en, this message translates to:
  /// **'View my tickets'**
  String get viewMyTickets;

  /// No description provided for @waiting.
  ///
  /// In en, this message translates to:
  /// **'Waiting'**
  String get waiting;

  /// No description provided for @uploading.
  ///
  /// In en, this message translates to:
  /// **'Uploading...'**
  String get uploading;

  /// No description provided for @uploaded.
  ///
  /// In en, this message translates to:
  /// **'Uploaded'**
  String get uploaded;

  /// No description provided for @uploadFailed.
  ///
  /// In en, this message translates to:
  /// **'Upload failed'**
  String get uploadFailed;

  /// No description provided for @photoN.
  ///
  /// In en, this message translates to:
  /// **'Photo {n}'**
  String photoN(String n);

  /// No description provided for @deviceNotFound.
  ///
  /// In en, this message translates to:
  /// **'This device was not found or is not available to you.'**
  String get deviceNotFound;

  /// No description provided for @deviceStatus.
  ///
  /// In en, this message translates to:
  /// **'Device status'**
  String get deviceStatus;

  /// No description provided for @otherDepartmentNotice.
  ///
  /// In en, this message translates to:
  /// **'This device belongs to another department. Only basic information is shown. You can still report a problem.'**
  String get otherDepartmentNotice;

  /// No description provided for @archivedNotice.
  ///
  /// In en, this message translates to:
  /// **'This device is archived. Its history can be read, but new problems cannot be reported.'**
  String get archivedNotice;

  /// No description provided for @changeStatus.
  ///
  /// In en, this message translates to:
  /// **'Change status'**
  String get changeStatus;

  /// No description provided for @manufacturer.
  ///
  /// In en, this message translates to:
  /// **'Manufacturer'**
  String get manufacturer;

  /// No description provided for @model.
  ///
  /// In en, this message translates to:
  /// **'Model'**
  String get model;

  /// No description provided for @location.
  ///
  /// In en, this message translates to:
  /// **'Location'**
  String get location;

  /// No description provided for @notSpecified.
  ///
  /// In en, this message translates to:
  /// **'Not specified'**
  String get notSpecified;

  /// No description provided for @serialNumber.
  ///
  /// In en, this message translates to:
  /// **'Serial number'**
  String get serialNumber;

  /// No description provided for @riskLevel.
  ///
  /// In en, this message translates to:
  /// **'Risk level'**
  String get riskLevel;

  /// No description provided for @nextMaintenance.
  ///
  /// In en, this message translates to:
  /// **'Next maintenance'**
  String get nextMaintenance;

  /// No description provided for @warranty.
  ///
  /// In en, this message translates to:
  /// **'Warranty'**
  String get warranty;

  /// No description provided for @untilDate.
  ///
  /// In en, this message translates to:
  /// **'until {date}'**
  String untilDate(String date);

  /// No description provided for @technicalFile.
  ///
  /// In en, this message translates to:
  /// **'Technical file'**
  String get technicalFile;

  /// No description provided for @viewTicketHistory.
  ///
  /// In en, this message translates to:
  /// **'View ticket history'**
  String get viewTicketHistory;

  /// No description provided for @askAi.
  ///
  /// In en, this message translates to:
  /// **'Ask AI'**
  String get askAi;

  /// No description provided for @riskSaved.
  ///
  /// In en, this message translates to:
  /// **'Risk assessment saved: {level}.'**
  String riskSaved(String level);

  /// No description provided for @riskCorrected.
  ///
  /// In en, this message translates to:
  /// **'Risk assessment corrected.'**
  String get riskCorrected;

  /// No description provided for @qaSaved.
  ///
  /// In en, this message translates to:
  /// **'{type} check saved: {result}.'**
  String qaSaved(String type, String result);

  /// No description provided for @qaUpdated.
  ///
  /// In en, this message translates to:
  /// **'QA record updated: {result}.'**
  String qaUpdated(String result);

  /// No description provided for @history.
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get history;

  /// No description provided for @maintenance.
  ///
  /// In en, this message translates to:
  /// **'Maintenance'**
  String get maintenance;

  /// No description provided for @schedules.
  ///
  /// In en, this message translates to:
  /// **'Schedules'**
  String get schedules;

  /// No description provided for @risk.
  ///
  /// In en, this message translates to:
  /// **'Risk'**
  String get risk;

  /// No description provided for @qa.
  ///
  /// In en, this message translates to:
  /// **'QA'**
  String get qa;

  /// No description provided for @documents.
  ///
  /// In en, this message translates to:
  /// **'Documents'**
  String get documents;

  /// No description provided for @noHistory.
  ///
  /// In en, this message translates to:
  /// **'No history yet.'**
  String get noHistory;

  /// No description provided for @noMaintenance.
  ///
  /// In en, this message translates to:
  /// **'No maintenance recorded.'**
  String get noMaintenance;

  /// No description provided for @noSchedules.
  ///
  /// In en, this message translates to:
  /// **'No maintenance schedules.'**
  String get noSchedules;

  /// No description provided for @newRiskAssessment.
  ///
  /// In en, this message translates to:
  /// **'New risk assessment'**
  String get newRiskAssessment;

  /// No description provided for @riskLine.
  ///
  /// In en, this message translates to:
  /// **'Risk: {level}'**
  String riskLine(String level);

  /// No description provided for @noRisk.
  ///
  /// In en, this message translates to:
  /// **'No risk assessments.'**
  String get noRisk;

  /// No description provided for @newQaCheck.
  ///
  /// In en, this message translates to:
  /// **'New QA check'**
  String get newQaCheck;

  /// No description provided for @noQa.
  ///
  /// In en, this message translates to:
  /// **'No QA checks.'**
  String get noQa;

  /// No description provided for @documentAdded.
  ///
  /// In en, this message translates to:
  /// **'Document added.'**
  String get documentAdded;

  /// No description provided for @deleteDocumentQuestion.
  ///
  /// In en, this message translates to:
  /// **'Delete this document?'**
  String get deleteDocumentQuestion;

  /// No description provided for @deleteDocumentBody.
  ///
  /// In en, this message translates to:
  /// **'{name} will be removed from the device. This cannot be undone.'**
  String deleteDocumentBody(String name);

  /// No description provided for @delete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get delete;

  /// No description provided for @documentDeleted.
  ///
  /// In en, this message translates to:
  /// **'Document deleted.'**
  String get documentDeleted;

  /// No description provided for @loadDocumentsFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load documents.'**
  String get loadDocumentsFailed;

  /// No description provided for @choosePhoto.
  ///
  /// In en, this message translates to:
  /// **'Choose a photo'**
  String get choosePhoto;

  /// No description provided for @noDocuments.
  ///
  /// In en, this message translates to:
  /// **'No documents.'**
  String get noDocuments;

  /// No description provided for @partAdded.
  ///
  /// In en, this message translates to:
  /// **'Part added.'**
  String get partAdded;

  /// No description provided for @recordCorrected.
  ///
  /// In en, this message translates to:
  /// **'Record corrected.'**
  String get recordCorrected;

  /// No description provided for @quantityOf.
  ///
  /// In en, this message translates to:
  /// **'Quantity of {name}'**
  String quantityOf(String name);

  /// No description provided for @save.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get save;

  /// No description provided for @quantityChanged.
  ///
  /// In en, this message translates to:
  /// **'Quantity changed: the difference was taken from / returned to stock.'**
  String get quantityChanged;

  /// No description provided for @removePartQuestion.
  ///
  /// In en, this message translates to:
  /// **'Remove {name}?'**
  String removePartQuestion(String name);

  /// No description provided for @removePartBody.
  ///
  /// In en, this message translates to:
  /// **'{qty} {unit} will go back to stock. The change is kept in the stock history.'**
  String removePartBody(String qty, String unit);

  /// No description provided for @remove.
  ///
  /// In en, this message translates to:
  /// **'Remove'**
  String get remove;

  /// No description provided for @partRemoved.
  ///
  /// In en, this message translates to:
  /// **'Part removed.'**
  String get partRemoved;

  /// No description provided for @workRecord.
  ///
  /// In en, this message translates to:
  /// **'Work record'**
  String get workRecord;

  /// No description provided for @recordNotFound.
  ///
  /// In en, this message translates to:
  /// **'This record was not found or is not available to you.'**
  String get recordNotFound;

  /// No description provided for @loadRecordFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to load the record.'**
  String get loadRecordFailed;

  /// No description provided for @typeMaintenance.
  ///
  /// In en, this message translates to:
  /// **'{type} maintenance'**
  String typeMaintenance(String type);

  /// No description provided for @correctRecord.
  ///
  /// In en, this message translates to:
  /// **'Correct the record'**
  String get correctRecord;

  /// No description provided for @spareParts.
  ///
  /// In en, this message translates to:
  /// **'Spare parts'**
  String get spareParts;

  /// No description provided for @addPart.
  ///
  /// In en, this message translates to:
  /// **'Add part'**
  String get addPart;

  /// No description provided for @none.
  ///
  /// In en, this message translates to:
  /// **'None'**
  String get none;

  /// No description provided for @correctPart.
  ///
  /// In en, this message translates to:
  /// **'Correct this part'**
  String get correctPart;

  /// No description provided for @changeQuantity.
  ///
  /// In en, this message translates to:
  /// **'Change quantity'**
  String get changeQuantity;

  /// No description provided for @removePart.
  ///
  /// In en, this message translates to:
  /// **'Remove part'**
  String get removePart;

  /// No description provided for @photosAndDocuments.
  ///
  /// In en, this message translates to:
  /// **'Photos and documents'**
  String get photosAndDocuments;

  /// No description provided for @whatWasDone.
  ///
  /// In en, this message translates to:
  /// **'What was done'**
  String get whatWasDone;

  /// No description provided for @performedAt.
  ///
  /// In en, this message translates to:
  /// **'Performed at'**
  String get performedAt;

  /// No description provided for @scheduledDateFixed.
  ///
  /// In en, this message translates to:
  /// **'{date}\nScheduled work: the date cannot change.'**
  String scheduledDateFixed(String date);

  /// No description provided for @saveRecordFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to save the work record.'**
  String get saveRecordFailed;

  /// No description provided for @unableToLoad.
  ///
  /// In en, this message translates to:
  /// **'Unable to load.'**
  String get unableToLoad;

  /// No description provided for @noMaintenanceTypes.
  ///
  /// In en, this message translates to:
  /// **'No maintenance types exist yet. Ask an administrator to add them.'**
  String get noMaintenanceTypes;

  /// No description provided for @archivedNoWork.
  ///
  /// In en, this message translates to:
  /// **'This device is archived: work cannot be recorded.'**
  String get archivedNoWork;

  /// No description provided for @partsNotKept.
  ///
  /// In en, this message translates to:
  /// **'Spare parts are not kept: add them again.'**
  String get partsNotKept;

  /// No description provided for @forTicket.
  ///
  /// In en, this message translates to:
  /// **'for a ticket'**
  String get forTicket;

  /// No description provided for @scheduledMaintenance.
  ///
  /// In en, this message translates to:
  /// **'scheduled maintenance'**
  String get scheduledMaintenance;

  /// No description provided for @typeOfWork.
  ///
  /// In en, this message translates to:
  /// **'Type of work'**
  String get typeOfWork;

  /// No description provided for @chooseTypeOfWork.
  ///
  /// In en, this message translates to:
  /// **'Choose the type of work'**
  String get chooseTypeOfWork;

  /// No description provided for @describeWork.
  ///
  /// In en, this message translates to:
  /// **'Describe the work'**
  String get describeWork;

  /// No description provided for @now.
  ///
  /// In en, this message translates to:
  /// **'Now'**
  String get now;

  /// No description provided for @sparePartsUsed.
  ///
  /// In en, this message translates to:
  /// **'Spare parts used'**
  String get sparePartsUsed;

  /// No description provided for @saving.
  ///
  /// In en, this message translates to:
  /// **'Saving...'**
  String get saving;

  /// No description provided for @saveWorkRecord.
  ///
  /// In en, this message translates to:
  /// **'Save work record'**
  String get saveWorkRecord;

  /// No description provided for @workRecorded.
  ///
  /// In en, this message translates to:
  /// **'Work recorded'**
  String get workRecorded;

  /// No description provided for @workOnDevice.
  ///
  /// In en, this message translates to:
  /// **'{type} work on {device}'**
  String workOnDevice(String type, String device);

  /// No description provided for @withParts.
  ///
  /// In en, this message translates to:
  /// **' with {count} part(s)'**
  String withParts(String count);

  /// No description provided for @addPhotosOrOpen.
  ///
  /// In en, this message translates to:
  /// **'Add photos or open the record'**
  String get addPhotosOrOpen;

  /// No description provided for @done.
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get done;

  /// No description provided for @overdueSince.
  ///
  /// In en, this message translates to:
  /// **'Overdue since {date}'**
  String overdueSince(String date);

  /// No description provided for @dueOn.
  ///
  /// In en, this message translates to:
  /// **'Due {date}'**
  String dueOn(String date);

  /// No description provided for @everyDays.
  ///
  /// In en, this message translates to:
  /// **'every {count} days'**
  String everyDays(String count);

  /// No description provided for @overdueByDays.
  ///
  /// In en, this message translates to:
  /// **'Overdue by {count} day(s)'**
  String overdueByDays(String count);

  /// No description provided for @dueToday.
  ///
  /// In en, this message translates to:
  /// **'Due today'**
  String get dueToday;

  /// No description provided for @dueInDays.
  ///
  /// In en, this message translates to:
  /// **'Due in {count} day(s)'**
  String dueInDays(String count);

  /// No description provided for @nextDue.
  ///
  /// In en, this message translates to:
  /// **'Next due {date}'**
  String nextDue(String date);

  /// No description provided for @lastResult.
  ///
  /// In en, this message translates to:
  /// **'{type} - last result {result}'**
  String lastResult(String type, String result);

  /// No description provided for @partCount.
  ///
  /// In en, this message translates to:
  /// **'{count} part(s)'**
  String partCount(String count);

  /// No description provided for @qaChecks.
  ///
  /// In en, this message translates to:
  /// **'QA checks'**
  String get qaChecks;

  /// No description provided for @noMaintenanceDue.
  ///
  /// In en, this message translates to:
  /// **'No maintenance due in the next {days} days.'**
  String noMaintenanceDue(String days);

  /// No description provided for @noQaDue.
  ///
  /// In en, this message translates to:
  /// **'No QA checks due in the next {days} days.'**
  String noQaDue(String days);

  /// No description provided for @saveQaFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to save the QA check.'**
  String get saveQaFailed;

  /// No description provided for @qaResult.
  ///
  /// In en, this message translates to:
  /// **'QA result'**
  String get qaResult;

  /// No description provided for @typeOfCheck.
  ///
  /// In en, this message translates to:
  /// **'Type of check'**
  String get typeOfCheck;

  /// No description provided for @result.
  ///
  /// In en, this message translates to:
  /// **'Result'**
  String get result;

  /// No description provided for @finalResultFixed.
  ///
  /// In en, this message translates to:
  /// **'A final result cannot change.'**
  String get finalResultFixed;

  /// No description provided for @passFailFinal.
  ///
  /// In en, this message translates to:
  /// **'Pass and fail are final.'**
  String get passFailFinal;

  /// No description provided for @findings.
  ///
  /// In en, this message translates to:
  /// **'Findings'**
  String get findings;

  /// No description provided for @nextDueDate.
  ///
  /// In en, this message translates to:
  /// **'Next due date'**
  String get nextDueDate;

  /// No description provided for @saveRiskFailed.
  ///
  /// In en, this message translates to:
  /// **'Unable to save the risk assessment.'**
  String get saveRiskFailed;

  /// No description provided for @correctAssessment.
  ///
  /// In en, this message translates to:
  /// **'Correct the assessment'**
  String get correctAssessment;

  /// No description provided for @notes.
  ///
  /// In en, this message translates to:
  /// **'Notes'**
  String get notes;

  /// No description provided for @newChat.
  ///
  /// In en, this message translates to:
  /// **'New chat'**
  String get newChat;

  /// No description provided for @aiUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The assistant is unavailable right now'**
  String get aiUnavailable;

  /// No description provided for @aiDataAccessOffTitle.
  ///
  /// In en, this message translates to:
  /// **'No access to hospital records'**
  String get aiDataAccessOffTitle;

  /// No description provided for @aiDataAccessOff.
  ///
  /// In en, this message translates to:
  /// **'The assistant has no access to live hospital records, so it cannot answer this. It can still help with general questions and manuals.'**
  String get aiDataAccessOff;

  /// No description provided for @aboutDevice.
  ///
  /// In en, this message translates to:
  /// **'About: {name} ({code})'**
  String aboutDevice(String name, String code);

  /// No description provided for @you.
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get you;

  /// No description provided for @assistant.
  ///
  /// In en, this message translates to:
  /// **'Assistant'**
  String get assistant;

  /// No description provided for @assistantTyping.
  ///
  /// In en, this message translates to:
  /// **'Assistant is typing'**
  String get assistantTyping;

  /// No description provided for @thinking.
  ///
  /// In en, this message translates to:
  /// **'Thinking...'**
  String get thinking;

  /// No description provided for @askQuestion.
  ///
  /// In en, this message translates to:
  /// **'Ask a question...'**
  String get askQuestion;

  /// No description provided for @send.
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get send;

  /// No description provided for @aiSafetyNotice.
  ///
  /// In en, this message translates to:
  /// **'Informational only. I can\'t replace biomedical engineers or technicians. In an emergency, follow your hospital\'s procedures.'**
  String get aiSafetyNotice;

  /// No description provided for @aiDisclaimer.
  ///
  /// In en, this message translates to:
  /// **'Informational only. Not a replacement for biomedical engineers.'**
  String get aiDisclaimer;

  /// No description provided for @aiQDeviceStatus.
  ///
  /// In en, this message translates to:
  /// **'What is the status of this device?'**
  String get aiQDeviceStatus;

  /// No description provided for @aiQLastService.
  ///
  /// In en, this message translates to:
  /// **'When was this device last serviced?'**
  String get aiQLastService;

  /// No description provided for @aiQReport.
  ///
  /// In en, this message translates to:
  /// **'How can I report a problem?'**
  String get aiQReport;

  /// No description provided for @aiQStops.
  ///
  /// In en, this message translates to:
  /// **'What should I do if the device stops working?'**
  String get aiQStops;

  /// No description provided for @aiQDev001.
  ///
  /// In en, this message translates to:
  /// **'What is the status of DEV-001?'**
  String get aiQDev001;

  /// No description provided for @aiQMyTickets.
  ///
  /// In en, this message translates to:
  /// **'What is the status of my tickets?'**
  String get aiQMyTickets;

  /// No description provided for @aiWelcomeDevice.
  ///
  /// In en, this message translates to:
  /// **'Hi! Ask me about this device: its status, service history, or what to do if something goes wrong.'**
  String get aiWelcomeDevice;

  /// No description provided for @aiWelcome.
  ///
  /// In en, this message translates to:
  /// **'Hi! I\'m the IMedora assistant. I can answer simple questions about devices, tickets and how to use this app.'**
  String get aiWelcome;

  /// No description provided for @aiWait.
  ///
  /// In en, this message translates to:
  /// **'{message} You can ask again in {seconds} s.'**
  String aiWait(String message, String seconds);

  /// No description provided for @aiNoticeVerified.
  ///
  /// In en, this message translates to:
  /// **'Verified against IMedora records'**
  String get aiNoticeVerified;

  /// No description provided for @aiNoticeDocumentsReview.
  ///
  /// In en, this message translates to:
  /// **'This answer has not been verified. Check the document before relying on it'**
  String get aiNoticeDocumentsReview;

  /// No description provided for @aiSources.
  ///
  /// In en, this message translates to:
  /// **'Sources'**
  String get aiSources;

  /// No description provided for @aiDetails.
  ///
  /// In en, this message translates to:
  /// **'Details'**
  String get aiDetails;

  /// No description provided for @aiNoticeReview.
  ///
  /// In en, this message translates to:
  /// **'This answer has not been verified. Check the record before relying on it'**
  String get aiNoticeReview;

  /// No description provided for @aiNoticeNoData.
  ///
  /// In en, this message translates to:
  /// **'The needed data is not available in IMedora.'**
  String get aiNoticeNoData;

  /// No description provided for @aiNoticeGeneral.
  ///
  /// In en, this message translates to:
  /// **'General information, not from the hospital\'s records'**
  String get aiNoticeGeneral;

  /// No description provided for @aiNoticeBlocked.
  ///
  /// In en, this message translates to:
  /// **'Answer withheld: the automatic check could not confirm it. Ask again, or check the manual or a colleague.'**
  String get aiNoticeBlocked;

  /// No description provided for @aiNoticeDocuments.
  ///
  /// In en, this message translates to:
  /// **'From the reference documents'**
  String get aiNoticeDocuments;

  /// No description provided for @msgDepartmentRequired.
  ///
  /// In en, this message translates to:
  /// **'An administrator must assign you to a department before you can access devices.'**
  String get msgDepartmentRequired;
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['ar', 'en'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'ar':
      return AppLocalizationsAr();
    case 'en':
      return AppLocalizationsEn();
  }

  throw FlutterError(
    'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
    'an issue with the localizations generation tool. Please file an issue '
    'on GitHub with a reproducible sample app and the gen-l10n configuration '
    'that was used.',
  );
}
