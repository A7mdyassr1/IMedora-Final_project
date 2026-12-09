import 'package:flutter/material.dart';

import '../theme/app_tokens.dart';

/// Design system status badge: a pill with an icon AND a text, never color
/// alone (§7, §14). Colors come from [AppSemantic] / [StatusColors] and stay
/// readable in light and dark themes.
class StatusBadge extends StatelessWidget {
  const StatusBadge({
    super.key,
    required this.label,
    required this.color,
    required this.icon,
  });

  final String label;
  final SemanticColor color;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final b = Theme.of(context).brightness;
    final fg = color.text(b);
    return Container(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md - 2,
        vertical: AppSpacing.xs + 1,
      ),
      decoration: BoxDecoration(
        color: color.background(b),
        borderRadius: BorderRadius.circular(AppRadius.pill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: fg),
          const SizedBox(width: AppSpacing.xs),
          Flexible(
            child: Text(
              label,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.labelMedium
                  ?.copyWith(color: fg, fontWeight: FontWeight.w600),
            ),
          ),
        ],
      ),
    );
  }
}
