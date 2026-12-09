import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../auth/presentation/auth_controller.dart';

/// `POST /auth/change-password`. On success EVERY session of the user ends,
/// this one included: the app signs out and the sign-in screen explains why.
/// Passwords are never logged nor kept after the request.
class ChangePasswordScreen extends StatefulWidget {
  const ChangePasswordScreen({super.key});

  @override
  State<ChangePasswordScreen> createState() => _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends State<ChangePasswordScreen> {
  static const _min = 10;
  static const _max = 128;

  final _formKey = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _new = TextEditingController();
  final _confirm = TextEditingController();
  bool _saving = false;
  bool _show = false;
  String? _error;
  Map<String, String> _fieldErrors = const {};

  @override
  void dispose() {
    _current.dispose();
    _new.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_saving || !_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
      _fieldErrors = const {};
    });
    try {
      // On success the controller signs out; the router leaves this screen.
      await context.read<AuthController>().changePassword(
          currentPassword: _current.text, newPassword: _new.text);
    } on Failure catch (f) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = f.fieldErrors.isEmpty ? f.message : null;
        _fieldErrors = f.fieldErrors;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = 'Unable to change the password. Please try again.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    InputDecoration deco(String label, String field) => InputDecoration(
          labelText: label,
          errorText: _fieldErrors[field],
          errorMaxLines: 3,
        );
    return Scaffold(
      appBar: AppBar(title: const Text('Change password')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 480),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'After the change you will be signed out on every '
                      'device and must sign in again with the new password.',
                      style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant),
                    ),
                    const SizedBox(height: 16),
                    TextFormField(
                      controller: _current,
                      enabled: !_saving,
                      obscureText: !_show,
                      autofillHints: const [AutofillHints.password],
                      decoration: deco('Current password', 'current_password'),
                      validator: (v) => (v == null || v.isEmpty)
                          ? 'Enter your current password'
                          : null,
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _new,
                      enabled: !_saving,
                      obscureText: !_show,
                      autofillHints: const [AutofillHints.newPassword],
                      decoration: deco('New password', 'new_password')
                          .copyWith(helperText: '$_min to $_max characters'),
                      validator: (v) {
                        final s = v ?? '';
                        if (s.length < _min) {
                          return 'At least $_min characters';
                        }
                        if (s.length > _max) return 'At most $_max characters';
                        if (s == _current.text) {
                          return 'Must be different from the current password';
                        }
                        return null;
                      },
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _confirm,
                      enabled: !_saving,
                      obscureText: !_show,
                      decoration: const InputDecoration(
                          labelText: 'Repeat the new password'),
                      validator: (v) =>
                          v != _new.text ? 'The passwords do not match' : null,
                    ),
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      value: _show,
                      onChanged: (v) => setState(() => _show = v ?? false),
                      title: const Text('Show passwords'),
                      controlAffinity: ListTileControlAffinity.leading,
                    ),
                    if (_error != null) ...[
                      Container(
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          color: theme.colorScheme.errorContainer,
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Text(_error!,
                            style: TextStyle(
                                color: theme.colorScheme.onErrorContainer)),
                      ),
                      const SizedBox(height: 12),
                    ],
                    FilledButton(
                      onPressed: _saving ? null : _submit,
                      style: FilledButton.styleFrom(
                          minimumSize: const Size.fromHeight(48)),
                      child: Text(_saving ? 'Changing...' : 'Change password'),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
