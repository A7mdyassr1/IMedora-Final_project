import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/devices/data/api_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device.dart';
import 'package:imedora_mobile/features/maintenance/data/api_maintenance_repository.dart';
import 'package:imedora_mobile/features/quality/data/api_quality_repository.dart';
import 'package:imedora_mobile/features/quality/domain/quality.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_workflow_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

/// Checkpoint 3b: engineer / administrator calls (approved prompt §5.4).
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

  http.Response ok(String body, [int status = 200]) =>
      http.Response(body, status);

  group('triage and assignment', () {
    test('triage sends repeated status / priority filters and q', () async {
      final repo = ApiTicketWorkflowRepository(
          client((_) => ok(pageOf(ticketDetailJson))));
      await repo.getTriage(
        statuses: const [TicketStatus.open, TicketStatus.waitingForParts],
        priorities: const [TicketPriority.critical],
        query: '  pump ',
      );
      final url = requests.single.url;
      expect(url.path, '/api/v1/tickets');
      expect(url.queryParametersAll['status'], ['open', 'waiting_for_parts']);
      expect(url.queryParametersAll['priority'], ['critical']);
      expect(url.queryParameters['q'], 'pump');
    });

    test('triage without filters sends none', () async {
      final repo = ApiTicketWorkflowRepository(
          client((_) => ok(pageOf(ticketDetailJson))));
      await repo.getTriage();
      final q = requests.single.url.queryParameters;
      expect(q.containsKey('status'), isFalse);
      expect(q.containsKey('priority'), isFalse);
      expect(q.containsKey('q'), isFalse);
    });

    test('staff: hospital of the ticket, least busy first', () async {
      final repo = ApiTicketWorkflowRepository(
          client((_) => ok(pageOf(staffMemberJson))));
      final page = await repo.getStaff(hospitalId: 'h-1');
      final url = requests.single.url;
      expect(url.path, '/api/v1/staff');
      expect(url.queryParameters['hospital_id'], 'h-1');
      expect(url.queryParameters['sort'], 'workload');
      final s = page.items.single;
      expect(s.fullName, 'Karim Nabil');
      expect(s.openAssignments, 2);
      expect(s.roleLabel, 'Technician');
    });

    test('staff list for a technician: 403', () async {
      final repo = ApiTicketWorkflowRepository(client(
          (_) => ok(errorJson('forbidden', 'Not allowed.'), 403)));
      expect(repo.getStaff(), throwsA(isA<ForbiddenFailure>()));
    });

    test('engineer assigns someone else: POST with their id, once', () async {
      final repo = ApiTicketWorkflowRepository(client((_) => ok('', 502)));
      await expectLater(repo.assign('t-1', 'u-7'), throwsA(isA<Failure>()));
      expect(requests, hasLength(1));
      expect(jsonDecode(requests.single.body), {'user_id': 'u-7'});
    });

    test('priority = PATCH /tickets/{id} {priority}', () async {
      final repo =
          ApiTicketWorkflowRepository(client((_) => ok(ticketDetailJson)));
      await repo.changePriority('t-1', TicketPriority.critical);
      expect(requests.single.method, 'PATCH');
      expect(requests.single.url.path, '/api/v1/tickets/t-1');
      expect(jsonDecode(requests.single.body), {'priority': 'critical'});
    });

    test('priority of a closed ticket: 409', () async {
      final repo = ApiTicketWorkflowRepository(client(
          (_) => ok(errorJson('conflict', 'Ticket is closed.'), 409)));
      expect(repo.changePriority('t-1', TicketPriority.low),
          throwsA(isA<ConflictFailure>()));
    });

    test('close and reopen are status changes', () async {
      final repo =
          ApiTicketWorkflowRepository(client((_) => ok(ticketDetailJson)));
      await repo.changeStatus('t-1', TicketStatus.closed);
      expect(jsonDecode(requests.single.body), {'status': 'closed'});
      await repo.changeStatus('t-1', TicketStatus.inProgress);
      expect(jsonDecode(requests.last.body), {'status': 'in_progress'});
    });
  });

  group('record corrections', () {
    test('correct sends only what changed, in UTC', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(maintenanceRecordJson)));
      await repo.correctRecord('rec-1', description: ' Fixed valve ');
      expect(requests.single.method, 'PATCH');
      expect(requests.single.url.path, '/api/v1/maintenance-records/rec-1');
      expect(jsonDecode(requests.single.body), {'description': 'Fixed valve'});

      await repo.correctRecord('rec-1',
          performedAt: DateTime.utc(2026, 12, 1, 8, 30));
      expect(jsonDecode(requests.last.body),
          {'performed_at': '2026-12-01T08:30:00.000Z'});
    });

    test('the date of a scheduled record: 409', () async {
      final repo = ApiMaintenanceRepository(client((_) => ok(
          errorJson('conflict', 'The work date cannot be changed.'), 409)));
      expect(
          repo.correctRecord('rec-1', performedAt: DateTime(2026, 12, 1)),
          throwsA(isA<ConflictFailure>()));
    });

    test('a technician correcting a record: 403', () async {
      final repo = ApiMaintenanceRepository(client(
          (_) => ok(errorJson('forbidden', 'Engineers only.'), 403)));
      expect(repo.correctRecord('rec-1', description: 'x'),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('part quantity: PATCH with the catalog part id', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(maintenanceRecordJson)));
      await repo.changePartQuantity('rec-1', 'part-3', 4);
      expect(requests.single.method, 'PATCH');
      expect(requests.single.url.path,
          '/api/v1/maintenance-records/rec-1/parts/part-3');
      expect(jsonDecode(requests.single.body), {'quantity': 4});
    });

    test('more than in stock: 409 insufficient_stock, sent once', () async {
      final repo = ApiMaintenanceRepository(client((_) =>
          ok(errorJson('insufficient_stock', 'Not enough.'), 409)));
      await expectLater(
        repo.changePartQuantity('rec-1', 'part-3', 40),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'insufficient_stock')),
      );
      expect(requests, hasLength(1));
    });

    test('remove a part: DELETE', () async {
      final repo =
          ApiMaintenanceRepository(client((_) => ok(maintenanceRecordJson)));
      await repo.removePart('rec-1', 'part-3');
      expect(requests.single.method, 'DELETE');
      expect(requests.single.url.path,
          '/api/v1/maintenance-records/rec-1/parts/part-3');
    });

    test('a part not on the record: 404', () async {
      final repo = ApiMaintenanceRepository(client(
          (_) => ok(errorJson('not_found', 'Not on this record.'), 404)));
      expect(repo.removePart('rec-1', 'part-x'),
          throwsA(isA<NotFoundFailure>()));
    });
  });

  group('devices', () {
    test('status = PATCH {status} with the API name', () async {
      final repo = ApiDeviceRepository(client((_) => ok(deviceFullJson)));
      await repo.updateStatus('d-1', DeviceStatus.underMaintenance);
      expect(requests.single.method, 'PATCH');
      expect(requests.single.url.path, '/api/v1/devices/d-1');
      expect(
          jsonDecode(requests.single.body), {'status': 'under_maintenance'});
    });

    test('decommissioning is never sent', () async {
      final repo = ApiDeviceRepository(client((_) => ok(deviceFullJson)));
      expect(() => repo.updateStatus('d-1', DeviceStatus.decommissioned),
          throwsA(isA<ArgumentError>()));
      expect(requests, isEmpty);
    });

    test('a technician changing the status: 403', () async {
      final repo = ApiDeviceRepository(client(
          (_) => ok(errorJson('forbidden', 'Not allowed.'), 403)));
      expect(repo.updateStatus('d-1', DeviceStatus.outOfService),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('device document: one multipart POST; 21st: 409, sent once',
        () async {
      final dir = await Directory.systemTemp.createTemp('imedora_devdoc');
      final file = File('${dir.path}/manual.jpg')
        ..writeAsBytesSync([0xFF, 0xD8, 0xFF]);
      final repo = ApiDeviceRepository(client((_) =>
          ok(errorJson('attachment_limit_reached', 'At most 20.'), 409)));
      await expectLater(
        repo.uploadDeviceDocument('d-1', file.path),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'attachment_limit_reached')),
      );
      expect(requests, hasLength(1));
      expect(requests.single.url.path, '/api/v1/devices/d-1/attachments');
    });

    test('delete a document: DELETE /attachments/{id}', () async {
      final repo = ApiDeviceRepository(client((_) => ok('', 204)));
      await repo.deleteDeviceDocument('att-1');
      expect(requests.single.method, 'DELETE');
      expect(requests.single.url.path, '/api/v1/attachments/att-1');
    });
  });

  group('QA and risk', () {
    test('new QA check: body with a plain date, optional fields left out',
        () async {
      final repo = ApiQualityRepository(client((_) => ok(qaRecordJson, 201)));
      final r = await repo.createQa(NewQaRecord(
        deviceId: 'd-1',
        recordType: QaRecordType.inspection,
        nextDueDate: DateTime(2027, 6, 8),
      ));
      expect(requests.single.method, 'POST');
      expect(requests.single.url.path, '/api/v1/qa-records');
      expect(jsonDecode(requests.single.body), {
        'device_id': 'd-1',
        'record_type': 'inspection',
        'status': 'pending',
        'next_due_date': '2027-06-08',
      });
      expect(r.status, QaStatus.pending);
    });

    test('QA result: PATCH {status}', () async {
      final repo = ApiQualityRepository(client((_) => ok(qaRecordJson)));
      await repo.recordQaResult('qa-9',
          status: QaStatus.fail, findings: 'Alarm too quiet.');
      expect(requests.single.method, 'PATCH');
      expect(requests.single.url.path, '/api/v1/qa-records/qa-9');
      expect(jsonDecode(requests.single.body),
          {'status': 'fail', 'findings': 'Alarm too quiet.'});
    });

    test('changing a final result: 409 invalid_qa_status_transition', () async {
      final repo = ApiQualityRepository(client((_) => ok(
          errorJson('invalid_qa_status_transition', 'Final.'), 409)));
      expect(
          repo.recordQaResult('qa-9', status: QaStatus.pass),
          throwsA(isA<ConflictFailure>().having(
              (f) => f.code, 'code', 'invalid_qa_status_transition')));
    });

    test('next due date before the check: 422 field error', () async {
      final repo = ApiQualityRepository(client((_) => ok(
          errorJson('validation_error', 'Invalid input.',
              '[{"field": "body.next_due_date", "message": "Too early."}]'),
          422)));
      await expectLater(
        repo.createQa(NewQaRecord(
            deviceId: 'd-1',
            recordType: QaRecordType.calibration,
            nextDueDate: DateTime(2020))),
        throwsA(isA<ValidationFailure>().having(
            (f) => f.fieldErrors['next_due_date'], 'field', 'Too early.')),
      );
    });

    test('new risk assessment, then a correction', () async {
      final repo = ApiQualityRepository(client((_) => ok(riskJson, 201)));
      final r = await repo.createRisk('d-1', RiskLevel.critical,
          notes: ' Single unit in the ward. ');
      expect(requests.single.url.path, '/api/v1/risk-assessments');
      expect(jsonDecode(requests.single.body), {
        'device_id': 'd-1',
        'risk_level': 'critical',
        'notes': 'Single unit in the ward.',
      });
      expect(r.riskLevel, RiskLevel.critical);

      await repo.correctRisk('risk-9', level: RiskLevel.high);
      expect(requests.last.method, 'PATCH');
      expect(requests.last.url.path, '/api/v1/risk-assessments/risk-9');
      expect(jsonDecode(requests.last.body), {'risk_level': 'high'});
    });

    test('two assessments at the same time: 409 duplicate_assessment_time',
        () async {
      final repo = ApiQualityRepository(client((_) => ok(
          errorJson('duplicate_assessment_time', 'Same time.'), 409)));
      expect(
          repo.createRisk('d-1', RiskLevel.low),
          throwsA(isA<ConflictFailure>().having(
              (f) => f.code, 'code', 'duplicate_assessment_time')));
    });

    test('a technician writing QA: 403, not retried', () async {
      final repo = ApiQualityRepository(client(
          (_) => ok(errorJson('forbidden', 'Engineers only.'), 403)));
      await expectLater(
          repo.createQa(const NewQaRecord(
              deviceId: 'd-1', recordType: QaRecordType.compliance)),
          throwsA(isA<ForbiddenFailure>()));
      expect(requests, hasLength(1));
    });
  });
}
