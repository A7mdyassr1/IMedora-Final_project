import 'gen/app_localizations.dart';

/// Messages the app itself writes in English below the UI (repositories,
/// API client, controllers) are translated here when they are shown.
/// Messages written by the backend (`error.message`) have no translation
/// and are shown as sent - except the few a user meets in normal use (e.g.
/// `department_required`, the first thing a user without a department sees).
/// The text must match the backend's exactly.
extension AppMessages on AppLocalizations {
  String msg(String message) => switch (message) {
        'Your session has ended. Please sign in again.' => msgSessionEnded,
        'Unable to reach the server.' => msgNoServer,
        'Not found.' => msgNotFound,
        'Not found or not available to you.' => msgNotAvailable,
        'The upload took too long. Please try again.' => msgUploadTimeout,
        'The file could not be read from this device.' => msgFileUnreadable,
        'The server took too long to answer.' => msgServerTimeout,
        'Secure connection to the server failed.' => msgTlsFailed,
        'The server sent an unexpected answer.' => msgBadAnswer,
        'The request could not be completed.' => msgBadRequest,
        'You are not allowed to do this.' => msgForbidden,
        'This item was changed by someone else. Please reload.' =>
          msgConflict,
        'The file is too large.' => msgFileTooLarge,
        'This file type is not supported.' => msgFileType,
        'Please check the highlighted fields.' => msgCheckFields,
        'Too many requests. Please wait a moment.' => msgTooMany,
        'The service is temporarily unavailable.' => msgUnavailable,
        'Something went wrong. Please try again.' => msgGeneric,
        'Your password was changed. Please sign in again.' =>
          msgPasswordChanged,
        'Unable to load tickets.' => msgLoadTickets,
        'Unable to load notifications.' => msgLoadNotifications,
        'An administrator must assign you to a department before you can '
                'access devices.' =>
          msgDepartmentRequired,
        _ => message,
      };
}
