import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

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
        currentPassword: _current.text,
        newPassword: _new.text,
      );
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
        _error = context.l10n.changePasswordFailed;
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
      appBar: AppBar(title: Text(context.l10n.changePassword)),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(AppSpacing.lg),
          children: [
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 480),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      context.l10n.changePasswordIntro,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.lg),
                    TextFormField(
                      controller: _current,
                      enabled: !_saving,
                      obscureText: !_show,
                      autofillHints: const [AutofillHints.password],
                      decoration: deco(
                        context.l10n.currentPassword,
                        'current_password',
                      ),
                      validator: (v) => (v == null || v.isEmpty)
                          ? context.l10n.enterCurrentPassword
                          : null,
                    ),
                    const SizedBox(height: AppSpacing.md),
                    TextFormField(
                      controller: _new,
                      enabled: !_saving,
                      obscureText: !_show,
                      autofillHints: const [AutofillHints.newPassword],
                      decoration: deco(context.l10n.newPassword, 'new_password')
                          .copyWith(
                            helperText: context.l10n.passwordLengthHint(
                              '$_min',
                              '$_max',
                            ),
                          ),
                      validator: (v) {
                        final s = v ?? '';
                        if (s.length < _min) {
                          return context.l10n.atLeastChars('$_min');
                        }
                        if (s.length > _max) {
                          return context.l10n.atMostChars('$_max');
                        }
                        if (s == _current.text) {
                          return context.l10n.mustDiffer;
                        }
                        return null;
                      },
                    ),
                    const SizedBox(height: AppSpacing.md),
                    TextFormField(
                      controller: _confirm,
                      enabled: !_saving,
                      obscureText: !_show,
                      decoration: InputDecoration(
                        labelText: context.l10n.repeatPassword,
                      ),
                      validator: (v) => v != _new.text
                          ? context.l10n.passwordsDontMatch
                          : null,
                    ),
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      value: _show,
                      onChanged: (v) => setState(() => _show = v ?? false),
                      title: Text(context.l10n.showPasswords),
                      controlAffinity: ListTileControlAffinity.leading,
                    ),
                    if (_error != null) ...[
                      Container(
                        padding: const EdgeInsets.all(AppSpacing.md),
                        decoration: BoxDecoration(
                          color: theme.colorScheme.errorContainer,
                          borderRadius: BorderRadius.circular(AppRadius.input),
                        ),
                        child: Text(
                          context.l10n.msg(_error!),
                          style: TextStyle(
                            color: theme.colorScheme.onErrorContainer,
                          ),
                        ),
                      ),
                      const SizedBox(height: AppSpacing.md),
                    ],
                    FilledButton(
                      onPressed: _saving ? null : _submit,
                      style: FilledButton.styleFrom(
                        minimumSize: const Size.fromHeight(48),
                      ),
                      child: Text(
                        _saving
                            ? context.l10n.changing
                            : context.l10n.changePassword,
                      ),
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
