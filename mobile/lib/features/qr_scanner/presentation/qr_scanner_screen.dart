import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/routing/app_router.dart';
import '../../devices/domain/device_repository.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// Full-screen scanner (pushed on top of the tabs, so the camera only runs
/// while this screen is open).
///
/// Flow: scan QR -> DeviceRepository.getByQrIdentifier -> Device Overview.
/// Later the repository calls GET /devices/{qr_identifier}.
class QrScannerScreen extends StatefulWidget {
  const QrScannerScreen({super.key});

  @override
  State<QrScannerScreen> createState() => _QrScannerScreenState();
}

class _QrScannerScreenState extends State<QrScannerScreen> {
  final MobileScannerController _controller = MobileScannerController(
    formats: const [BarcodeFormat.qrCode],
    detectionSpeed: DetectionSpeed.noDuplicates,
  );
  final TextEditingController _codeCtrl = TextEditingController();

  bool _busy = false;
  bool _torchOn = false;
  String? _error;
  String? _lastFailedCode;
  DateTime? _lastFailedAt;

  @override
  void dispose() {
    _controller.dispose();
    _codeCtrl.dispose();
    super.dispose();
  }

  Future<void> _lookup(String raw) async {
    final code = raw.trim();
    if (code.isEmpty || _busy) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _busy = true;
      _error = null;
    });
    final repo = context.read<DeviceRepository>();
    try {
      final device = await repo.getByQrIdentifier(code);
      if (!mounted) return;
      // Replace the scanner so "back" from the device returns to the tabs.
      // The scanned device is passed along: a limited view (another
      // department) cannot be loaded again by id.
      context.pushReplacement(AppRoutes.devicePath(device.id), extra: device);
    } on Failure catch (f) {
      _fail(code, f.message);
    } catch (_) {
      _fail(code, context.l10n.loadDeviceFailed);
    }
  }

  void _fail(String code, String message) {
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = message;
      _lastFailedCode = code;
      _lastFailedAt = DateTime.now();
    });
  }

  void _onDetect(BarcodeCapture capture) {
    if (_busy) return;
    String? raw;
    for (final b in capture.barcodes) {
      final v = b.rawValue;
      if (v != null && v.trim().isNotEmpty) {
        raw = v;
        break;
      }
    }
    if (raw == null) return;

    // Don't hammer the lookup with the same bad code while it's in view.
    final failedAt = _lastFailedAt;
    final recentlyFailed =
        raw == _lastFailedCode &&
        failedAt != null &&
        DateTime.now().difference(failedAt) < const Duration(seconds: 3);
    if (recentlyFailed) return;

    _codeCtrl.text = raw;
    _lookup(raw);
  }

  Future<void> _toggleTorch() async {
    try {
      await _controller.toggleTorch();
      if (mounted) setState(() => _torchOn = !_torchOn);
    } catch (_) {
      // Device has no torch (e.g. emulator) - ignore.
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: Text(context.l10n.scanDevice),
        actions: [
          IconButton(
            tooltip: context.l10n.flashlight,
            icon: Icon(_torchOn ? Icons.flash_on : Icons.flash_off),
            onPressed: _toggleTorch,
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: Stack(
              fit: StackFit.expand,
              children: [
                MobileScanner(
                  controller: _controller,
                  onDetect: _onDetect,
                  errorBuilder: (context, error) => _CameraProblem(
                    denied: error.errorCode ==
                        MobileScannerErrorCode.permissionDenied,
                  ),
                ),
                IgnorePointer(
                  child: Center(
                    child: Container(
                      width: 240,
                      height: 240,
                      decoration: BoxDecoration(
                        border: Border.all(color: Colors.white, width: 3),
                        borderRadius: BorderRadius.circular(AppRadius.pill),
                      ),
                    ),
                  ),
                ),
                Positioned(
                  left: 16,
                  right: 16,
                  bottom: 16,
                  child: Center(
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: AppSpacing.md,
                        vertical: AppSpacing.sm,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.black54,
                        borderRadius: BorderRadius.circular(AppRadius.pill),
                      ),
                      child: Text(
                        context.l10n.pointCamera,
                        style: TextStyle(color: Colors.white),
                      ),
                    ),
                  ),
                ),
                if (_busy)
                  Container(
                    color: Colors.black54,
                    child: Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          CircularProgressIndicator(),
                          SizedBox(height: AppSpacing.lg),
                          Text(
                            context.l10n.lookingUpDevice,
                            style: TextStyle(color: Colors.white),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
          Material(
            color: scheme.surfaceContainer,
            child: SafeArea(
              top: false,
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 560),
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (_error != null) ...[
                          Container(
                            padding: const EdgeInsets.all(AppSpacing.md),
                            decoration: BoxDecoration(
                              color: scheme.errorContainer,
                              borderRadius: BorderRadius.circular(
                                AppRadius.input,
                              ),
                            ),
                            child: Row(
                              children: [
                                Icon(
                                  Icons.error_outline,
                                  color: scheme.onErrorContainer,
                                ),
                                const SizedBox(width: AppSpacing.sm),
                                Expanded(
                                  child: Text(
                                    context.l10n.msg(_error!),
                                    style: TextStyle(
                                      color: scheme.onErrorContainer,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(height: AppSpacing.md),
                        ],
                        TextField(
                          controller: _codeCtrl,
                          textInputAction: TextInputAction.search,
                          textCapitalization: TextCapitalization.characters,
                          onSubmitted: _lookup,
                          decoration: InputDecoration(
                            labelText: context.l10n.orEnterCode,
                            hintText: context.l10n.deviceCodeExample,
                            prefixIcon: Icon(Icons.keyboard_outlined),
                          ),
                        ),
                        const SizedBox(height: AppSpacing.md),
                        FilledButton.icon(
                          icon: const Icon(Icons.search),
                          label: Text(context.l10n.findDevice),
                          onPressed: _busy
                              ? null
                              : () => _lookup(_codeCtrl.text),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Instead of the camera picture: what is wrong, in the app's language. The
/// code can still be typed below.
class _CameraProblem extends StatelessWidget {
  const _CameraProblem({required this.denied});
  final bool denied;

  @override
  Widget build(BuildContext context) => ColoredBox(
        color: Colors.black,
        child: Center(
          child: SizedBox(
            width: 208,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.no_photography_outlined,
                      color: Colors.white, size: 40),
                  const SizedBox(height: AppSpacing.md),
                  Text(
                    denied
                        ? context.l10n.cameraDenied
                        : context.l10n.cameraUnavailable,
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
}
