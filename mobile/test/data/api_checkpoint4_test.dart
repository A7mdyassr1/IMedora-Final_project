import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/ai_assistant/data/api_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/chat_message.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';
import 'package:imedora_mobile/features/notifications/data/api_notification_repository.dart';
import 'package:imedora_mobile/features/notifications/domain/notification.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

const _notifJson = '''
{
  "id": "n-1",
  "type": "qa_due",
  "title": "QA check due",
  "body": "Ventilator V-200",
  "related_ticket_id": null,
  "ticket_number": null,
  "is_read": false,
  "read_at": null,
  "created_at": "2026-12-01T08:00:00Z"
}
''';

/// Checkpoint 4: notifications, profile and AI assistant (approved prompt §5.1, §8).
void main() {
  late List<http.Request> requests;

  ApiClient client(http.Response Function(http.Request) handler) {
    requests = [];
    return ApiClient(
      baseUrl: 'http://host:8000/api/v1',
      tokenStorage: MemoryTokenStorage(),
      httpClient: MockClient((req) async {
        requests.add(req);
        return handler(req);
      }),
      retryBaseDelay: Duration.zero,
    );
  }

  group('notifications', () {
    test('page with unread_count; unknown types are kept', () async {
      final repo = ApiNotificationRepository(client((_) => http.Response(
          '{"items":[$_notifJson,${_notifJson.replaceFirst('qa_due', 'brand_new_type').replaceFirst('n-1', 'n-2')}],'
          '"total":45,"page":2,"page_size":20,"unread_count":7}',
          200)));
      final page = await repo.getNotifications(page: 2, unreadOnly: true);
      final q = requests.single.url.queryParameters;
      expect(requests.single.url.path, '/api/v1/notifications');
      expect(q['page'], '2');
      expect(q['page_size'], '20');
      expect(q['unread_only'], 'true');
      expect(page.items.first.type, NotificationType.qaDue);
      expect(page.items.length, 2);
      expect(page.unreadCount, 7);
      expect(page.hasMore, isTrue); // 40 of 45 seen
    });

    test('mark one / mark all read', () async {
      final repo = ApiNotificationRepository(client((r) =>
          r.url.path.endsWith('read-all')
              ? http.Response('{"updated":3}', 200)
              : http.Response('', 204)));
      await repo.markAsRead('n-1');
      expect(requests.last.method, 'PATCH');
      expect(requests.last.url.path, '/api/v1/notifications/n-1/read');
      expect(await repo.markAllAsRead(), 3);
      expect(requests.last.method, 'POST');
    });
  });

  group('profile', () {
    late File photo;
    setUp(() async {
      final dir = await Directory.systemTemp.createTemp('imedora_avatar');
      photo = File('${dir.path}/me.jpg')..writeAsBytesSync([0xFF, 0xD8, 0xFF]);
    });

    test('avatar upload: multipart field file, once; returns the profile',
        () async {
      final repo = ApiAuthRepository(
          client((_) => http.Response(engineerUserJson, 200)));
      final user = await repo.uploadAvatar(photo.path);
      expect(requests.single.method, 'POST');
      expect(requests.single.url.path, '/api/v1/auth/me/avatar');
      expect(requests.single.headers['content-type'],
          startsWith('multipart/form-data'));
      expect(utf8.decode(requests.single.bodyBytes, allowMalformed: true),
          contains('name="file"'));
      expect(user.avatarUrl, '/api/v1/auth/me/avatar?v=3');
    });

    test('avatar 413 / 415 are failures, not retried', () async {
      for (final code in [413, 415]) {
        final repo = ApiAuthRepository(client((_) => http.Response(
            errorJson(code == 413 ? 'file_too_large' : 'unsupported_file',
                'Bad file.'),
            code)));
        await expectLater(
            repo.uploadAvatar(photo.path), throwsA(isA<Failure>()));
        expect(requests.length, 1);
      }
    });

    test('avatar delete', () async {
      final repo = ApiAuthRepository(client((_) => http.Response('', 204)));
      await repo.removeAvatar();
      expect(requests.single.method, 'DELETE');
      expect(requests.single.url.path, '/api/v1/auth/me/avatar');
    });

    test('change password body; 400 wrong current password', () async {
      final repo = ApiAuthRepository(client((_) => http.Response(
          errorJson('bad_request', 'Current password is incorrect.'), 400)));
      await expectLater(
          repo.changePassword(
              currentPassword: 'old-pass', newPassword: 'NewPassword1!'),
          throwsA(isA<Failure>()
              .having((f) => f.message, 'message', contains('incorrect'))));
      expect(jsonDecode(requests.single.body),
          {'current_password': 'old-pass', 'new_password': 'NewPassword1!'});
      expect(requests.length, 1);
    });
  });

  test('Retry-After: seconds or an HTTP date', () {
    final now = DateTime.utc(2026, 12, 9, 10);
    expect(ApiClient.parseRetryAfter('120'), const Duration(seconds: 120));
    expect(
        ApiClient.parseRetryAfter('Wed, 09 Dec 2026 10:00:30 GMT', now: now),
        const Duration(seconds: 30));
    expect(ApiClient.parseRetryAfter('soon'), isNull);
    expect(ApiClient.parseRetryAfter(null), isNull);
  });

  group('AI assistant', () {
    ChatMessage msg(ChatRole role, String text) => ChatMessage(
        id: text, role: role, text: text, createdAt: DateTime(2026));

    test('request body; reply with source and verification', () async {
      final svc = ApiAiAssistantService(client((_) => http.Response(
          '{"text":"It is in service.","follow_ups":["When was it serviced?"],'
          '"source_type":"general_knowledge","data_available":true,'
          '"verification":{"outcome":"REVIEW_REQUIRED","checked":true,'
          '"rule_ids":[],"checks_evaluated":3,"policy_version":"1"}}',
          200)));
      final reply = await svc.ask(AiRequest(
        question: '  status? ',
        deviceId: 'd-1',
        history: [msg(ChatRole.user, 'hi'), msg(ChatRole.assistant, 'hello')],
      ));
      final body = jsonDecode(requests.single.body) as Map;
      expect(requests.single.url.path, '/api/v1/ai/chat');
      expect(body['question'], 'status?');
      expect(body['structured_notice'], isTrue);
      expect(body['device_id'], 'd-1');
      expect(body['history'], [
        {'role': 'user', 'text': 'hi'},
        {'role': 'assistant', 'text': 'hello'},
      ]);
      expect(reply.followUps, ['When was it serviced?']);
      expect(reply.source, AiSource.generalKnowledge);
      expect(reply.needsReview, isTrue);
    });

    test('older backend without verification still parses', () {
      final r = aiReplyFromJson({
        'text': 'No data.',
        'follow_ups': [],
        'source_type': 'unavailable',
        'data_available': false,
      });
      expect(r.needsReview, isTrue); // no status is never a verified answer
      expect(r.dataAvailable, isFalse);
      expect(r.source, AiSource.unavailable);
    });

    test('history is capped to 20 messages of 4000 characters', () {
      final long = 'x' * 5000;
      final h = historyToApi([
        for (var i = 0; i < 30; i++) msg(ChatRole.user, '$i$long'),
      ]);
      expect(h.length, 20);
      expect(h.first['text']!.startsWith('10'), isTrue);
      expect(h.every((m) => m['text']!.length == 4000), isTrue);
    });

    test('503 ai_unavailable is not retried', () async {
      final svc = ApiAiAssistantService(client((_) => http.Response(
          errorJson('ai_unavailable', 'The AI assistant is not available.'),
          503)));
      await expectLater(svc.ask(const AiRequest(question: 'q')),
          throwsA(isA<Failure>().having((f) => f.code, 'code', 'ai_unavailable')));
      expect(requests.length, 1);
    });
  });
}
