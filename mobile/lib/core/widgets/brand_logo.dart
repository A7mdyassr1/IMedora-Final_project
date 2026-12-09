import 'package:flutter/material.dart';

import '../theme/app_tokens.dart';

/// The IMedora logo, used exactly as delivered by the designer (shapes and
/// proportions unchanged: design system §1). The CMYK teal and pink of the
/// source file are shown as the design system's Brand Teal #198478 and
/// Brand Pink #CA6E80. Sources: `docs/brand/`.
class BrandLogo extends StatelessWidget {
  /// The full logo: the icon with the "imedora" word under it.
  const BrandLogo({super.key, this.height = 120}) : _asset = logoAsset;

  /// The icon alone (no word), for small places.
  const BrandLogo.icon({super.key, this.height = 48}) : _asset = iconAsset;

  static const logoAsset = 'assets/brand/imedora_logo.png';
  static const iconAsset = 'assets/brand/imedora_icon.png';

  final double height;
  final String _asset;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'IMedora',
      image: true,
      child: ExcludeSemantics(
        child: Image.asset(
          _asset,
          height: height,
          fit: BoxFit.contain,
          // A missing asset must never break the sign-in screen.
          errorBuilder: (_, _, _) => _Wordmark(height: height / 3),
        ),
      ),
    );
  }
}

class _Wordmark extends StatelessWidget {
  const _Wordmark({required this.height});
  final double height;

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return SizedBox(
      height: height,
      child: FittedBox(
        child: Text(
          'IMedora',
          style: Theme.of(context).textTheme.displayMedium?.copyWith(
            color: dark ? AppDarkColors.textPrimary : BrandColors.navy,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
    );
  }
}
