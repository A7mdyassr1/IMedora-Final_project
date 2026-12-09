import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_repository.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

void main() {
  late List<http.Request> requests;

  ApiTicketRepository build(http.Response Function(http.Request) handler) {
    requests = [];
    final api = ApiClient(
      baseUrl: 'http://host:8000/api/v1',
      tokenStorage: MemoryTokenStorage(),
      httpClient: MockClient((req) async {
        requests.add(req);
        return handler(req);
      }),
      retryBaseDelay: Duration.zero,
    );
    return ApiTicketRepository(api);
  }

  test('create sends the category label and maps the ticket', () async {
    final repo = build((_) => http.Response(ticketDetailJson, 201));
    final t = await repo.createTicket(const NewTicketRequest(
      deviceId: 'd-1',
      category: ProblemCategory.powerIssue,
      description: ' Does not turn on. ',
      priority: TicketPriority.high,
    ));

    final req = requests.single;
    expect(req.method, 'POST');
    expect(req.url.path, '/api/v1/tickets');
    expect(jsonDecode(req.body), {
      'device_id': 'd-1',
      'category': 'Power issue',
      'description': 'Does not turn on.',
      'priority': 'high',
    });
    expect(t.number, 'TCK-2026-0042');
    expect(t.category, ProblemCategory.powerIssue);
    expect(t.deviceCode, 'ICU-VENT-001');
    expect(t.reportedBy?.id, 'u-1');
  });

  test('create without priority leaves it to the server', () async {
    final repo = build((_) => http.Response(ticketDetailJson, 201));
    await repo.createTicket(const NewTicketRequest(
      deviceId: 'd-1',
      category: ProblemCategory.other,
      description: 'Something is wrong',
    ));
    expect(
        (jsonDecode(requests.single.body) as Map).containsKey('priority'),
        isFalse);
  });

  test('a failed create is not retried', () async {
    final repo = build((_) => http.Response('', 503));
    await expectLater(
      repo.createTicket(const NewTicketRequest(
        deviceId: 'd-1',
        category: ProblemCategory.other,
        description: 'Something is wrong',
      )),
      throwsA(isA<Failure>()),
    );
    expect(requests, hasLength(1));
  });

  group('photo upload', () {
    late File photo;
    setUp(() async {
      final dir = await Directory.systemTemp.createTemp('imedora_test');
      photo = File('${dir.path}/p.jpg')..writeAsBytesSync([0xFF, 0xD8, 0xFF]);
    });

    test('sends multipart field "file" and maps the attachment', () async {
      final repo = build((_) => http.Response(attachmentJson, 201));
      final a = await repo.uploadTicketPhoto('t-1', photo.path);

      final req = requests.single;
      expect(req.method, 'POST');
      expect(req.url.path, '/api/v1/tickets/t-1/attachments');
      expect(req.headers['content-type'], startsWith('multipart/form-data'));
      expect(utf8.decode(req.bodyBytes, allowMalformed: true),
          contains('name="file"'));
      expect(a.fileUrl, 'http://host:8000/api/v1/attachments/a-2/file');
    });

    test('4th photo: ConflictFailure attachment_limit_reached, no retry',
        () async {
      final repo = build((_) => http.Response(
          errorJson('attachment_limit_reached', 'At most 3 photos.'), 409));
      await expectLater(
        repo.uploadTicketPhoto('t-1', photo.path),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'attachment_limit_reached')),
      );
      expect(requests, hasLength(1));
    });
  });

  test('mine lists one page of 100', () async {
    final repo = build((_) => http.Response(
        '{"items": [$ticketDetailJson], "total": 1, "page": 1, "page_size": 100}',
        200));
    final list = await repo.getMyTickets();
    expect(requests.single.url.path, '/api/v1/tickets/mine');
    expect(requests.single.url.queryParameters['page_size'], '100');
    expect(list.single.id, 't-1');
  });

  test('device tickets use the device path', () async {
    final repo = build((_) => http.Response(
        '{"items": [], "total": 0, "page": 1, "page_size": 100}', 200));
    final list = await repo.getTicketsForDevice('d-1');
    expect(requests.single.url.path, '/api/v1/devices/d-1/tickets');
    expect(list, isEmpty);
  });

  test('details map the timeline and absolute photo URLs', () async {
    final repo = build((_) => http.Response(ticketDetailJson, 200));
    final t = await repo.getTicketById('t-1');

    expect(requests.single.url.path, '/api/v1/tickets/t-1');
    expect(t.updates.single.actor, 'Sara Nabil');
    expect(t.updates.single.status, TicketStatus.open);
    expect(t.attachments.single.fileUrl,
        'http://host:8000/api/v1/attachments/a-1/file');
    expect(t.attachments.single.sizeBytes, 2048);
    expect(t.canBeCancelledByReporter('u-1'), isTrue);
    expect(t.canBeCancelledByReporter('u-2'), isFalse);
  });

  test('details 404: NotFoundFailure', () async {
    final repo = build((_) =>
        http.Response(errorJson('not_found', 'Ticket not found.'), 404));
    expect(() => repo.getTicketById('x'), throwsA(isA<NotFoundFailure>()));
  });

  test('cancel PATCHes status cancelled', () async {
    final repo = build((_) => http.Response(
        ticketDetailJson.replaceFirst('"status": "open"', '"status": "cancelled"'),
        200));
    final t = await repo.cancelTicket('t-1');
    final req = requests.single;
    expect(req.method, 'PATCH');
    expect(req.url.path, '/api/v1/tickets/t-1/status');
    expect(jsonDecode(req.body), {'status': 'cancelled'});
    expect(t.status, TicketStatus.cancelled);
  });

  test('cancel after assignment: 409 ConflictFailure', () async {
    final repo = build((_) => http.Response(
        errorJson('invalid_status_transition', 'Cannot cancel.'), 409));
    expect(() => repo.cancelTicket('t-1'), throwsA(isA<ConflictFailure>()));
  });
}
