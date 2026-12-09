import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import 'app_tokens.dart';

/// Light and dark themes of the IMedora Design System v1.0, built only from
/// [app_tokens.dart]. Fonts: Inter (English) and Cairo (Arabic), loaded by
/// `google_fonts` (downloaded once and cached; until then the system font).
///
/// Contrast note: white text on `color.primary` (#149978) is 3.6:1, below
/// the 4.5:1 needed for normal text (design system §14). Filled buttons and
/// teal text therefore use `color.primaryHover` (#0E7560, 5.6:1);
/// `color.primary` stays for icons, indicators, borders and focus rings.
class AppTheme {
  AppTheme._();

  /// Tests turn this off: no font download, the default font is used.
  static bool useBrandFonts = true;

  static ThemeData light({String languageCode = 'en'}) =>
      _build(Brightness.light, languageCode);
  static ThemeData dark({String languageCode = 'en'}) =>
      _build(Brightness.dark, languageCode);

  static ColorScheme _scheme(Brightness b) {
    if (b == Brightness.dark) {
      return const ColorScheme(
        brightness: Brightness.dark,
        primary: AppDarkColors.primary,
        onPrimary: AppDarkColors.background,
        primaryContainer: Color(0xFF14463F),
        onPrimaryContainer: Color(0xFFB8F0E6),
        secondary: Color(0xFFE59AA8),
        onSecondary: AppDarkColors.background,
        secondaryContainer: Color(0xFF4A2730),
        onSecondaryContainer: Color(0xFFF7D3DA),
        tertiary: Color(0xFF7DD3FC),
        onTertiary: AppDarkColors.background,
        error: Color(0xFFF87171),
        onError: AppDarkColors.background,
        errorContainer: Color(0xFF4C1D1D),
        onErrorContainer: Color(0xFFFECACA),
        surface: AppDarkColors.surface,
        onSurface: AppDarkColors.textPrimary,
        onSurfaceVariant: AppDarkColors.textSecondary,
        surfaceContainerLowest: AppDarkColors.background,
        surfaceContainerLow: AppDarkColors.surface,
        surfaceContainer: AppDarkColors.surface,
        surfaceContainerHigh: AppDarkColors.surfaceElevated,
        surfaceContainerHighest: AppDarkColors.surfaceElevated,
        outline: AppDarkColors.border,
        outlineVariant: AppDarkColors.border,
        inverseSurface: AppDarkColors.textPrimary,
        onInverseSurface: AppDarkColors.background,
        inversePrimary: AppColors.primaryHover,
        shadow: Colors.black,
        scrim: Colors.black,
      );
    }
    return const ColorScheme(
      brightness: Brightness.light,
      primary: AppColors.primaryHover, // text-safe teal (see class doc)
      onPrimary: Colors.white,
      primaryContainer: AppColors.primaryLight,
      onPrimaryContainer: Color(0xFF0B4F42),
      secondary: Color(0xFFA14D5E), // brand pink, text-safe shade
      onSecondary: Colors.white,
      secondaryContainer: Color(0xFFF8E7EA),
      onSecondaryContainer: Color(0xFF6E2F3C),
      tertiary: BrandColors.navy,
      onTertiary: Colors.white,
      error: AppColors.error,
      onError: Colors.white,
      errorContainer: Color(0xFFFEE2E2),
      onErrorContainer: Color(0xFF991B1B),
      surface: AppColors.surface,
      onSurface: AppColors.textPrimary,
      onSurfaceVariant: AppColors.textSecondaryAccessible,
      surfaceContainerLowest: AppColors.surface,
      surfaceContainerLow: AppColors.surface,
      surfaceContainer: AppColors.surfaceSecondary,
      surfaceContainerHigh: AppColors.surfaceSecondary,
      surfaceContainerHighest: Color(0xFFE7EDEB),
      outline: AppColors.border,
      outlineVariant: AppColors.border,
      inverseSurface: BrandColors.navy,
      onInverseSurface: Colors.white,
      inversePrimary: AppColors.primaryAccent,
      shadow: Color(0xFF0F172A),
      scrim: Colors.black,
    );
  }

  static TextStyle _t((double, FontWeight) s, Color c, {double height = 1.4}) =>
      TextStyle(fontSize: s.$1, fontWeight: s.$2, color: c, height: height);

  static TextTheme _textTheme(ColorScheme c, String languageCode) {
    final primary = c.onSurface;
    final secondary = c.onSurfaceVariant;
    final base = TextTheme(
      displayLarge: _t(AppTypeScale.display, primary, height: 1.25),
      displayMedium: _t(AppTypeScale.display, primary, height: 1.25),
      displaySmall: _t(AppTypeScale.h1, primary, height: 1.25),
      headlineLarge: _t(AppTypeScale.h1, primary, height: 1.3),
      headlineMedium: _t(AppTypeScale.h2, primary, height: 1.3),
      headlineSmall: _t(AppTypeScale.h3, primary, height: 1.3),
      titleLarge: _t(AppTypeScale.h3, primary, height: 1.3),
      titleMedium: _t(
        AppTypeScale.h4,
        primary,
        height: 1.35,
      ).copyWith(fontSize: 16),
      titleSmall: _t(
        AppTypeScale.body,
        primary,
      ).copyWith(fontWeight: FontWeight.w600),
      bodyLarge: _t(AppTypeScale.bodyLarge, primary, height: 1.5),
      bodyMedium: _t(AppTypeScale.body, primary, height: 1.5),
      bodySmall: _t(AppTypeScale.bodySmall, secondary),
      labelLarge: _t(AppTypeScale.button, primary),
      labelMedium: _t(
        AppTypeScale.caption,
        primary,
      ).copyWith(fontWeight: FontWeight.w500),
      labelSmall: _t(
        AppTypeScale.caption,
        secondary,
      ).copyWith(fontWeight: FontWeight.w500),
    );
    if (!useBrandFonts) return base;
    final family = languageCode == 'ar' ? 'Cairo' : 'Inter';
    // Per style (google_fonts returns a TextStyle): loads each weight used.
    TextStyle? f(TextStyle? s) =>
        s == null ? null : GoogleFonts.getFont(family, textStyle: s);
    return TextTheme(
      displayLarge: f(base.displayLarge),
      displayMedium: f(base.displayMedium),
      displaySmall: f(base.displaySmall),
      headlineLarge: f(base.headlineLarge),
      headlineMedium: f(base.headlineMedium),
      headlineSmall: f(base.headlineSmall),
      titleLarge: f(base.titleLarge),
      titleMedium: f(base.titleMedium),
      titleSmall: f(base.titleSmall),
      bodyLarge: f(base.bodyLarge),
      bodyMedium: f(base.bodyMedium),
      bodySmall: f(base.bodySmall),
      labelLarge: f(base.labelLarge),
      labelMedium: f(base.labelMedium),
      labelSmall: f(base.labelSmall),
    );
  }

  static ThemeData _build(Brightness brightness, String languageCode) {
    final c = _scheme(brightness);
    final dark = brightness == Brightness.dark;
    final text = _textTheme(c, languageCode);
    final background = dark ? AppDarkColors.background : AppColors.background;
    final border = c.outline;
    final indicator = dark ? AppDarkColors.primary : AppColors.primary;
    final disabledText = dark
        ? AppDarkColors.textSecondary
        : AppColors.textDisabled;
    final disabledFill = dark ? AppDarkColors.border : AppColors.disabled;

    RoundedRectangleBorder rounded(
      double r, [
      BorderSide side = BorderSide.none,
    ]) => RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(r),
      side: side,
    );
    OutlineInputBorder inputBorder(Color color, [double width = 1]) =>
        OutlineInputBorder(
          borderRadius: BorderRadius.circular(AppRadius.input),
          borderSide: BorderSide(color: color, width: width),
        );
    final buttonText = text.labelLarge!;
    const buttonPadding = EdgeInsets.symmetric(horizontal: 20);

    return ThemeData(
      useMaterial3: true,
      brightness: brightness,
      colorScheme: c,
      textTheme: text,
      scaffoldBackgroundColor: background,
      canvasColor: background,
      dividerColor: border,
      visualDensity: VisualDensity.standard,
      materialTapTargetSize: MaterialTapTargetSize.padded,
      splashFactory: InkSparkle.splashFactory,
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: {
          TargetPlatform.android: FadeForwardsPageTransitionsBuilder(),
        },
      ),
      iconTheme: IconThemeData(color: c.onSurfaceVariant, size: AppSizes.icon),
      appBarTheme: AppBarTheme(
        centerTitle: false,
        backgroundColor: background,
        foregroundColor: c.onSurface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0.5,
        titleTextStyle: text.titleLarge,
        iconTheme: IconThemeData(color: c.onSurface),
      ),
      cardTheme: CardThemeData(
        elevation: 0,
        margin: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
        color: c.surface,
        surfaceTintColor: Colors.transparent,
        shadowColor: c.shadow.withValues(alpha: dark ? 0.4 : 0.06),
        shape: rounded(AppRadius.card, BorderSide(color: border)),
        clipBehavior: Clip.antiAlias,
      ),
      dividerTheme: DividerThemeData(color: border, thickness: 1, space: 1),
      listTileTheme: ListTileThemeData(
        iconColor: c.onSurfaceVariant,
        textColor: c.onSurface,
        titleTextStyle: text.bodyLarge?.copyWith(fontWeight: FontWeight.w500),
        subtitleTextStyle: text.bodySmall,
        contentPadding: const EdgeInsets.symmetric(horizontal: AppSpacing.lg),
        minVerticalPadding: AppSpacing.sm,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: c.surface,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.lg,
          vertical: AppSpacing.lg,
        ),
        constraints: const BoxConstraints(minHeight: AppSizes.button),
        // Placeholders: readable (WCAG AA), still lighter than typed text.
        hintStyle: text.bodyLarge?.copyWith(color: c.onSurfaceVariant),
        labelStyle: text.bodyLarge?.copyWith(color: c.onSurfaceVariant),
        floatingLabelStyle: text.bodyMedium?.copyWith(color: c.primary),
        helperStyle: text.bodySmall,
        errorStyle: text.bodySmall?.copyWith(color: c.error),
        prefixIconColor: c.onSurfaceVariant,
        suffixIconColor: c.onSurfaceVariant,
        border: inputBorder(border),
        enabledBorder: inputBorder(border),
        focusedBorder: inputBorder(indicator, 2),
        errorBorder: inputBorder(c.error),
        focusedErrorBorder: inputBorder(c.error, 2),
        disabledBorder: inputBorder(border.withValues(alpha: 0.6)),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(64, AppSizes.buttonPrimary),
          padding: buttonPadding,
          textStyle: buttonText,
          backgroundColor: c.primary,
          foregroundColor: c.onPrimary,
          disabledBackgroundColor: disabledFill,
          disabledForegroundColor: disabledText,
          shape: rounded(AppRadius.button),
          animationDuration: AppDurations.press,
        ),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          minimumSize: const Size(64, AppSizes.button),
          padding: buttonPadding,
          textStyle: buttonText,
          elevation: 0,
          backgroundColor: c.primaryContainer,
          foregroundColor: c.onPrimaryContainer,
          shape: rounded(AppRadius.button),
          animationDuration: AppDurations.press,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(64, AppSizes.button),
          padding: buttonPadding,
          textStyle: buttonText,
          foregroundColor: c.primary,
          side: BorderSide(color: border),
          shape: rounded(AppRadius.button),
          animationDuration: AppDurations.press,
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          minimumSize: const Size(48, AppSizes.button),
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          textStyle: buttonText,
          foregroundColor: c.primary,
          shape: rounded(AppRadius.buttonSmall),
          animationDuration: AppDurations.press,
        ),
      ),
      iconButtonTheme: IconButtonThemeData(
        style: IconButton.styleFrom(
          minimumSize: const Size(AppSizes.touchTarget, AppSizes.touchTarget),
        ),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: c.primary,
        foregroundColor: c.onPrimary,
        elevation: 2,
        shape: rounded(AppRadius.card),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: c.surface,
        selectedColor: c.primaryContainer,
        side: BorderSide(color: border),
        labelStyle: text.bodyMedium?.copyWith(fontWeight: FontWeight.w500),
        secondaryLabelStyle: text.bodyMedium?.copyWith(
          color: c.onPrimaryContainer,
        ),
        checkmarkColor: c.onPrimaryContainer,
        shape: rounded(AppRadius.pill),
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xs),
      ),
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: SegmentedButton.styleFrom(
          minimumSize: const Size(48, AppSizes.button),
          selectedBackgroundColor: c.primaryContainer,
          selectedForegroundColor: c.onPrimaryContainer,
          side: BorderSide(color: border),
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: c.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 3,
        shape: rounded(AppRadius.dialog),
        titleTextStyle: text.titleLarge,
        contentTextStyle: text.bodyMedium,
      ),
      bottomSheetTheme: BottomSheetThemeData(
        backgroundColor: c.surface,
        surfaceTintColor: Colors.transparent,
        modalBackgroundColor: c.surface,
        showDragHandle: true,
        dragHandleColor: border,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(
            top: Radius.circular(AppRadius.sheet),
          ),
        ),
      ),
      popupMenuTheme: PopupMenuThemeData(
        color: c.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 2,
        shape: rounded(AppRadius.input, BorderSide(color: border)),
        textStyle: text.bodyMedium,
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: c.inverseSurface,
        contentTextStyle: text.bodyMedium?.copyWith(color: c.onInverseSurface),
        actionTextColor: dark
            ? AppColors.primaryHover
            : AppColors.primaryAccent,
        shape: rounded(AppRadius.input),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: c.surface,
        surfaceTintColor: Colors.transparent,
        indicatorColor: c.primaryContainer,
        height: 72,
        labelTextStyle: WidgetStateProperty.resolveWith(
          (s) => text.labelMedium?.copyWith(
            color: s.contains(WidgetState.selected)
                ? c.primary
                : c.onSurfaceVariant,
            fontWeight: s.contains(WidgetState.selected)
                ? FontWeight.w600
                : FontWeight.w500,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (s) => IconThemeData(
            color: s.contains(WidgetState.selected)
                ? c.onPrimaryContainer
                : c.onSurfaceVariant,
          ),
        ),
      ),
      navigationRailTheme: NavigationRailThemeData(
        backgroundColor: c.surface,
        indicatorColor: c.primaryContainer,
        selectedIconTheme: IconThemeData(color: c.onPrimaryContainer),
        unselectedIconTheme: IconThemeData(color: c.onSurfaceVariant),
        selectedLabelTextStyle: text.labelMedium?.copyWith(
          color: c.primary,
          fontWeight: FontWeight.w600,
        ),
        unselectedLabelTextStyle: text.labelMedium?.copyWith(
          color: c.onSurfaceVariant,
        ),
      ),
      tabBarTheme: TabBarThemeData(
        labelColor: c.primary,
        unselectedLabelColor: c.onSurfaceVariant,
        indicatorColor: indicator,
        dividerColor: border,
        labelStyle: text.titleSmall,
        unselectedLabelStyle: text.titleSmall?.copyWith(
          fontWeight: FontWeight.w500,
        ),
      ),
      progressIndicatorTheme: ProgressIndicatorThemeData(
        color: indicator,
        linearTrackColor: c.primaryContainer,
        circularTrackColor: Colors.transparent,
      ),
      switchTheme: SwitchThemeData(
        thumbColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? c.onPrimary : null,
        ),
        trackColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? c.primary : null,
        ),
      ),
      checkboxTheme: CheckboxThemeData(
        fillColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? c.primary : null,
        ),
        shape: rounded(AppRadius.small / 1.5),
      ),
      badgeTheme: BadgeThemeData(
        backgroundColor: dark ? AppDarkColors.accent : const Color(0xFFA14D5E),
        textColor: Colors.white,
      ),
      tooltipTheme: TooltipThemeData(
        decoration: BoxDecoration(
          color: c.inverseSurface,
          borderRadius: BorderRadius.circular(AppRadius.buttonSmall),
        ),
        textStyle: text.bodySmall?.copyWith(color: c.onInverseSurface),
      ),
    );
  }
}
