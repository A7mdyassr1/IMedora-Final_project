import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart' show Bidi;
import 'package:provider/provider.dart';

import '../../devices/domain/device.dart';
import '../../devices/domain/device_repository.dart';
import '../data/mock_ai_assistant_service.dart';
import '../domain/ai_assistant_service.dart';
import '../domain/chat_message.dart';
import 'ai_chat_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// Used twice: as the "AI" tab (general chat) and, via /assistant?deviceId=...,
/// as a full-screen chat about one device ("Ask AI" on Device Overview).
class AiAssistantScreen extends StatefulWidget {
  const AiAssistantScreen({super.key, this.deviceId});
  final String? deviceId;

  @override
  State<AiAssistantScreen> createState() => _AiAssistantScreenState();
}

class _AiAssistantScreenState extends State<AiAssistantScreen> {
  AiChatController? _chatOrNull;
  AiChatController get _chat => _chatOrNull!;
  final _inputCtrl = TextEditingController();
  final _scroll = ScrollController();
  Device? _device;

  @override
  void initState() {
    super.initState();
    final id = widget.deviceId;
    if (id != null) _loadDevice(id);
  }

  /// Created here (not in initState) so the chat texts use the app language.
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final service = context.read<AiAssistantService>();
    _chatOrNull ??= AiChatController(
      service,
      deviceId: widget.deviceId,
      l10n: context.l10n,
      demo: service is MockAiAssistantService,
    )..addListener(_scrollToBottom);
  }

  @override
  void dispose() {
    _chat
      ..removeListener(_scrollToBottom)
      ..dispose();
    _inputCtrl.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _loadDevice(String id) async {
    final repo = context.read<DeviceRepository>();
    try {
      final d = await repo.getById(id);
      if (mounted) setState(() => _device = d);
    } catch (_) {
      // The chat still works without the context chip.
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      _scroll.animateTo(
        _scroll.position.maxScrollExtent,
        duration: const Duration(milliseconds: 250),
        curve: Curves.easeOut,
      );
    });
  }

  void _send() {
    final text = _inputCtrl.text;
    if (text.trim().isEmpty || !_chat.canSend) return;
    _inputCtrl.clear();
    _chat.ask(text);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(
          widget.deviceId != null
              ? context.l10n.askAi
              : context.l10n.aiAssistant,
        ),
        actions: [
          IconButton(
            tooltip: context.l10n.newChat,
            icon: const Icon(Icons.refresh),
            onPressed: _chat.reset,
          ),
        ],
      ),
      body: ListenableBuilder(
        listenable: _chat,
        builder: (context, _) {
          final messages = _chat.messages;
          final last = messages.last;
          final showFollowUps =
              last.role == ChatRole.assistant &&
              !_chat.isLoading &&
              _chat.error == null &&
              last.followUps.isNotEmpty;

          return Column(
            children: [
              Expanded(
                child: Align(
                  alignment: Alignment.topCenter,
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 720),
                    child: ListView(
                      controller: _scroll,
                      padding: const EdgeInsets.all(AppSpacing.lg),
                      children: [
                        const _DisclaimerBanner(),
                        if (_device != null) _DeviceChip(device: _device!),
                        for (final m in messages) _MessageBubble(message: m),
                        if (showFollowUps)
                          _FollowUps(
                            questions: last.followUps,
                            onTap: _chat.ask,
                          ),
                        if (_chat.isLoading) const _TypingBubble(),
                        if (_chat.error != null)
                          _ErrorBubble(
                            title: _chat.dataAccessOff
                                ? context.l10n.aiDataAccessOffTitle
                                : _chat.unavailable
                                ? context.l10n.aiUnavailable
                                : null,
                            message: context.l10n.msg(_chat.error!),
                            onRetry: _chat.canSend && !_chat.dataAccessOff
                                ? _chat.retry
                                : null,
                          ),
                      ],
                    ),
                  ),
                ),
              ),
              _InputBar(
                controller: _inputCtrl,
                busy: !_chat.canSend,
                onSend: _send,
              ),
            ],
          );
        },
      ),
    );
  }
}

class _DisclaimerBanner extends StatelessWidget {
  const _DisclaimerBanner();

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      color: scheme.secondaryContainer,
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(
              Icons.info_outline,
              size: 20,
              color: scheme.onSecondaryContainer,
            ),
            const SizedBox(width: AppSpacing.md),
            Expanded(
              child: Text(
                "Informational only. I can't replace biomedical engineers or "
                "technicians. In an emergency, follow your hospital's procedures.",
                style: Theme.of(context).textTheme.bodySmall
                    ?.copyWith(color: scheme.onSecondaryContainer),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _DeviceChip extends StatelessWidget {
  const _DeviceChip({required this.device});
  final Device device;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Align(
        alignment: AlignmentDirectional.centerStart,
        child: Chip(
          avatar: const Icon(Icons.monitor_heart_outlined, size: 18),
          label: Text(context.l10n.aboutDevice(device.name, device.deviceCode)),
        ),
      ),
    );
  }
}

class _AssistantAvatar extends StatelessWidget {
  const _AssistantAvatar();

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return CircleAvatar(
      radius: 16,
      backgroundColor: scheme.primaryContainer,
      child: Icon(
        Icons.smart_toy_outlined,
        size: 18,
        color: scheme.onPrimaryContainer,
      ),
    );
  }
}

class _MessageBubble extends StatelessWidget {
  const _MessageBubble({required this.message});
  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final isUser = message.role == ChatRole.user;
    final withheld = message.withheld;
    final bg = isUser
        ? scheme.primary
        : withheld
        ? scheme.errorContainer
        : scheme.surfaceContainerHigh;
    final fg = isUser
        ? scheme.onPrimary
        : withheld
        ? scheme.onErrorContainer
        : scheme.onSurface;

    return Semantics(
      label:
          '${isUser ? context.l10n.you : context.l10n.assistant}: ${message.text}'
          '${message.notice != null ? '. ${message.notice}' : ''}',
      child: ExcludeSemantics(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
          child: Row(
            mainAxisAlignment: isUser
                ? MainAxisAlignment.end
                : MainAxisAlignment.start,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (!isUser) ...[
                const _AssistantAvatar(),
                const SizedBox(width: AppSpacing.sm),
              ],
              Flexible(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 520),
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpacing.md,
                      vertical: AppSpacing.md,
                    ),
                    decoration: BoxDecoration(
                      color: bg,
                      borderRadius: BorderRadius.only(
                        topLeft: const Radius.circular(16),
                        topRight: const Radius.circular(16),
                        bottomLeft: Radius.circular(isUser ? 16 : 4),
                        bottomRight: Radius.circular(isUser ? 4 : 16),
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (withheld)
                          Icon(Icons.block_outlined, size: 14, color: fg),
                        Text(
                          isolateDates(message.text),
                          textDirection: dirOf(message.text),
                          style: TextStyle(color: fg),
                        ),
                        if (message.notice != null) ...[
                          const SizedBox(height: AppSpacing.sm),
                          Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Icon(
                                Icons.info_outline,
                                size: 14,
                                color: scheme.onSurfaceVariant,
                              ),
                              const SizedBox(width: AppSpacing.xs),
                              Expanded(
                                child: Text(
                                  message.notice!,
                                  style: Theme.of(context).textTheme.bodySmall
                                      ?.copyWith(
                                        color: scheme.onSurfaceVariant,
                                        fontStyle: FontStyle.italic,
                                      ),
                                ),
                              ),
                            ],
                          ),
                        ],
                        if (message.details.isNotEmpty)
                          _AnswerDetails(message.details),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _FollowUps extends StatelessWidget {
  const _FollowUps({required this.questions, required this.onTap});
  final List<String> questions;
  final void Function(String) onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsetsDirectional.only(
        start: 40,
        top: AppSpacing.sm,
        bottom: AppSpacing.sm,
      ),
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          for (final q in questions)
            ActionChip(label: Text(q), onPressed: () => onTap(q)),
        ],
      ),
    );
  }
}

class _TypingBubble extends StatelessWidget {
  const _TypingBubble();

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Semantics(
      label: context.l10n.assistantTyping,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
        child: Row(
          children: [
            const _AssistantAvatar(),
            const SizedBox(width: AppSpacing.sm),
            Container(
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.md,
                vertical: AppSpacing.md,
              ),
              decoration: BoxDecoration(
                color: scheme.surfaceContainerHigh,
                borderRadius: BorderRadius.circular(AppRadius.card),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  SizedBox(width: AppSpacing.md),
                  Text(context.l10n.thinking),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ErrorBubble extends StatelessWidget {
  const _ErrorBubble({
    this.title,
    required this.message,
    required this.onRetry,
  });
  final String? title;
  final String message;

  /// Null while sending is paused (429).
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
      child: Container(
        padding: const EdgeInsets.all(AppSpacing.md),
        decoration: BoxDecoration(
          color: scheme.errorContainer,
          borderRadius: BorderRadius.circular(AppRadius.input),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (title != null)
              Padding(
                padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                child: Text(
                  title!,
                  style: TextStyle(
                    color: scheme.onErrorContainer,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            Row(
              children: [
                Icon(Icons.error_outline, color: scheme.onErrorContainer),
                const SizedBox(width: AppSpacing.sm),
                Expanded(
                  child: Text(
                    message,
                    style: TextStyle(color: scheme.onErrorContainer),
                  ),
                ),
              ],
            ),
            TextButton.icon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: Text(context.l10n.tryAgain),
            ),
          ],
        ),
      ),
    );
  }
}

class _InputBar extends StatelessWidget {
  const _InputBar({
    required this.controller,
    required this.busy,
    required this.onSend,
  });
  final TextEditingController controller;
  final bool busy;
  final VoidCallback onSend;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Material(
      color: theme.colorScheme.surfaceContainer,
      child: SafeArea(
        top: false,
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(
                AppSpacing.md,
                AppSpacing.md,
                AppSpacing.md,
                AppSpacing.sm,
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: TextField(
                          controller: controller,
                          minLines: 1,
                          maxLines: 4,
                          textInputAction: TextInputAction.send,
                          textCapitalization: TextCapitalization.sentences,
                          onSubmitted: (_) => onSend(),
                          maxLength: 2000, // backend AI_QUESTION_MAX_CHARS
                          maxLengthEnforcement: MaxLengthEnforcement.enforced,
                          decoration: InputDecoration(
                            hintText: context.l10n.askQuestion,
                            counterText: '',
                          ),
                        ),
                      ),
                      const SizedBox(width: AppSpacing.sm),
                      ValueListenableBuilder<TextEditingValue>(
                        valueListenable: controller,
                        builder: (context, value, _) => IconButton.filled(
                          tooltip: context.l10n.send,
                          onPressed: (busy || value.text.trim().isEmpty)
                              ? null
                              : onSend,
                          icon: const Icon(Icons.send),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    context.l10n.aiDisclaimer,
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// An answer's language may differ from the app's (an Arabic answer in the
/// English app): lay each text out in its own direction.
TextDirection dirOf(String t) =>
    Bidi.detectRtlDirectionality(t) ? TextDirection.rtl : TextDirection.ltr;

/// Keeps 2026-12-20 in its order inside Arabic text, which would otherwise
/// show it as 20-12-2026.
String isolateDates(String t) => t.replaceAllMapped(
  RegExp(r'\b\d{4}-\d{2}-\d{2}\b'),
  (m) => '\u2066${m[0]}\u2069',
);

/// The technical reason of the notice, closed until asked for.
class _AnswerDetails extends StatefulWidget {
  const _AnswerDetails(this.details);
  final List<String> details;

  @override
  State<_AnswerDetails> createState() => _AnswerDetailsState();
}

class _AnswerDetailsState extends State<_AnswerDetails> {
  bool _open = false;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      TextButton(
        onPressed: () => setState(() => _open = !_open),
        child: Text(context.l10n.aiDetails),
      ),
      if (_open)
        for (final line in widget.details)
          Text(
            line,
            textDirection: dirOf(line),
            style: Theme.of(context).textTheme.bodySmall,
          ),
    ],
  );
}
