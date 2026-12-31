import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

import '../constants/app_config.dart';
import '../errors/failures.dart';
import '../storage/token_storage.dart';

/// The ONLY place that talks HTTP to the IMedora backend.
///
/// - [baseUrl] includes `/api/v1`.
/// - Adds `Authorization: Bearer <token>` (read from [TokenStorage]).
/// - Maps the error envelope `{"error": {code, message, details}}` to
///   [Failure] subclasses.
/// - Retries ONLY GET requests after a network error, 503 or 504
///   (max 2 retries with backoff). Writes are never retried automatically.
/// - A 401 on a signed-in call emits [sessionEnded] once per call and throws
///   [SessionExpiredFailure].
///
/// Never logs tokens, passwords or request / response bodies.
class ApiClient {
  ApiClient({
    required String baseUrl,
    required TokenStorage tokenStorage,
    http.Client? httpClient,
    this.retryBaseDelay = const Duration(milliseconds: 500),
    this.maxGetRetries = 2,
  })  : _base = Uri.parse(baseUrl.endsWith('/')
            ? baseUrl.substring(0, baseUrl.length - 1)
            : baseUrl),
        _tokens = tokenStorage,
        _http = httpClient ?? _defaultClient();

  final Uri _base;
  final TokenStorage _tokens;
  final http.Client _http;

  /// First retry delay for GETs; doubles on each retry.
  final Duration retryBaseDelay;
  final int maxGetRetries;
  final StreamController<void> _sessionEnded =
      StreamController<void>.broadcast();

  static http.Client _defaultClient() =>
      IOClient(HttpClient()..connectionTimeout = AppConfig.connectTimeout);

  /// Fires when a signed-in request answers 401 (token expired or revoked).
  Stream<void> get sessionEnded => _sessionEnded.stream;

  /// Turns an API path returned by the backend (e.g. an attachment's
  /// `file_url` = `/api/v1/attachments/{id}`, or `avatar_url`) into an
  /// absolute URL on the same host.
  String resolveUrl(String pathOrUrl) {
    if (pathOrUrl.startsWith('http://') || pathOrUrl.startsWith('https://')) {
      return pathOrUrl;
    }
    // An absolute path ("/api/v1/...") keeps only the scheme, host and port.
    return _base.resolveUri(Uri.parse(pathOrUrl)).toString();
  }

  /// Headers for loading protected files (images) outside this client.
  Future<String?> currentToken() => _tokens.read();

  Future<Map<String, String>> authHeaders() async {
    final token = await _tokens.read();
    return token == null ? const {} : {'Authorization': 'Bearer $token'};
  }

  /// Builds `<base><path>?query`. List values become repeated parameters
  /// (`status=open&status=assigned`); null values are skipped.
  Uri uri(String path, [Map<String, Object?>? query]) {
    final params = <String, List<String>>{};
    query?.forEach((key, value) {
      if (value == null) return;
      if (value is Iterable) {
        final list = [for (final v in value) if (v != null) '$v'];
        if (list.isNotEmpty) params[key] = list;
      } else {
        params[key] = ['$value'];
      }
    });
    final full = '${_base.path}${path.startsWith('/') ? path : '/$path'}';
    return _base.replace(
      path: full,
      queryParameters: params.isEmpty ? null : params,
    );
  }

  /// [retries] overrides [maxGetRetries] for this call (0: one attempt only,
  /// e.g. the startup session check, which must stay short).
  Future<dynamic> get(
    String path, {
    Map<String, Object?>? query,
    Duration? timeout,
    String? token,
    bool signalSessionEnd = true,
    int? retries,
  }) =>
      _send('GET', path,
          query: query,
          timeout: timeout,
          token: token,
          signalSessionEnd: signalSessionEnd,
          getRetries: retries);

  Future<dynamic> post(
    String path, {
    Object? body,
    Duration? timeout,
    bool authenticated = true,
    String? token,
    bool signalSessionEnd = true,
  }) =>
      _send('POST', path,
          body: body,
          timeout: timeout,
          authenticated: authenticated,
          token: token,
          signalSessionEnd: signalSessionEnd);

  Future<dynamic> patch(String path, {Object? body, Duration? timeout}) =>
      _send('PATCH', path, body: body, timeout: timeout);

  Future<dynamic> delete(String path, {Duration? timeout}) =>
      _send('DELETE', path, timeout: timeout);

  /// Multipart upload of ONE local file (field `file` by default).
  /// Never retried automatically. The backend checks the file type from its
  /// content (JPEG / PNG, and PDF where allowed).
  Future<dynamic> upload(
    String path, {
    required String filePath,
    String field = 'file',
    Duration? timeout,
  }) async {
    final url = uri(path);
    final bearer = await _tokens.read();
    final limit = timeout ?? AppConfig.uploadTimeout;
    http.Response response;
    try {
      final request = http.MultipartRequest('POST', url)
        ..headers['Accept'] = 'application/json'
        ..files.add(await http.MultipartFile.fromPath(field, filePath));
      if (bearer != null) request.headers['Authorization'] = 'Bearer $bearer';
      final streamed = await _http.send(request).timeout(limit);
      response = await http.Response.fromStream(streamed).timeout(limit);
    } on TimeoutException {
      throw const NetworkFailure('The upload took too long. Please try again.');
    } on FileSystemException {
      throw const Failure('The file could not be read from this device.');
    } on SocketException {
      throw const NetworkFailure();
    } on HandshakeException {
      throw const NetworkFailure('Secure connection to the server failed.');
    } on http.ClientException {
      throw const NetworkFailure();
    }
    if (response.statusCode >= 200 && response.statusCode < 300) {
      return _decode(response);
    }
    final failure = _failureFrom(response, signedIn: bearer != null);
    if (failure is SessionExpiredFailure) await _signalSessionEnd(bearer);
    throw failure;
  }

  Future<dynamic> _send(
    String method,
    String path, {
    Map<String, Object?>? query,
    Object? body,
    Duration? timeout,
    String? token,
    bool authenticated = true,
    bool signalSessionEnd = true,
    int? getRetries,
  }) async {
    final url = uri(path, query);
    final headers = <String, String>{'Accept': 'application/json'};
    if (body != null) headers['Content-Type'] = 'application/json';
    final bearer = authenticated ? (token ?? await _tokens.read()) : null;
    if (bearer != null) headers['Authorization'] = 'Bearer $bearer';
    final encoded = body == null ? null : jsonEncode(body);
    final limit = timeout ?? AppConfig.requestTimeout;

    final retries = method == 'GET' ? (getRetries ?? maxGetRetries) : 0;
    for (var attempt = 0;; attempt++) {
      http.Response response;
      try {
        final request = http.Request(method, url)..headers.addAll(headers);
        if (encoded != null) request.body = encoded;
        final streamed = await _http.send(request).timeout(limit);
        response = await http.Response.fromStream(streamed).timeout(limit);
      } on TimeoutException {
        if (attempt < retries) {
          await _backoff(attempt);
          continue;
        }
        throw const NetworkFailure('The server took too long to answer.');
      } on SocketException {
        if (attempt < retries) {
          await _backoff(attempt);
          continue;
        }
        throw const NetworkFailure();
      } on http.ClientException {
        if (attempt < retries) {
          await _backoff(attempt);
          continue;
        }
        throw const NetworkFailure();
      } on HandshakeException {
        throw const NetworkFailure('Secure connection to the server failed.');
      }

      final status = response.statusCode;
      if ((status == 503 || status == 504) && attempt < retries) {
        await _backoff(attempt);
        continue;
      }
      if (status >= 200 && status < 300) return _decode(response);

      final failure = _failureFrom(response, signedIn: bearer != null);
      if (failure is SessionExpiredFailure && signalSessionEnd) {
        await _signalSessionEnd(bearer);
      }
      throw failure;
    }
  }

  /// Only when the refused token is still the current one: a late 401 of an
  /// earlier session must not end the session started since.
  Future<void> _signalSessionEnd(String? refused) async {
    final current = await _tokens.read();
    if (current == refused && !_sessionEnded.isClosed) _sessionEnded.add(null);
  }

  Future<void> _backoff(int attempt) =>
      Future<void>.delayed(retryBaseDelay * (1 << attempt));

  static dynamic _decode(http.Response r) {
    if (r.statusCode == 204 || r.bodyBytes.isEmpty) return null;
    try {
      return jsonDecode(utf8.decode(r.bodyBytes));
    } on FormatException {
      throw const Failure('The server sent an unexpected answer.');
    }
  }

  static Failure _failureFrom(http.Response r, {required bool signedIn}) {
    String? code;
    String? message;
    Object? details;
    try {
      final json = jsonDecode(utf8.decode(r.bodyBytes));
      final error = json is Map ? json['error'] : null;
      if (error is Map) {
        code = error['code'] as String?;
        message = error['message'] as String?;
        details = error['details'];
      }
    } catch (_) {
      // Not JSON (e.g. a proxy page): fall back to a generic message below.
    }
    final status = r.statusCode;
    final text = (message == null || message.isEmpty)
        ? _defaultMessage(status)
        : message;

    switch (status) {
      case 401:
        return signedIn
            ? SessionExpiredFailure(message == null
                ? 'Your session has ended. Please sign in again.'
                : text)
            : AuthFailure(text, statusCode: 401, code: code);
      case 403:
        return ForbiddenFailure(text, code: code, details: details);
      case 404:
        return NotFoundFailure.fromApi(text, code: code);
      case 409:
        return ConflictFailure(text, code: code, details: details);
      case 422:
        return ValidationFailure(text, code: code, details: details);
      case 429:
        return RateLimitedFailure(text,
            code: code, retryAfter: parseRetryAfter(r.headers['retry-after']));
      case 503:
      case 504:
        return NetworkFailure.fromApi(text, statusCode: status, code: code);
      default:
        return Failure(text, statusCode: status, code: code, details: details);
    }
  }

  static String _defaultMessage(int status) => switch (status) {
        400 => 'The request could not be completed.',
        401 => 'Your session has ended. Please sign in again.',
        403 => 'You are not allowed to do this.',
        404 => 'Not found or not available to you.',
        409 => 'This item was changed by someone else. Please reload.',
        413 => 'The file is too large.',
        415 => 'This file type is not supported.',
        422 => 'Please check the highlighted fields.',
        429 => 'Too many requests. Please wait a moment.',
        502 || 503 || 504 => 'The service is temporarily unavailable.',
        _ => 'Something went wrong. Please try again.',
      };

  /// `Retry-After` is seconds or an HTTP date; null when absent or invalid.
  @visibleForTesting
  static Duration? parseRetryAfter(String? value, {DateTime? now}) {
    if (value == null || value.trim().isEmpty) return null;
    final seconds = int.tryParse(value.trim());
    if (seconds != null) return seconds < 0 ? null : Duration(seconds: seconds);
    try {
      final at = HttpDate.parse(value.trim());
      final d = at.difference((now ?? DateTime.now()).toUtc());
      return d.isNegative ? Duration.zero : d;
    } on FormatException {
      return null;
    } on HttpException {
      return null;
    }
  }

  void close() {
    _sessionEnded.close();
    _http.close();
  }
}
