import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/devices/data/api_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device_history.dart';
import 'package:imedora_mobile/features/inventory/data/api_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/api_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance.dart';
import 'package:imedora_mobile/features/quality/data/api_quality_repository.dart';
import 'package:imedora_mobile/features/quality/domain/quality.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_workflow_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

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

  http.Response ok(String body, [int status = 200]) => http.Response(body, status);

  group('ticket workflow', () {
    test('queue asks for open and assigned tickets', () async {
      final repo = ApiTicketWorkflowRepository(
          client((_) => ok(pageOf(ticketDetailJson))));
      final page = await repo.getQueue(page: 2, pageSize: 20);
      final url = requests.single.url;
      expect(url.path, '/api/v1/tickets');
      expect(url.queryParametersAll['status'], ['open', 'assigned']);
      expect(url.queryParameters['page'], '2');
      expect(page.items.single.number, 'TCK-2026-0042');
    });

    test('assigned to me uses assigned_to=me', () async {
      final repo = ApiTicketWorkflowRepository(
          client((_) => ok(pageOf(ticketDetailJson))));
      await repo.getAssignedToMe();
      expect(requests.single.url.queryParameters['assigned_to'], 'me');
    });

    test('take = POST assignments with my id; not retried on 503', () async {
      final repo = ApiTicketWorkflowRepository(client((_) => ok('', 503)));
      await expectLater(repo.assign('t-1', 'u-2'), throwsA(isA<Failure>()));
      expect(requests, hasLength(1));
      expect(requests.single.method, 'POST');
      expect(requests.single.url.path, '/api/v1/tickets/t-1/assignments');
      expect(jsonDecode(requests.single.body), {'user_id': 'u-2'});
    });

    test('taking an already assigned ticket: 409', () async {
      final repo = ApiTicketWorkflowRepository(client(
          (_) => ok(errorJson('conflict', 'Already assigned.'), 409)));
      expect(repo.assign('t-1', 'u-2'), throwsA(isA<ConflictFailure>()));
    });

    test('a technician assigning someone else: 403', () async {
      final repo = ApiTicketWorkflowRepository(client(
          (_) => ok(errorJson('forbidden', 'Only yourself.'), 403)));
      expect(repo.assign('t-1', 'u-9'), throwsA(isA<ForbiddenFailure>()));
    });

    test('leave = DELETE assignments/{me}', () async {
      final repo =
          ApiTicketWorkflowRepository(client((_) => ok(ticketDetailJson)));
      await repo.unassign('t-1', 'u-2');
      expect(requests.single.method, 'DELETE');
      expect(requests.single.url.path, '/api/v1/tickets/t-1/assignments/u-2');
    });

    test('status change sends the API status name', () async {
      final repo =
          ApiTicketWorkflowRepository(client((_) => ok(ticketDetailJson)));
      await repo.changeStatus('t-1', TicketStatus.waitingForParts);
      expect(requests.single.method, 'PATCH');
      expect(requests.single.url.path, '/api/v1/tickets/t-1/status');
      expect(jsonDecode(requests.single.body), {'status': 'waiting_for_parts'});
    });

    test('resolve without a record: 409 maintenance_record_required', () async {
      final repo = ApiTicketWorkflowRepository(client((_) => ok(
          errorJson('maintenance_record_required', 'Record the work first.'),
          409)));
      expect(
        repo.changeStatus('t-1', TicketStatus.resolved),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'maintenance_record_required')),
      );
    });

    test('invalid transition: 409 with allowed targets in details', () async {
      final repo = ApiTicketWorkflowRepository(client((_) => ok(
          errorJson('invalid_status_transition', 'Not allowed.',
              '[{"from": "open", "to": "resolved", "allowed": ["cancelled"]}]'),
          409)));
      expect(
        repo.changeStatus('t-1', TicketStatus.resolved),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'invalid_status_transition')
            .having((f) => f.details, 'details', isA<List>())),
      );
    });

    test('a technician cancelling another user\'s ticket: 403', () async {
      final repo = ApiTicketWorkflowRepository(client(
          (_) => ok(errorJson('forbidden', 'Not allowed.'), 403)));
      expect(repo.changeStatus('t-1', TicketStatus.cancelled),
          throwsA(isA<ForbiddenFailure>()));
    });
  });

  group('maintenance', () {
    test('types are a plain array', () async {
      final repo = ApiMaintenanceRepository(client((_) => ok(
          '[{"id": "type-1", "name": "preventive"}, {"id": "type-2", "name": "corrective"}]')));
      final types = await repo.getTypes();
      expect(types.map((t) => t.label), ['Preventive', 'Corrective']);
    });

    test('record work sends one body with parts, in UTC', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(maintenanceRecordJson, 201)));
      final r = await repo.createRecord(NewMaintenanceRecord(
        deviceId: 'd-1',
        maintenanceTypeId: 'type-2',
        description: ' Replaced the power supply. ',
        performedAt: DateTime.utc(2026, 12, 2, 9, 30),
        ticketId: 't-1',
        parts: const [PartUse(partId: 'p-1', quantity: 1)],
      ));
      expect(requests.single.url.path, '/api/v1/maintenance-records');
      expect(jsonDecode(requests.single.body), {
        'device_id': 'd-1',
        'maintenance_type_id': 'type-2',
        'description': 'Replaced the power supply.',
        'performed_at': '2026-12-02T09:30:00.000Z',
        'ticket_id': 't-1',
        'parts': [
          {'part_id': 'p-1', 'quantity': 1}
        ],
      });
      expect(r.ticketNumber, 'TKT-0000002A');
      expect(r.performedBy.name, 'Omar Hassan');
      expect(r.parts.single.part.partNumber, 'PN-PSU-016');
      expect(r.type.name, 'corrective');
    });

    test('optional fields are left out', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(maintenanceRecordJson, 201)));
      await repo.createRecord(const NewMaintenanceRecord(
          deviceId: 'd-1', maintenanceTypeId: 'type-1', description: 'x'));
      expect((jsonDecode(requests.single.body) as Map).keys,
          unorderedEquals(['device_id', 'maintenance_type_id', 'description']));
    });

    for (final code in ['insufficient_stock', 'part_not_stocked']) {
      test('409 $code: ConflictFailure, sent once', () async {
        final repo = ApiMaintenanceRepository(client((_) => ok(
            errorJson(code, 'Stock problem.',
                '[{"part_id": "p-1", "available": 0, "requested": 1}]'),
            409)));
        await expectLater(
          repo.createRecord(const NewMaintenanceRecord(
              deviceId: 'd-1',
              maintenanceTypeId: 'type-2',
              description: 'x',
              parts: [PartUse(partId: 'p-1', quantity: 1)])),
          throwsA(isA<ConflictFailure>().having((f) => f.code, 'code', code)),
        );
        expect(requests, hasLength(1));
      });
    }

    test('recording work on a ticket I am not assigned to: 403', () async {
      final repo = ApiMaintenanceRepository(client(
          (_) => ok(errorJson('forbidden', 'Not an assignee.'), 403)));
      expect(
          repo.createRecord(const NewMaintenanceRecord(
              deviceId: 'd-1',
              maintenanceTypeId: 'type-2',
              description: 'x',
              ticketId: 't-1')),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('422 maps to field errors', () async {
      final repo = ApiMaintenanceRepository(client((_) => ok(
          errorJson('validation_error', 'Invalid input.',
              '[{"field": "body.description", "message": "Too long"}]'),
          422)));
      expect(
        repo.createRecord(const NewMaintenanceRecord(
            deviceId: 'd-1', maintenanceTypeId: 'type-2', description: 'x')),
        throwsA(isA<ValidationFailure>().having(
            (f) => f.fieldErrors, 'fields', {'description': 'Too long'})),
      );
    });

    test('add a part to a record', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(maintenanceRecordJson, 201)));
      await repo.addPart('rec-1', const PartUse(partId: 'p-1', quantity: 2));
      expect(requests.single.url.path, '/api/v1/maintenance-records/rec-1/parts');
      expect(jsonDecode(requests.single.body), {'part_id': 'p-1', 'quantity': 2});
    });

    test('records of a ticket (to check before resolving)', () async {
      final repo = ApiMaintenanceRepository(
          client((_) => ok(pageOf(maintenanceRecordJson))));
      final page = await repo.listRecords(ticketId: 't-1', pageSize: 1);
      expect(requests.single.url.queryParameters['ticket_id'], 't-1');
      expect(requests.single.url.queryParameters.containsKey('device_id'),
          isFalse);
      expect(page.total, 1);
    });

    test('due schedules: due_before as a date', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(pageOf(scheduleJson))));
      final page = await repo.getDueSchedules(dueBefore: DateTime(2027, 1, 7));
      expect(requests.single.url.path, '/api/v1/maintenance-schedules');
      expect(requests.single.url.queryParameters['due_before'], '2027-01-07');
      final s = page.items.single;
      expect(s.isOverdue, isTrue);
      expect(s.nextDueDate, DateTime(2026, 12, 5));
      expect(s.type.name, 'preventive');
    });

    test('overdue only', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(pageOf(scheduleJson))));
      await repo.getDueSchedules(overdueOnly: true);
      expect(requests.single.url.queryParameters['overdue'], 'true');
    });

    test('a 21st record document: 409 attachment_limit_reached, sent once',
        () async {
      final dir = await Directory.systemTemp.createTemp('imedora_doc');
      final file = File('${dir.path}/report.jpg')
        ..writeAsBytesSync([0xFF, 0xD8, 0xFF]);
      final repo = ApiMaintenanceRepository(client((_) => ok(
          errorJson('attachment_limit_reached', 'At most 20.'), 409)));
      await expectLater(
        repo.uploadRecordDocument('rec-1', file.path),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'attachment_limit_reached')),
      );
      expect(requests, hasLength(1));
      expect(requests.single.url.path,
          '/api/v1/maintenance-records/rec-1/attachments');
    });
  });

  test('stock search passes the device hospital', () async {
    final repo = ApiInventoryRepository(client((_) => ok(pageOf(inventoryJson))));
    final page = await repo.searchStock(hospitalId: 'h-1', query: 'psu');
    final q = requests.single.url.queryParameters;
    expect(requests.single.url.path, '/api/v1/inventory');
    expect(q['hospital_id'], 'h-1');
    expect(q['q'], 'psu');
    final s = page.items.single;
    expect(s.quantityOnHand, 3);
    expect(s.isLowStock, isTrue);
    expect(s.part.unit, 'piece');
    expect(s.hospitalName, 'Cairo Medical Center - Main Campus');
  });

  test('QA due list keeps due status and days', () async {
    final repo = ApiQualityRepository(client((_) => ok(qaDueListJson)));
    final page = await repo.getDueQa(withinDays: 30);
    expect(requests.single.url.path, '/api/v1/qa-records/due');
    expect(requests.single.url.queryParameters['within_days'], '30');
    expect(requests.single.url.queryParameters['include_overdue'], 'true');
    final r = page.items.single;
    expect(r.recordType, QaRecordType.calibration);
    expect(r.status, QaStatus.pass);
    expect(r.isOverdue, isTrue);
    expect(r.daysUntilDue, -7);
  });

  test('a department user asking for QA data: 403', () async {
    final repo = ApiQualityRepository(
        client((_) => ok(errorJson('forbidden', 'Staff only.'), 403)));
    expect(repo.getDueQa(), throwsA(isA<ForbiddenFailure>()));
  });

  test('device history maps each entry type', () async {
    final repo = ApiDeviceRepository(client((_) => ok('''
{"items": [
  {"type": "maintenance_record", "at": "2026-12-02T09:30:00Z",
   "maintenance_record": {"id": "rec-1", "maintenance_type": "corrective",
     "performed_by": {"id": "u-2", "name": "Omar Hassan", "role": "technician"},
     "ticket_id": "t-1", "ticket_number": "TKT-1", "parts_count": 2}},
  {"type": "ticket_reported", "at": "2026-12-01T10:00:00Z",
   "ticket": {"id": "t-1", "number": "TKT-1", "priority": "high", "status": "in_progress",
     "reported_by": {"id": null, "name": "Department user", "role": "department_user"}}},
  {"type": "qa_record", "at": "2026-06-01T10:00:00Z",
   "qa_record": {"id": "qa-1", "record_type": "calibration", "status": "pass",
     "next_due_date": "2026-12-01",
     "performed_by": {"id": "u-3", "name": "Mona Adel", "role": "biomedical_engineer"}}}
], "total": 3, "page": 1, "page_size": 20}''')));
    final page = await repo.getDeviceHistory('d-1');
    expect(requests.single.url.path, '/api/v1/devices/d-1/history');
    final [rec, ticket, qa] = page.items;
    expect(rec.type, DeviceHistoryType.maintenanceRecord);
    expect(rec.title, 'Corrective maintenance');
    expect(rec.subtitle, 'Omar Hassan - 2 parts - TKT-1');
    expect(rec.maintenanceRecordId, 'rec-1');
    expect(ticket.title, 'Ticket TKT-1 reported');
    expect(ticket.subtitle, 'In Progress - Department user');
    expect(ticket.ticketId, 't-1');
    expect(qa.title, 'Calibration QA: Pass');
  });

  test('device documents are a plain array with absolute URLs', () async {
    final repo = ApiDeviceRepository(client((_) => ok('[$attachmentJson]')));
    final docs = await repo.getDeviceDocuments('d-1');
    expect(requests.single.url.path, '/api/v1/devices/d-1/attachments');
    expect(docs.single.fileUrl, 'http://host:8000/api/v1/attachments/a-2/file');
  });
}
