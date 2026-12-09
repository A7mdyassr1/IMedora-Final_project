import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/quality/domain/quality.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';
const _mona = TicketPerson(
    id: '11111111-1111-1111-1111-111111111113',
    name: 'Eng. Mona Adel',
    role: 'biomedical_engineer');
const _omar = TicketPerson(
    id: '11111111-1111-1111-1111-111111111112',
    name: 'Omar Hassan',
    role: 'technician');

/// Demo-mode rules for QA, risk and device writes (mirror of the server).
void main() {
  group('QA and risk', () {
    late MockQualityRepository quality;
    setUp(() => quality = MockQualityRepository()..currentUser = () => _mona);

    test('pending check gets its result once; a final one cannot change',
        () async {
      final r = await quality.createQa(const NewQaRecord(
          deviceId: _dev1, recordType: QaRecordType.inspection));
      expect(r.status, QaStatus.pending);
      expect(r.performedBy.name, 'Eng. Mona Adel');
      final done = await quality.recordQaResult(r.id,
          status: QaStatus.fail, findings: 'Alarm too quiet');
      expect(done.status, QaStatus.fail);
      expect(done.findings, 'Alarm too quiet');
      await expectLater(
          quality.recordQaResult(r.id, status: QaStatus.pass),
          throwsA(isA<ConflictFailure>().having(
              (f) => f.code, 'code', 'invalid_qa_status_transition')));
      // findings and due date stay correctable on a final record
      final later = DateTime.now().add(const Duration(days: 30));
      final corrected = await quality.recordQaResult(r.id, nextDueDate: later);
      expect(corrected.nextDueDate, isNotNull);
      final list = await quality.getDeviceQaRecords(_dev1);
      expect(list.items.first.id, r.id);
    });

    test('next due date in the past: 422 on next_due_date', () async {
      await expectLater(
        quality.createQa(NewQaRecord(
            deviceId: _dev1,
            recordType: QaRecordType.calibration,
            nextDueDate: DateTime.now().subtract(const Duration(days: 2)))),
        throwsA(isA<ValidationFailure>()
            .having((f) => f.fieldErrors.keys, 'fields', ['next_due_date'])),
      );
    });

    test('risk: create then correct the level', () async {
      final r = await quality.createRisk(_dev1, RiskLevel.critical,
          notes: ' Only unit ');
      expect(r.notes, 'Only unit');
      final c = await quality.correctRisk(r.id, level: RiskLevel.medium);
      expect(c.riskLevel, RiskLevel.medium);
      expect(c.notes, 'Only unit');
    });

    test('technician: every QA / risk write is 403', () async {
      quality.currentUser = () => _omar;
      expect(
          quality.createQa(const NewQaRecord(
              deviceId: _dev1, recordType: QaRecordType.compliance)),
          throwsA(isA<ForbiddenFailure>()));
      expect(quality.createRisk(_dev1, RiskLevel.low),
          throwsA(isA<ForbiddenFailure>()));
      expect(quality.correctRisk('risk-1', level: RiskLevel.low),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('unknown ids: 404', () async {
      expect(quality.recordQaResult('nope', status: QaStatus.pass),
          throwsA(isA<NotFoundFailure>()));
      expect(quality.correctRisk('nope', level: RiskLevel.low),
          throwsA(isA<NotFoundFailure>()));
    });
  });

  group('device status and documents', () {
    late MockDeviceRepository devices;
    setUp(() =>
        devices = MockDeviceRepository()..currentRole = () => 'biomedical_engineer');

    test('engineer changes the status', () async {
      final d = await devices.updateStatus(_dev1, DeviceStatus.outOfService);
      expect(d.status, DeviceStatus.outOfService);
      expect((await devices.getById(_dev1)).status, DeviceStatus.outOfService);
    });

    test('technician: 403; unknown device: 404', () async {
      devices.currentRole = () => 'technician';
      await expectLater(devices.updateStatus(_dev1, DeviceStatus.active),
          throwsA(isA<ForbiddenFailure>()));
      await expectLater(devices.uploadDeviceDocument(_dev1, 'manual.jpg'),
          throwsA(isA<ForbiddenFailure>()));
      devices.currentRole = () => 'admin';
      expect(devices.updateStatus('nope', DeviceStatus.active),
          throwsA(isA<NotFoundFailure>()));
    });

    test('documents: add, list, delete; at most 20', () async {
      final a = await devices.uploadDeviceDocument(_dev1, r'C:\tmp\manual.png');
      expect(a.fileName, 'manual.png');
      expect((await devices.getDeviceDocuments(_dev1)).single.id, a.id);
      await devices.deleteDeviceDocument(a.id);
      expect(await devices.getDeviceDocuments(_dev1), isEmpty);
      for (var i = 0; i < 20; i++) {
        await devices.uploadDeviceDocument(_dev1, 'p$i.jpg');
      }
      expect(
          devices.uploadDeviceDocument(_dev1, 'p21.jpg'),
          throwsA(isA<ConflictFailure>()
              .having((f) => f.code, 'code', 'attachment_limit_reached')));
    });

    test('department user cannot read device documents (403)', () async {
      devices.currentRole = () => 'department_user';
      expect(devices.getDeviceDocuments(_dev1), throwsA(isA<ForbiddenFailure>()));
    });
  });
}
