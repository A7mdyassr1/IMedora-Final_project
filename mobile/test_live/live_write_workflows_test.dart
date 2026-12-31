// Live WRITE workflows through the app's real screens (typing, picking and
// tapping) against the RUNNING local backend. Creates synthetic records marked
// with [_mark]; every step first looks whether its record exists, so running
// the file again writes nothing twice.
//
// Only runs with IMEDORA_LIVE_WRITE=yes and the demo accounts in the
// environment (see live_roles_test.dart). Never against real data.
@Tags(['live'])
library;

import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/ai_assistant/data/api_ai_assistant_service.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/api_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device.dart';
import 'package:imedora_mobile/features/inventory/data/api_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/api_maintenance_repository.dart';
import 'package:imedora_mobile/features/notifications/data/api_notification_repository.dart';
import 'package:imedora_mobile/features/profile/domain/app_settings.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/quality/data/api_quality_repository.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_workflow_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

import '../test/test_fakes.dart';

const _device = 'Demo Bedside Monitor 2';
const _code = 'DEMO-MON-02';
final _env = Platform.environment;

/// A new marker (IMEDORA_LIVE_MARK) makes a fresh run on a throwaway copy.
final _mark = '[SYNTHETIC DEMO] ${_env['IMEDORA_LIVE_MARK'] ?? 'WF-20261224'}';
final _base = _env['IMEDORA_LIVE_BASE_URL'] ?? 'http://127.0.0.1:8000/api/v1';

void _log(String s) => stdout.writeln('WF | $s');

/// Reports method, path and status of every write. Never bodies or headers.
class _Recorder extends http.BaseClient {
  final _inner = IOClient(HttpClient());
  final writes = <String>[];
  @override
  Future<http.StreamedResponse> send(http.BaseRequest r) async {
    // All socket work runs in the root zone and the body is read there: a
    // connection opened under the test's fake clock would stall when reused.
    final body = await r.finalize().toBytes();
    final (res, bytes) = await Zone.root.run(() async {
      final copy = http.Request(r.method, r.url)
        ..headers.addAll(r.headers)
        ..bodyBytes = body;
      final x = await _inner.send(copy);
      return (x, await x.stream.toBytes());
    });
    if (r.method != 'GET' && !r.url.path.endsWith('/auth/login')) {
      final line = '${r.method} ${r.url.path.replaceFirst('/api/v1', '')} -> ${res.statusCode}';
      writes.add(line);
      _log('  API $line');
    }
    return http.StreamedResponse(Stream.value(bytes), res.statusCode,
        contentLength: bytes.length, request: r, headers: res.headers, reasonPhrase: res.reasonPhrase);
  }
}

class _App {
  _App(this.t, this.role);
  final WidgetTester t;
  final String role;
  final rec = _Recorder();
  final storage = MemoryTokenStorage();
  late final api = ApiClient(baseUrl: _base, tokenStorage: storage, httpClient: rec);
  late final auth = AuthController(ApiAuthRepository(api), storage, sessionEnded: api.sessionEnded);
  late final devices = ApiDeviceRepository(api);
  late final tickets = ApiTicketRepository(api);
  late final workflow = ApiTicketWorkflowRepository(api);
  late final maintenance = ApiMaintenanceRepository(api);
  late final quality = ApiQualityRepository(api);
  late final stock = ApiInventoryRepository(api);

  Future<T> net<T>(Future<T> Function() f) async => (await t.runAsync(f)) as T;

  Future<void> wait([int ms = 400]) async {
    final sw = Stopwatch()..start();
    while (sw.elapsedMilliseconds < ms) {
      await t.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 40)));
      await t.pump(const Duration(milliseconds: 40));
    }
  }

  Future<void> see(Finder f, String what, {int ms = 8000}) async {
    final sw = Stopwatch()..start();
    while (f.evaluate().isEmpty && sw.elapsedMilliseconds < ms) {
      await wait(80);
    }
    if (f.evaluate().isEmpty) {
      final texts = t.widgetList<Text>(find.byType(Text)).map((x) => x.data ?? '').where((s) => s.isNotEmpty);
      fail('$what not on screen. Texts: ${texts.take(40).join(' | ')}');
    }
  }

  Future<void> tap(Finder f, String what) async {
    await see(f, what);
    await wait(350); // let animations end
    await t.ensureVisible(f);
    await t.pump();
    await t.tap(f);
    await wait(350);
  }

  /// Selects a tab of the technical file and checks it is the one shown.
  Future<void> tab(String label, int index) async {
    await tap(find.widgetWithText(Tab, label), '$label tab');
    await wait(400);
    final bar = t.widget<TabBarView>(find.byType(TabBarView));
    final c = bar.controller ?? DefaultTabController.of(t.element(find.byType(TabBarView)));
    expect(c.index, index, reason: '$label tab selected');
  }

  Future<void> go(String loc) async {
    GoRouter.of(t.element(find.byType(Scaffold).first)).go(loc);
    await wait(500);
  }

  Future<void> start() async {
    t.view.physicalSize = const Size(412, 2200);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    final settings = SettingsController(MemorySettingsRepository());
    await settings.setLanguage(AppLanguage.en);
    await t.pumpWidget(ImedoraApp(
      authController: auth,
      deviceRepository: devices,
      ticketRepository: tickets,
      notificationRepository: ApiNotificationRepository(api),
      aiAssistantService: ApiAiAssistantService(api),
      settingsController: settings,
      ticketWorkflowRepository: workflow,
      maintenanceRepository: maintenance,
      inventoryRepository: stock,
      qualityRepository: quality,
    ));
    await t.pump();
    final u = role.toUpperCase();
    await t.enterText(find.byType(TextFormField).at(0), _env['IMEDORA_DEMO_EMAIL_$u']!);
    await t.enterText(find.byType(TextFormField).at(1), _env['IMEDORA_DEMO_PASSWORD_$u']!);
    await t.tap(find.byType(FilledButton).first);
    final sw = Stopwatch()..start();
    while (!auth.isAuthenticated && sw.elapsed.inSeconds < 10) {
      await wait(80);
    }
    expect(auth.isAuthenticated, isTrue);
    expect(auth.user!.role, role);
    await wait();
  }

  Future<void> stop() async {
    expect(t.takeException(), isNull);
    await t.runAsync(auth.logout);
    await wait(200);
    await t.pumpWidget(const SizedBox());
    await t.pump(const Duration(minutes: 3));
    auth.dispose();
  }

  Future<Device> device() async =>
      (await net(() => devices.searchDevices(query: _code))).items.single;

  Future<Ticket?> ticket() async {
    final d = await device();
    final all = await net(() => tickets.getTicketsForDevice(d.id));
    final mine = all.where((x) => x.description.contains(_mark)).toList();
    expect(mine.length, lessThan(2), reason: 'duplicate workflow ticket');
    return mine.isEmpty ? null : await net(() => tickets.getTicketById(mine.single.id));
  }

  /// A refused call. Chosen so that it would change nothing even if allowed.
  Future<void> refused(String what, Future<Object?> Function() call) async {
    final code = await net(() async {
      try {
        await call();
        return 200;
      } on Failure catch (f) {
        return f.statusCode ?? -1;
      }
    });
    _log('  $role: $what -> $code');
    expect(code, 403, reason: what);
  }
}

Finder _button(String label) => find.ancestor(
    of: find.text(label), matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));
Finder _inDialog(String label) =>
    find.descendant(of: find.byType(AlertDialog), matching: _button(label));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final fonts = Directory.systemTemp.createTempSync('imedora_live_fonts');
  setUp(() {
    HttpOverrides.global = null; // real network
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
            const MethodChannel('plugins.flutter.io/path_provider'),
            (_) async => fonts.path);
  });
  final skip = _env['IMEDORA_LIVE_WRITE'] != 'yes' ||
      _env['IMEDORA_DEMO_PASSWORD_TECHNICIAN'] == null;

  testWidgets('1 report a problem (department user)', skip: skip, (t) async {
    final a = _App(t, 'department_user');
    await a.start();
    final d = await a.device();
    if (await a.ticket() == null) {
      await a.go('/devices');
      await a.see(find.text(_device), 'device list'); // `.first` throws while the list is loading
      await a.tap(find.text(_device).first, 'device in the list');
      await a.tap(_button('Report problem').last, 'Report problem');
      await a.tap(find.widgetWithText(ChoiceChip, 'Power issue'), 'category');
      await t.enterText(find.byType(TextFormField), '$_mark The monitor switches off after a few minutes on battery.');
      await a.tap(find.widgetWithText(ChoiceChip, 'Medium'), 'priority');
      await a.tap(_button('Submit report'), 'Submit report');
      await a.see(find.textContaining('was created for'), 'success view');
      expect(a.rec.writes, ['POST /tickets -> 201']);
    }
    final ticket = (await a.ticket())!;
    await a.go('/tickets');
    await a.see(find.textContaining(ticket.number), 'ticket in the list');
    await a.go('/device/${d.id}');
    await a.see(find.text(_device), 'device page');
    for (final hidden in ['Change status', 'Record work', 'Technical file']) {
      expect(find.text(hidden), findsNothing, reason: hidden);
    }
    await a.go('/ticket/${ticket.id}');
    await a.see(find.textContaining(_mark), 'ticket description');
    for (final hidden in ['Assign staff', 'Start work', 'Resolve']) {
      expect(find.text(hidden), findsNothing, reason: hidden);
    }
    await a.refused('set device status', () => a.devices.updateStatus(d.id, d.status));
    await a.refused('read maintenance types', a.maintenance.getTypes);
    _log('1 OK: ${ticket.number} on $_code');
    await a.stop();
  });

  testWidgets('2 assign to the technician (engineer)', skip: skip, (t) async {
    final a = _App(t, 'biomedical_engineer');
    await a.start();
    final ticket = (await a.ticket())!;
    if (ticket.status == TicketStatus.open) {
      await a.go('/ticket/${ticket.id}');
      await a.tap(_button('Assign staff'), 'Assign staff');
      await a.tap(find.descendant(of: find.byType(BottomSheet), matching: find.text('Demo Technician')), 'technician');
      await a.see(find.textContaining('Demo Technician assigned to'), 'confirmation');
      expect(a.rec.writes, ['POST /tickets/${ticket.id}/assignments -> 201']);
    }
    final after = (await a.ticket())!;
    expect(after.status, isNot(TicketStatus.open));
    expect(after.assignees.map((x) => x.name), ['Demo Technician']);
    _log('2 OK: ${after.status.name}, assigned to ${after.assignees.single.name}');
    await a.stop();
  });

  testWidgets('3 work, one battery, resolve (technician)', skip: skip, (t) async {
    final a = _App(t, 'technician');
    await a.start();
    final d = await a.device();
    var ticket = (await a.ticket())!;
    await a.go('/notifications');
    await a.see(find.text('Ticket assigned to you'), 'assignment notification');
    await a.refused('set device status', () => a.devices.updateStatus(d.id, d.status));
    await a.refused('set ticket priority', () => a.workflow.changePriority(ticket.id, ticket.priority));
    await a.go('/ticket/${ticket.id}');
    if (ticket.status == TicketStatus.assigned) {
      await a.tap(_button('Start work'), 'Start work');
      await a.see(find.textContaining('Status changed to'), 'confirmation');
    }
    if ((await a.net(() => a.maintenance.listRecords(ticketId: ticket.id))).items.isEmpty) {
      await a.go('/tickets');
      await a.go('/ticket/${ticket.id}');
      await a.tap(_button('Record work'), 'Record work');
      await a.see(find.text('What was done'), 'work form');
      await t.enterText(find.byType(TextFormField).last, '$_mark Corrective: replaced the battery and tested the monitor.');
      await a.tap(_button('Add part'), 'Add part');
      await a.tap(find.text('Demo monitor battery'), 'battery');
      await a.see(find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField)), 'quantity');
      await t.enterText(find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField)), '1');
      await a.tap(_inDialog('Add'), 'Add');
      await a.see(find.textContaining('DEMO-BAT-001 - 1 '), 'picked part');
      await a.tap(_button('Save work record'), 'Save work record');
      await a.see(find.text('Work recorded'), 'success view');
      await a.tap(_button('Done'), 'Done');
    }
    ticket = (await a.ticket())!;
    if (ticket.status == TicketStatus.inProgress) {
      await a.go('/tickets');
      await a.go('/ticket/${ticket.id}');
      await a.tap(_button('Resolve'), 'Resolve');
      await a.tap(_inDialog('Resolve'), 'confirm Resolve');
      await a.see(find.textContaining('Status changed to'), 'confirmation');
    }
    ticket = (await a.ticket())!;
    expect(ticket.status, TicketStatus.resolved);
    final r = (await a.net(() => a.maintenance.listRecords(ticketId: ticket.id))).items.single;
    final full = await a.net(() => a.maintenance.getRecord(r.id));
    expect(full.parts.single.quantity, 1);
    final s = (await a.net(() => a.stock.searchStock(query: 'DEMO-BAT-001'))).items.single;
    _log('3 OK: ${ticket.number} ${ticket.status.name}, record ${full.type.name} with 1 battery, stock now ${s.quantityOnHand}');
    await a.stop();
  });

  testWidgets('4 second maintenance record (technician)', skip: skip, (t) async {
    final a = _App(t, 'technician');
    await a.start();
    final d = await a.device();
    Future<int> count() async => (await a.net(() => a.maintenance.listRecords(deviceId: d.id)))
        .items.where((r) => r.description.contains('$_mark Preventive')).length;
    if (await count() == 0) {
      await a.go('/device/${d.id}');
      await a.tap(_button('Record work'), 'Record work');
      await a.see(find.text('What was done'), 'work form');
      await a.tap(find.byType(DropdownButtonFormField<String>), 'type of work');
      await a.tap(find.text('Preventive').last, 'Preventive');
      await t.enterText(find.byType(TextFormField).last, '$_mark Preventive: cleaned the monitor and checked cables and alarms.');
      await a.tap(_button('Save work record'), 'Save work record');
      await a.see(find.text('Work recorded'), 'success view');
      expect(a.rec.writes, ['POST /maintenance-records -> 201']);
    }
    expect(await count(), 1);
    await a.go('/maintenance/device/${d.id}');
    await a.tab('Risk', 3);
    expect(find.text('New risk assessment'), findsNothing);
    await a.tab('Maintenance', 1);
    // Newest first: older preventive records of this device may be listed below.
    await a.see(find.text('Preventive - Demo Technician'), 'records in the technical file');
    await a.tap(find.text('Preventive - Demo Technician').first, 'record in the technical file');
    await a.see(find.textContaining('$_mark Preventive'), 'record page');
    _log('4 OK: preventive record saved and shown; technician has no risk button');
    await a.stop();
  });

  testWidgets('5-6 risk assessment and QA record (engineer)', skip: skip, (t) async {
    final a = _App(t, 'biomedical_engineer');
    await a.start();
    final d = await a.device();
    Future<int> risks() async => (await a.net(() => a.quality.getDeviceRiskAssessments(d.id)))
        .items.where((r) => (r.notes ?? '').contains(_mark)).length;
    Future<int> qas() async => (await a.net(() => a.quality.getDeviceQaRecords(d.id)))
        .items.where((r) => (r.findings ?? '').contains(_mark)).length;
    Finder field() => find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField));
    await a.go('/maintenance/device/${d.id}');
    await a.tab('Risk', 3);
    if (await risks() == 0) {
      await a.tap(find.text('New risk assessment'), 'New risk assessment');
      await a.tap(find.widgetWithText(ChoiceChip, 'Low'), 'Low');
      await t.enterText(field(), '$_mark Low risk after the battery replacement.');
      await a.tap(_inDialog('Save'), 'Save');
      await a.see(find.textContaining('Risk assessment saved'), 'confirmation');
    }
    expect(await risks(), 1);
    await a.see(find.textContaining(_mark), 'risk in the list');
    _log('5 OK: risk assessment saved and shown');
    await a.tab('QA', 4);
    if (await qas() == 0) {
      await a.tap(find.text('New QA check'), 'New QA check');
      await a.tap(find.descendant(of: find.byType(AlertDialog), matching: find.text('Pass')), 'Pass');
      await t.enterText(field(), '$_mark Inspection passed after the repair.');
      await a.tap(_inDialog('Save'), 'Save');
      await a.see(find.textContaining('check saved'), 'confirmation');
    }
    expect(await qas(), 1);
    // The list shows type and result; the findings are in the record's dialog.
    await a.tap(find.byIcon(Icons.fact_check_outlined).first, 'newest QA record');
    await a.see(find.textContaining('$_mark Inspection'), 'QA findings');
    await a.tap(_inDialog('Back'), 'Back');
    _log('6 OK: QA record saved and shown');
    await a.stop();
  });

  testWidgets('8 device status changed and restored (engineer)', skip: skip, (t) async {
    final a = _App(t, 'biomedical_engineer');
    await a.start();
    final d = await a.device();
    Future<void> pick(String label) async {
      await a.go('/devices');
      await a.go('/device/${d.id}');
      await a.tap(find.widgetWithText(ActionChip, 'Change status'), 'Change status');
      await a.tap(find.descendant(of: find.byType(SimpleDialog), matching: find.textContaining(label)), label);
      await a.see(find.textContaining('Status changed to'), 'confirmation');
    }
    // Already under maintenance: an earlier run was interrupted; only restore.
    if (d.status == DeviceStatus.active && _env['IMEDORA_RESTORE_ONLY'] != 'yes') {
      await pick('Under maintenance');
    }
    _log('8: status before restoring: ${(await a.device()).status.name}');
    if ((await a.device()).status != DeviceStatus.active) await pick('Operational');
    expect((await a.device()).status, DeviceStatus.active);
    _log('8 OK: status restored to active');
    await a.stop();
  });

  testWidgets('9 the reporter sees the result (department user)', skip: skip, (t) async {
    final a = _App(t, 'department_user');
    await a.start();
    final ticket = (await a.ticket())!;
    await a.go('/ticket/${ticket.id}');
    await a.see(find.text('Resolved'), 'resolved status');
    await a.go('/notifications');
    for (final title in ['Ticket resolved', 'Technician assigned', 'Device back in service']) {
      await a.see(find.text(title), title);
    }
    expect(a.rec.writes, isEmpty);
    _log('9 OK: reporter sees Resolved and the notifications');
    await a.stop();
  });
}
