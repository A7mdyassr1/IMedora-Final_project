import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/devices/data/api_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

void main() {
  late List<http.Request> requests;

  ApiDeviceRepository build(http.Response Function(http.Request) handler) {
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
    return ApiDeviceRepository(api);
  }

  test('QR lookup maps the full device', () async {
    final repo = build((_) => http.Response(deviceFullJson, 200));
    final d = await repo.getByQrIdentifier('QR-ICU-VENT-001');

    expect(requests.single.url.path, '/api/v1/devices/qr/QR-ICU-VENT-001');
    expect(d.isLimited, isFalse);
    expect(d.status, DeviceStatus.underMaintenance);
    expect(d.criticality, DeviceCriticality.critical);
    expect(d.currentRiskLevel, RiskLevel.high);
    expect(d.serialNumber, 'SN-123');
    expect(d.manufacturer, 'Draeger');
    expect(d.department, 'ICU');
    expect(d.nextMaintenanceDueDate, DateTime(2026, 12, 20));
  });

  test('QR lookup: limited view and encoded identifier', () async {
    final repo = build((_) => http.Response(deviceLimitedJson, 200));
    final d = await repo.getByQrIdentifier('QR LAB/2');

    expect(requests.single.url.toString(),
        'http://host:8000/api/v1/devices/qr/QR%20LAB%2F2');
    expect(d.isLimited, isTrue);
    expect(d.criticality, isNull);
    expect(d.serialNumber, isNull);
    expect(d.department, 'Laboratory');
  });

  test('unknown QR: NotFoundFailure', () async {
    final repo = build((_) =>
        http.Response(errorJson('not_found', 'Device not found.'), 404));
    expect(() => repo.getByQrIdentifier('nope'),
        throwsA(isA<NotFoundFailure>()));
  });

  test('user without a department: ForbiddenFailure with its code', () async {
    final repo = build((_) => http.Response(
        errorJson('department_required', 'Your account has no department.'),
        403));
    expect(
      () => repo.getByQrIdentifier('QR-1'),
      throwsA(isA<ForbiddenFailure>()
          .having((f) => f.code, 'code', 'department_required')),
    );
  });

  test('search sends q, page and page_size and reads the page', () async {
    final repo = build(
        (_) => http.Response(devicePageJson(total: 41, page: 2), 200));
    final r = await repo.searchDevices(query: 'vent', page: 2, pageSize: 20);

    final q = requests.single.url.queryParameters;
    expect(requests.single.url.path, '/api/v1/devices');
    expect(q['q'], 'vent');
    expect(q['page'], '2');
    expect(q['page_size'], '20');
    expect(r.items.single.name, 'ICU Ventilator 1');
    expect(r.total, 41);
    expect(r.hasMore, isTrue);
  });

  test('search without a query sends no q', () async {
    final repo = build((_) => http.Response(devicePageJson(), 200));
    await repo.searchDevices();
    expect(requests.single.url.queryParameters.containsKey('q'), isFalse);
  });
}
