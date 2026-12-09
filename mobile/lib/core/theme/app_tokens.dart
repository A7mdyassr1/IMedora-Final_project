import 'package:flutter/material.dart';

/// IMedora Design System v1.0: the ONLY place where colors, spacing, radii,
/// type sizes and durations are written. Screens read them through
/// `Theme.of(context)` (ColorScheme, TextTheme, component themes) or through
/// these tokens; they never hard-code values.
///
/// Token names follow the design system (`color.primary` → [AppColors.primary],
/// `spacing.4` → [AppSpacing.lg], `radius.card` → [AppRadius.card]...).

/// Logo colors: identity only (logo, splash, brand accents). Never change
/// them, and never use them where an application UI color is meant.
class BrandColors {
  BrandColors._();
  static const teal = Color(0xFF198478); // color.brandTeal
  static const pink = Color(0xFFCA6E80); // color.brandPink
  static const navy = Color(0xFF173B50); // color.brandNavy
  static const offWhite = Color(0xFFF5F8F7); // color.brandOffWhite
}

/// Application UI colors, light theme.
class AppColors {
  AppColors._();

  // Primary
  static const primary = Color(0xFF149978); // color.primary
  static const primaryHover = Color(0xFF0E7560); // color.primaryHover (pressed)
  static const primaryLight = Color(0xFFE8F5F1); // color.primaryLight
  static const primaryAccent = Color(0xFF5BD6C4); // color.primaryAccent
  static const navy = BrandColors.navy;
  static const pink = BrandColors.pink;

  // Neutral
  static const background = Color(0xFFF5F8F7); // color.background
  static const surface = Color(0xFFFFFFFF); // color.surface
  static const surfaceSecondary = Color(0xFFF1F5F4); // color.surfaceSecondary
  static const textPrimary = Color(0xFF173B50); // color.textPrimary
  static const textSecondary = Color(0xFF64748B); // color.textSecondary

  /// Secondary text and placeholders actually used in the UI: #64748B is
  /// 4.45:1 on the off-white background and #94A3B8 (placeholder) 2.6:1,
  /// both below WCAG AA 4.5:1 (design system §14). This is the closest
  /// shade that passes on every surface (5.0–5.4:1).
  static const textSecondaryAccessible = Color(0xFF5B6B80);
  static const textDisabled = Color(0xFF94A3B8); // color.textDisabled
  static const border = Color(0xFFE2E8F0); // color.border
  static const disabled = Color(0xFFCBD5E1); // color.disabled

  // Semantic
  static const success = Color(0xFF16A34A); // color.success
  static const warning = Color(0xFFF59E0B); // color.warning
  static const error = Color(0xFFDC2626); // color.error
  static const info = Color(0xFF0284C7); // color.info
}

/// Suggested dark palette (design system §12).
class AppDarkColors {
  AppDarkColors._();
  static const background = Color(0xFF101B24);
  static const surface = Color(0xFF172733);
  static const surfaceElevated = Color(0xFF203541);
  static const textPrimary = Color(0xFFF1F5F9);
  static const textSecondary = Color(0xFFB0BEC8);
  static const border = Color(0xFF344955);
  static const primary = Color(0xFF5BD6C4);
  static const accent = Color(0xFFCA6E80);
}

/// Semantic colors that stay readable on light AND dark surfaces.
/// [color] fills icons and dots; [onLight] / [onDark] are the text colors
/// of badges (the raw semantic colors are too light for small text on white).
@immutable
class SemanticColor {
  const SemanticColor(this.color, this.onLight, this.onDark);
  final Color color;
  final Color onLight;
  final Color onDark;

  /// Badge text color for the current brightness.
  Color text(Brightness b) => b == Brightness.dark ? onDark : onLight;

  /// Badge background: the color at low opacity.
  Color background(Brightness b) =>
      color.withValues(alpha: b == Brightness.dark ? 0.22 : 0.12);
}

class AppSemantic {
  AppSemantic._();
  static const success = SemanticColor(
    AppColors.success,
    Color(0xFF15803D),
    Color(0xFF86EFAC),
  );
  static const warning = SemanticColor(
    AppColors.warning,
    Color(0xFFB45309),
    Color(0xFFFCD34D),
  );
  static const error = SemanticColor(
    AppColors.error,
    Color(0xFFB91C1C),
    Color(0xFFFCA5A5),
  );
  static const info = SemanticColor(
    AppColors.info,
    Color(0xFF0369A1),
    Color(0xFF7DD3FC),
  );
  static const neutral = SemanticColor(
    AppColors.textSecondary,
    Color(0xFF475569),
    Color(0xFFCBD5E1),
  );
  static const primary = SemanticColor(
    AppColors.primary,
    AppColors.primaryHover,
    AppDarkColors.primary,
  );
  static const pink = SemanticColor(
    AppColors.pink,
    Color(0xFFA14D5E),
    Color(0xFFF0B3BF),
  );
}

/// Device status colors (design system §2). The backend has four statuses:
/// "Pending Inspection" has no backend status and is not used.
class StatusColors {
  StatusColors._();
  static const operational = AppSemantic.success; // active
  static const underMaintenance = AppSemantic.warning;
  static const outOfService = AppSemantic.error;
  static const pendingInspection = AppSemantic.info; // no backend status yet
  static const retired = AppSemantic.neutral; // decommissioned
}

/// 4 px grid (spacing.1 = 4 px).
class AppSpacing {
  AppSpacing._();
  static const double xs = 4; // spacing.1
  static const double sm = 8; // spacing.2
  static const double md = 12; // spacing.3
  static const double lg = 16; // spacing.4
  static const double xl = 24; // spacing.6
  static const double xxl = 32; // spacing.8
  static const double xxxl = 48; // spacing.12
  static const double xxxxl = 64; // spacing.16

  /// Horizontal screen padding on phones (16–20 px).
  static const double screen = 16;

  /// Card content padding.
  static const double card = 16;
}

class AppRadius {
  AppRadius._();
  static const double small = 6; // radius.small (chips, small elements)
  static const double buttonSmall = 8; // radius.buttonSmall
  static const double button = 12; // radius.button
  static const double input = 12; // radius.input
  static const double card = 16; // radius.card
  static const double dialog = 20; // radius.dialog
  static const double sheet = 20; // radius.sheet
  static const double pill = 999; // radius.pill
}

/// Component sizes (design system §7, §10).
class AppSizes {
  AppSizes._();
  static const double buttonPrimary = 52; // mobile primary button
  static const double button = 48;
  static const double buttonMin = 44;
  static const double input = 52;
  static const double touchTarget = 48;
  static const double iconSm = 16;
  static const double iconMd = 20;
  static const double icon = 24;
  static const double iconLg = 32;
}

/// Type scale (size / weight). Applied to the TextTheme in [AppTheme].
class AppTypeScale {
  AppTypeScale._();
  static const display = (32.0, FontWeight.w700);
  static const h1 = (28.0, FontWeight.w700); // typography.heading1
  static const h2 = (24.0, FontWeight.w700);
  static const h3 = (20.0, FontWeight.w600);
  static const h4 = (18.0, FontWeight.w600);
  static const bodyLarge = (16.0, FontWeight.w400);
  static const body = (14.0, FontWeight.w400); // typography.body
  static const bodySmall = (13.0, FontWeight.w400);
  static const caption = (12.0, FontWeight.w400);
  static const button = (15.0, FontWeight.w600);
}

/// Motion (design system §13): short and functional only.
class AppDurations {
  AppDurations._();
  static const press = Duration(milliseconds: 120);
  static const hover = Duration(milliseconds: 180);
  static const dialog = Duration(milliseconds: 220);
  static const page = Duration(milliseconds: 240);
}

/// Subtle shadows (design system §6): level 1 cards, 2 menus, 3 dialogs.
class AppShadows {
  AppShadows._();
  static List<BoxShadow> level(int level, Brightness b) {
    if (level <= 0) return const [];
    final dark = b == Brightness.dark;
    final alpha = (dark ? 0.30 : 0.05) * level;
    return [
      BoxShadow(
        color: const Color(0xFF0F172A).withValues(alpha: alpha.clamp(0, 0.5)),
        blurRadius: 4.0 + 6 * level,
        offset: Offset(0, 1.0 + level),
      ),
    ];
  }
}
