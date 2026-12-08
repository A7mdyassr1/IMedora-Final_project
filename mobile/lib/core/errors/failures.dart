/// Errors the UI is allowed to show. Repositories throw these;
/// they never leak raw exceptions (HTTP, SQL...) to widgets.
///
/// API errors also carry the HTTP [statusCode], the backend's error [code]
/// (e.g. `invalid_status_transition`, `insufficient_stock`) and its raw
/// [details], so screens can react to a specific case.
class Failure implements Exception {
  const Failure(this.message, {this.statusCode, this.code, this.details});

  /// User-facing text (the backend writes `error.message` for users).
  final String message;
  final int? statusCode;
  final String? code;
  final Object? details;

  /// For `422 validation_error`: field name -> message. The backend sends
  /// `details: [{field: "body.new_password", message}]`; only the last part
  /// of the field path is kept ("new_password").
  Map<String, String> get fieldErrors {
    final d = details;
    if (d is! List) return const {};
    final out = <String, String>{};
    for (final item in d) {
      if (item is Map && item['field'] is String && item['message'] is String) {
        final field = (item['field'] as String).split('.').last;
        out.putIfAbsent(field, () => item['message'] as String);
      }
    }
    return out;
  }

  @override
  String toString() => message;
}

/// 401: wrong credentials at sign-in.
class AuthFailure extends Failure {
  const AuthFailure(super.message, {super.statusCode, super.code});
}

/// 401 on a signed-in call: the token expired or was invalidated
/// (password changed, account / hospital deactivated). Sign in again.
class SessionExpiredFailure extends AuthFailure {
  const SessionExpiredFailure(
      [super.message = 'Your session has ended. Please sign in again.'])
      : super(statusCode: 401, code: 'unauthorized');
}

/// No answer from the server, a timeout, or 503 / 504.
class NetworkFailure extends Failure {
  const NetworkFailure([super.message = 'Unable to reach the server.']);
  const NetworkFailure.fromApi(super.message, {super.statusCode, super.code});
}

/// 404: does not exist, or is out of the user's scope (same answer).
class NotFoundFailure extends Failure {
  const NotFoundFailure([super.message = 'Not found.']);
  const NotFoundFailure.fromApi(super.message, {super.code});
}

/// 403: visible but not allowed (`forbidden`, `department_required`,
/// `read_only_token`). Refresh the screen's data before the next action.
class ForbiddenFailure extends Failure {
  const ForbiddenFailure(super.message, {super.code, super.details})
      : super(statusCode: 403);
}

/// 409: the record changed or the action conflicts with its state.
/// Reload the ticket / record before showing the next action.
class ConflictFailure extends Failure {
  const ConflictFailure(super.message, {super.code, super.details})
      : super(statusCode: 409);
}

/// 422: invalid input; see [fieldErrors].
class ValidationFailure extends Failure {
  const ValidationFailure(super.message, {super.code, super.details})
      : super(statusCode: 422);
}

/// 429: too many requests; wait [retryAfter] before trying again.
class RateLimitedFailure extends Failure {
  const RateLimitedFailure(super.message, {this.retryAfter, super.code})
      : super(statusCode: 429);
  final Duration? retryAfter;
}
