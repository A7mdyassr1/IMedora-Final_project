import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/core/widgets/paged_list_view.dart';
import 'package:imedora_mobile/features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/presentation/ai_assistant_screen.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device_repository.dart';
import 'package:imedora_mobile/features/qr_scanner/presentation/qr_scanner_screen.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:provider/provider.dart';

import 'fixtures/api_fixtures.dart';
import 'test_fakes.dart';

const _expired = '{"error": {"code": "unauthorized", "message": "Expired."}}';

(ApiClient, MemoryTokenStorage) _client(MockClientHandler handler) {
  final storage = MemoryTokenStorage()..token = 'first';
  final api = ApiClient(
    baseUrl: 'http://host/api/v1',
    tokenStorage: storage,
    httpClient: MockClient(handler),
    retryBaseDelay: Duration.zero,
  );
  return (api, storage);
}

Widget _arabic(Widget child) => MaterialApp(
      locale: const Locale('ar'),
      supportedLocales: AppLocalizations.supportedLocales,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      home: child,
    );

void main() {
  group('sign-out', () {
    test('ends the token on the server and never waits for the network',
        () async {
      final answer = Completer<http.Response>();
      final sent = <http.Request>[];
      final (api, storage) = _client((r) {
        sent.add(r);
        return answer.future; // the server does not answer
      });
      final auth = AuthController(ApiAuthRepository(api), storage,
          sessionEnded: api.sessionEnded);
      await auth.logout().timeout(const Duration(seconds: 1));
      await pumpEventQueue();

      expect(storage.token, isNull);
      expect(sent.single.method, 'POST');
      expect(sent.single.url.path, '/api/v1/auth/logout');
      expect(sent.single.headers['Authorization'], 'Bearer first');

      // A token that was already invalid is not an error for the user.
      answer.complete(http.Response(_expired, 401));
      await pumpEventQueue();
      expect(auth.error, isNull);
    });

    test('works without a connection', () async {
      final (api, storage) =
          _client((_) async => throw const SocketException('offline'));
      await AuthController(ApiAuthRepository(api), storage).logout();
      await pumpEventQueue(); // an unhandled error would fail the test
      expect(storage.token, isNull);
    });
  });

  test('a late 401 of an earlier session does not end the new one', () async {
    final late401 = Completer<http.Response>();
    final (api, storage) = _client((r) async =>
        r.url.path.endsWith('/tickets')
            ? await late401.future
            : r.url.path.endsWith('/login')
                ? http.Response(loginResponseJson, 200)
                : http.Response(_expired, 401));
    final auth = AuthController(ApiAuthRepository(api), storage,
        sessionEnded: api.sessionEnded);
    final old = api.get('/tickets');
    unawaited(old.then<void>((_) {}, onError: (_) {}));
    await pumpEventQueue(); // sent with the first token
    expect(await auth.login('mona', 'secret'), isTrue);

    late401.complete(http.Response(_expired, 401));
    await expectLater(old, throwsA(isA<SessionExpiredFailure>()));
    await pumpEventQueue();
    expect(auth.isAuthenticated, isTrue);
    expect(storage.token, isNotNull);

    // A 401 of the current session still ends it.
    await expectLater(
        api.get('/devices'), throwsA(isA<SessionExpiredFailure>()));
    await pumpEventQueue();
    expect(auth.isAuthenticated, isFalse);
    expect(storage.token, isNull);
  });

  test('an upload over a failed secure connection is a network failure',
      () async {
    final dir = await Directory.systemTemp.createTemp('imedora_upload');
    addTearDown(() => dir.delete(recursive: true));
    final file = await File('${dir.path}/a.jpg').writeAsBytes([1, 2, 3]);
    final (api, _) =
        _client((_) async => throw const HandshakeException('bad certificate'));
    await expectLater(
      api.upload('/tickets/1/attachments', filePath: file.path),
      throwsA(isA<NetworkFailure>().having((f) => f.message, 'message',
          'Secure connection to the server failed.')),
    );
  });

  group('messages in Arabic', () {
    final ar = lookupAppLocalizations(const Locale('ar'));

    testWidgets('a list the user may not see', (tester) async {
      await tester.pumpWidget(_arabic(Scaffold(
        body: PagedListView<int>(
          load: (_, _) async =>
              throw const ForbiddenFailure('You are not allowed to do this.'),
          itemBuilder: (_, _) => const SizedBox(),
          emptyMessage: '',
        ),
      )));
      await tester.pumpAndSettle();
      expect(find.text(ar.msgForbidden), findsOneWidget);
    });

    testWidgets('the scanner without camera permission, and a failed lookup',
        (tester) async {
      const camera =
          MethodChannel('dev.steenbakker.mobile_scanner/scanner/method');
      final messenger = tester.binding.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(
          camera,
          (call) async => switch (call.method) {
                'state' => 0, // not decided yet
                'request' => false, // refused
                _ => null,
              });
      addTearDown(() => messenger.setMockMethodCallHandler(camera, null));

      tester.view.physicalSize = const Size(360, 640);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(Provider<DeviceRepository>.value(
        value: _Offline(),
        child: _arabic(const QrScannerScreen()),
      ));
      await tester.pump(const Duration(seconds: 1));
      await tester.pump(const Duration(seconds: 1));
      expect(find.text(ar.cameraDenied), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.enterText(find.byType(TextField), 'IMD-29D548617CC3');
      await tester.tap(find.text(ar.findDevice));
      await tester.pump(const Duration(seconds: 1));
      expect(find.text(ar.msgNoServer), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('no screen text is left in English: the AI safety notice',
      (tester) async {
    final ar = lookupAppLocalizations(const Locale('ar'));
    final devices = MockDeviceRepository();
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<DeviceRepository>.value(value: devices),
        Provider<AiAssistantService>.value(
            value: MockAiAssistantService(
                devices, MockTicketRepository(devices))),
        ChangeNotifierProvider<AuthController>(
            create: (_) =>
                AuthController(MockAuthRepository(), MemoryTokenStorage())),
      ],
      child: _arabic(const AiAssistantScreen()),
    ));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text(ar.aiSafetyNotice), findsOneWidget);
    expect(find.textContaining('Informational only'), findsNothing);
  });

  test('demo sign-out still works without a server', () async {
    final storage = MemoryTokenStorage()..token = 'demo';
    await AuthController(MockAuthRepository(), storage).logout();
    expect(storage.token, isNull);
  });
}

class _Offline extends MockDeviceRepository {
  @override
  Future<Never> getByQrIdentifier(String qrIdentifier) async =>
      throw const NetworkFailure();
}
