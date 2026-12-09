import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Unsent forms (problem report, work record) kept on the device until they
/// are submitted (approved prompt §10 "Offline"). Drafts are never sent
/// anywhere by themselves: there is no offline queue and no sync API.
///
/// Keys include the user id, so another user signing in on the same phone
/// never sees them.
abstract class DraftStore {
  Future<Map<String, dynamic>?> read(String key);
  Future<void> write(String key, Map<String, dynamic> value);
  Future<void> clear(String key);
}

/// Encrypted on the device (Keychain / Keystore) like the token: drafts may
/// describe patients' devices and hospital problems.
class SecureDraftStore implements DraftStore {
  SecureDraftStore({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;
  static const _prefix = 'imedora_draft.';

  @override
  Future<Map<String, dynamic>?> read(String key) async {
    try {
      final raw = await _storage.read(key: '$_prefix$key');
      if (raw == null) return null;
      final v = jsonDecode(raw);
      return v is Map<String, dynamic> ? v : null;
    } catch (_) {
      return null; // a broken draft is dropped, never shown as an error
    }
  }

  @override
  Future<void> write(String key, Map<String, dynamic> value) async {
    try {
      await _storage.write(key: '$_prefix$key', value: jsonEncode(value));
    } catch (_) {
      // Keeping a draft is best effort: the form itself still works.
    }
  }

  @override
  Future<void> clear(String key) async {
    try {
      await _storage.delete(key: '$_prefix$key');
    } catch (_) {}
  }
}

/// Tests and demo mode.
class MemoryDraftStore implements DraftStore {
  final Map<String, String> _data = {};

  @override
  Future<Map<String, dynamic>?> read(String key) async {
    final raw = _data[key];
    return raw == null ? null : jsonDecode(raw) as Map<String, dynamic>;
  }

  @override
  Future<void> write(String key, Map<String, dynamic> value) async =>
      _data[key] = jsonEncode(value);

  @override
  Future<void> clear(String key) async => _data.remove(key);
}

/// Saves a draft at most every [delay] while the user types.
class DraftSaver {
  DraftSaver(this._store, this.key, {this.delay = const Duration(milliseconds: 600)});

  final DraftStore _store;
  final String key;
  final Duration delay;
  Timer? _timer;
  bool _closed = false;

  /// [snapshot] returns null when the form is empty: the draft is deleted.
  void schedule(Map<String, dynamic>? Function() snapshot) {
    if (_closed) return;
    _timer?.cancel();
    _timer = Timer(delay, () => _save(snapshot));
  }

  void _save(Map<String, dynamic>? Function() snapshot) {
    if (_closed) return;
    final v = snapshot();
    v == null ? _store.clear(key) : _store.write(key, v);
  }

  /// Saves now (e.g. when the screen is closed before the timer fires).
  void flush(Map<String, dynamic>? Function() snapshot) {
    _timer?.cancel();
    _save(snapshot);
  }

  /// After a successful submit: the draft is deleted and never saved again.
  Future<void> discard() async {
    _closed = true;
    _timer?.cancel();
    await _store.clear(key);
  }

  void dispose() => _timer?.cancel();
}

