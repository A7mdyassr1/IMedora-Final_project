import 'dart:io';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../network/api_client.dart';

/// Shows a protected backend image (ticket photo, avatar) with the Bearer
/// header, or a local file (photos picked on the device / demo mode).
class AuthenticatedImage extends StatefulWidget {
  const AuthenticatedImage({super.key, required this.url, this.fit});

  /// Absolute `http(s)://` URL, or a local file path.
  final String url;
  final BoxFit? fit;

  @override
  State<AuthenticatedImage> createState() => _AuthenticatedImageState();
}

class _AuthenticatedImageState extends State<AuthenticatedImage> {
  Future<Map<String, String>>? _headers;

  bool get _isRemote =>
      widget.url.startsWith('http://') || widget.url.startsWith('https://');

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_isRemote && _headers == null) {
      final api = context.read<ApiClient?>();
      _headers = api?.authHeaders() ?? Future.value(const {});
    }
  }

  Widget _broken(BuildContext c, Object e, StackTrace? s) => Container(
        color: Theme.of(c).colorScheme.surfaceContainerHighest,
        alignment: Alignment.center,
        child: const Icon(Icons.broken_image_outlined),
      );

  @override
  Widget build(BuildContext context) {
    if (!_isRemote) {
      return Image.file(File(widget.url),
          fit: widget.fit, errorBuilder: _broken);
    }
    return FutureBuilder<Map<String, String>>(
      future: _headers,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Center(
            child: SizedBox(
              width: 20,
              height: 20,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          );
        }
        return Image.network(
          widget.url,
          fit: widget.fit,
          headers: snap.data ?? const {},
          errorBuilder: _broken,
        );
      },
    );
  }
}
