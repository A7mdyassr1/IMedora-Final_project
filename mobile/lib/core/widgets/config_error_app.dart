import 'package:flutter/material.dart';

import '../constants/app_config.dart';

/// Shown instead of the app when the build's configuration is refused
/// ([AppConfig.problems]): no repository, sign-in screen or demo data is
/// created. It is meant for developers and testers (a correctly built app
/// never shows it), so its text is English only.
class ConfigErrorApp extends StatelessWidget {
  const ConfigErrorApp({super.key, required this.problems});

  final List<ConfigProblem> problems;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: AppConfig.appName,
      debugShowCheckedModeBanner: false,
      home: Scaffold(
        body: SafeArea(
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              const Icon(Icons.error_outline, size: 48),
              const SizedBox(height: 16),
              Text(
                'This build of ${AppConfig.appName} cannot start',
                style: Theme.of(context).textTheme.headlineSmall,
              ),
              const SizedBox(height: 8),
              const Text(
                'Its configuration is not safe or not valid. Rebuild it with '
                'the correct --dart-define values (see mobile/README.md).',
              ),
              const SizedBox(height: 16),
              for (final p in problems)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Text('• ${p.message}'),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
