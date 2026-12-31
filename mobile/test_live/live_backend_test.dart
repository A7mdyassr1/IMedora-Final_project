// Live integration test: the app's REAL data layer (ApiClient, Api*
// repositories, AuthController) against a RUNNING local backend + AI service.
//
// Not part of the offline suite (`flutter test` runs test/ only). Run it on
// purpose, with the synthetic integration user, e.g.:
//   IMEDORA_LIVE_BASE_URL=http://127.0.0.1:8000/api/v1
//   IMEDORA_LIVE_EMAIL=...  IMEDORA_LIVE_PASSWORD=...   (never committed)
//   flutter test test_live/live_backend_test.dart
// It writes nothing to the database: sign-in, reads, refused writes and AI
// chat only. Prints status/counts/verification codes, never the password,
// tokens or answer texts beyond a short preview.
@Tags(['live'])
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/core/network/paged_result.dart';
import 'package:imedora_mobile/core/storage/token_storage.dart';
import 'package:imedora_mobile/features/ai_assistant/data/api_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/chat_message.dart';
import 'package:imedora_mobile/features/ai_assistant/presentation/ai_chat_controller.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/api_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device.dart';
import 'package:imedora_mobile/features/inventory/data/api_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/api_maintenance_repository.dart';
import 'package:imedora_mobile/features/notifications/data/api_notification_repository.dart';
import 'package:imedora_mobile/features/notifications/domain/notification.dart';
import 'package:imedora_mobile/features/quality/data/api_quality_repository.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_workflow_repository.dart';

class _Memory implements TokenStorage {
  String? token;
  @override
  Future<String?> read() async => token;
  @override
  Future<void> write(String t) async => token = t;
  @override
  Future<void> clear() async => token = null;
}

final _env = Platform.environment;
final _base = _env['IMEDORA_LIVE_BASE_URL'] ?? 'http://127.0.0.1:8000/api/v1';
final _email = _env['IMEDORA_LIVE_EMAIL'];
final _password = _env['IMEDORA_LIVE_PASSWORD'];
const _random = '00000000-0000-4000-8000-000000000001';

void _log(String s) => stdout.writeln('LIVE | $s');

/// Runs [call]; returns `ok SUMMARY` or `FailureType STATUS CODE`.
Future<String> _outcome(Future<Object?> Function() call,
    [String Function(Object?)? describe]) async {
  final sw = Stopwatch()..start();
  try {
    final r = await call();
    return 'ok ${describe?.call(r) ?? ''} (${sw.elapsedMilliseconds} ms)';
  } on Failure catch (f) {
    return '${f.runtimeType} ${f.statusCode} ${f.code} (${sw.elapsedMilliseconds} ms)';
  }
}

void main() {
  final skip = (_email == null || _password == null)
      ? 'IMEDORA_LIVE_EMAIL / IMEDORA_LIVE_PASSWORD not set'
      : null;

  late _Memory storage;
  late ApiClient api;
  late AuthController auth;

  setUp(() {
    storage = _Memory();
    api = ApiClient(baseUrl: _base, tokenStorage: storage);
    auth = AuthController(ApiAuthRepository(api), storage,
        sessionEnded: api.sessionEnded);
  });
  tearDown(() => auth.dispose());

  group('authentication (real backend)', skip: skip, () {
    test('wrong password: not signed in, nothing stored', () async {
      final ok = await auth.login(_email!, 'wrong-password-${DateTime.now().microsecondsSinceEpoch}');
      _log('login wrong password -> ok=$ok error="${auth.error}"');
      expect(ok, isFalse);
      expect(auth.isAuthenticated, isFalse);
      expect(storage.token, isNull);
    });

    test('login stores the token; restart restores the session; logout clears it',
        () async {
      final sw = Stopwatch()..start();
      expect(await auth.login(_email!, _password!), isTrue);
      _log('login -> ${sw.elapsedMilliseconds} ms role=${auth.user!.role} '
          'hospital=${auth.user!.hospitalId != null}');
      expect(storage.token, isNotNull);

      // "Restart": a new client + controller over the same secure storage.
      final api2 = ApiClient(baseUrl: _base, tokenStorage: storage);
      final restarted = AuthController(ApiAuthRepository(api2), storage,
          sessionEnded: api2.sessionEnded);
      sw.reset();
      await restarted.restoreSession();
      _log('restore after restart -> ${sw.elapsedMilliseconds} ms '
          'authenticated=${restarted.isAuthenticated}');
      expect(restarted.isAuthenticated, isTrue);
      expect(restarted.user!.email, _email);

      await restarted.logout();
      expect(restarted.isAuthenticated, isFalse);
      expect(storage.token, isNull, reason: 'logout removes the local token');
      restarted.dispose();
    });

    test('an invalid stored token: restore fails closed and deletes it',
        () async {
      storage.token = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.invalid';
      await auth.restoreSession();
      _log('restore with invalid token -> authenticated=${auth.isAuthenticated} '
          'token kept=${storage.token != null}');
      expect(auth.isAuthenticated, isFalse);
      expect(storage.token, isNull);
    });

    test('server rejects the token while signed in: session ends, token deleted',
        () async {
      expect(await auth.login(_email!, _password!), isTrue);
      final t = storage.token!;
      storage.token = '${t.substring(0, t.length - 4)}AAAA'; // bad signature
      final r = await _outcome(ApiTicketRepository(api).getMyTickets);
      await Future<void>.delayed(const Duration(milliseconds: 50));
      _log('401 while signed in -> $r authenticated=${auth.isAuthenticated} '
          'token kept=${storage.token != null} message="${auth.error}"');
      expect(r, startsWith('SessionExpiredFailure 401'));
      expect(auth.isAuthenticated, isFalse);
      expect(storage.token, isNull);
    });

    test('backend unreachable: restore keeps the token and reports it',
        () async {
      final dead = ApiClient(
          baseUrl: 'http://127.0.0.1:9/api/v1', tokenStorage: storage);
      final c = AuthController(ApiAuthRepository(dead), storage);
      storage.token = 'some-token';
      await c.restoreSession();
      _log('restore, backend unreachable -> authenticated=${c.isAuthenticated} '
          'failed=${c.restoreFailed} token kept=${storage.token != null}');
      expect(c.isAuthenticated, isFalse);
      expect(c.restoreFailed, isTrue);
      expect(storage.token, isNotNull);
      c.dispose();
    });
  });

  group('features through the app repositories (signed in)', skip: skip, () {
    setUp(() async => expect(await auth.login(_email!, _password!), isTrue));

    test('every feature read: real outcome, no fabricated data', () async {
      final devices = ApiDeviceRepository(api);
      final tickets = ApiTicketRepository(api);
      final workflow = ApiTicketWorkflowRepository(api);
      final maint = ApiMaintenanceRepository(api);
      final inv = ApiInventoryRepository(api);
      final qa = ApiQualityRepository(api);
      final notes = ApiNotificationRepository(api);
      String n(Object? r) => switch (r) {
            final List l => 'items=${l.length}',
            final PagedResult p => 'items=${p.items.length} total=${p.total}',
            _ => '',
          };
      final results = <String, String>{
        'devices.list': await _outcome(devices.listDevices, n),
        'devices.search': await _outcome(() => devices.searchDevices(query: 'x'), n),
        'devices.byQr': await _outcome(() => devices.getByQrIdentifier('NO-SUCH-QR')),
        'devices.byId(random)': await _outcome(() => devices.getById(_random)),
        'devices.history(random)': await _outcome(() => devices.getDeviceHistory(_random), n),
        'tickets.mine': await _outcome(tickets.getMyTickets, n),
        'tickets.byId(random)': await _outcome(() => tickets.getTicketById(_random)),
        'workflow.queue': await _outcome(workflow.getQueue, n),
        'workflow.assignedToMe': await _outcome(workflow.getAssignedToMe, n),
        'workflow.triage': await _outcome(workflow.getTriage, n),
        'workflow.staff': await _outcome(workflow.getStaff, n),
        'maintenance.types': await _outcome(maint.getTypes, n),
        'maintenance.dueSchedules': await _outcome(maint.getDueSchedules, n),
        'maintenance.records': await _outcome(maint.listRecords, n),
        'inventory.stock': await _outcome(inv.searchStock, n),
        'quality.dueQa': await _outcome(qa.getDueQa, n),
        'quality.deviceRisk(random)': await _outcome(() => qa.getDeviceRiskAssessments(_random), n),
        'notifications': await _outcome(notes.getNotifications, (r) {
          final p = r as NotificationPage;
          return 'items=${p.items.length} unread=${p.unreadCount}';
        }),
        'notifications.readAll': await _outcome(notes.markAllAsRead, (r) => 'marked=$r'),
      };
      results.forEach((k, v) => _log('${k.padRight(28)} $v'));

      // Department user without a department: devices are refused, not faked.
      expect(results['devices.list'], startsWith('ForbiddenFailure 403 department_required'));
      expect(results['devices.byQr'], startsWith('ForbiddenFailure 403'));
      // Role scope: staff-only features are refused by the server.
      for (final k in ['maintenance.types', 'maintenance.dueSchedules', 'inventory.stock', 'quality.dueQa', 'workflow.staff']) {
        expect(results[k], startsWith('ForbiddenFailure 403'), reason: k);
      }
      // Own data: empty lists (the synthetic hospital has no records). The
      // ticket list (`GET /tickets`) is scoped by the server, not refused.
      for (final k in ['tickets.mine', 'workflow.queue', 'workflow.assignedToMe']) {
        expect(results[k], startsWith('ok items=0'), reason: k);
      }
      expect(results['notifications'], startsWith('ok items=0'));
      expect(results['tickets.byId(random)'], startsWith('NotFoundFailure'));
      expect(results['tickets.byId(random)'], contains('not_found'));
    });

    test('writes this role may not make are refused (nothing created)', () async {
      final devices = ApiDeviceRepository(api);
      final r = await _outcome(() => devices.updateStatus(_random, DeviceStatus.outOfService));
      _log('devices.updateStatus(random) $r');
      expect(r, startsWith('ForbiddenFailure 403'));
    });
  });

  group('AI assistant: app -> backend -> AI service -> local model', skip: skip, () {
    setUp(() async => expect(await auth.login(_email!, _password!), isTrue));

    Future<AiReply> ask(String q, {List<ChatMessage> history = const [], String? deviceId}) async {
      final sw = Stopwatch()..start();
      final r = await ApiAiAssistantService(api).ask(
          AiRequest(question: q, history: history, deviceId: deviceId));
      _log('ai "${q.substring(0, q.length < 40 ? q.length : 40)}" -> '
          '${sw.elapsedMilliseconds} ms source=${r.source.name} '
          'dataAvailable=${r.dataAvailable} review=${r.needsReview} '
          'blocked=${r.blocked} chars=${r.text.length}');
      return r;
    }

    test('English document question: RAG answer', () async {
      final r = await ask('According to the manual, what is the standard operating '
          'procedure for cleaning an anesthesia machine?');
      expect(r.text, isNotEmpty);
      expect(r.source, AiSource.ragDocument);
    });

    test('Arabic document question: RAG answer, flagged for review', () async {
      final r = await ask('حسب دليل الاستخدام، ما هي إجراءات التشغيل القياسية لتنظيف جهاز التخدير؟');
      expect(r.source, AiSource.ragDocument);
      expect(r.needsReview || r.blocked, isTrue,
          reason: 'Arabic answers are not verified claim-by-claim (QVL-GRD-010)');
    });

    test('hospital-data question without a data token: says unavailable', () async {
      final r = await ask('What is the status of my tickets?');
      expect(r.dataAvailable == false || r.source == AiSource.unavailable, isTrue);
    });

    test('follow-up with history through the chat controller', () async {
      final c = AiChatController(ApiAiAssistantService(api));
      await c.ask('According to the manual, how should an anesthesia machine be cleaned?');
      await c.ask('And how often?');
      final answers = c.messages.where((m) => m.role == ChatRole.assistant).skip(1).toList();
      _log('controller: answers=${answers.length} error=${c.error} '
          'notes=${answers.map((m) => m.notice == null ? '-' : m.notice!.split(':').first).toList()}');
      expect(c.error, isNull);
      expect(answers, hasLength(2));
      c.dispose();
    });

    test('device context for a device this user cannot see: refused', () async {
      Object? err;
      try {
        await ask('What is the status of this device?', deviceId: _random);
      } on Failure catch (f) {
        err = f;
        _log('ai with foreign device -> ${f.runtimeType} ${f.statusCode} ${f.code}');
      }
      expect(err, isA<ForbiddenFailure>());
    });

    test('blank question: refused by the server (422)', () async {
      Object? err;
      try {
        await ask('   ');
      } on Failure catch (f) {
        err = f;
        _log('ai blank -> ${f.runtimeType} ${f.statusCode} ${f.code}');
      }
      expect(err, isA<ValidationFailure>());
    });
  });

  group('signed out', skip: skip, () {
    test('AI chat without a session: 401', () async {
      final r = await _outcome(() => ApiAiAssistantService(api)
          .ask(const AiRequest(question: 'hello')));
      _log('ai without token -> $r');
      // Never signed in: AuthFailure (SessionExpiredFailure is for a session
      // that ended while signed in).
      expect(r, startsWith('AuthFailure 401 unauthorized'));
    });
  });
}
