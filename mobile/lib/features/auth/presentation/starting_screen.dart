import 'package:flutter/material.dart';

import '../../../core/theme/app_tokens.dart';
import '../../../core/widgets/brand_logo.dart';
import '../../../l10n/l10n.dart';

/// Shown while the stored session is checked at startup
/// (`AuthController.isRestoring`). It shows no user data and offers no
/// action: the router opens the sign-in screen or Home when the check ends
/// (at most `AppConfig.sessionRestoreTimeout`).
class StartingScreen extends StatelessWidget {
  const StartingScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const BrandLogo(),
              const SizedBox(height: AppSpacing.lg),
              CircularProgressIndicator(semanticsLabel: context.l10n.loading),
            ],
          ),
        ),
      ),
    );
  }
}
