import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

enum DialogAnswer { accept, reject }

/// 弹一句话出来，点外面不会关。只有一个按钮的，按手机的返回键也能关；
/// 两个按钮的必须选一个。
Future<DialogAnswer?> showAppDialog(
  BuildContext context, {
  required String title,
  String? strong,
  String? text,
  String? reject,
  required String accept,
}) => showGeneralDialog<DialogAnswer>(
  context: context,
  barrierColor: context.tokens.shade,
  transitionDuration: Duration.zero,
  pageBuilder: (context, _, _) => Center(
    // 比正中间高一点，稿子上是自己高度的 4%。
    child: FractionalTranslation(
      translation: const Offset(0, -0.04),
      child: PopScope(
        canPop: reject == null,
        child: AppDialog(
          title: title,
          strong: strong,
          text: text,
          reject: reject,
          onReject: () => Navigator.pop(context, DialogAnswer.reject),
          accept: accept,
          onAccept: () => Navigator.pop(context, DialogAnswer.accept),
        ),
      ),
    ),
  ),
);

/// `.dlg`：标题，黑字一行，灰字一段，一个或两个按钮。
class AppDialog extends StatelessWidget {
  const AppDialog({
    super.key,
    required this.title,
    this.strong,
    this.text,
    this.reject,
    this.onReject,
    required this.accept,
    required this.onAccept,
  });

  final String title;
  final String? strong;
  final String? text;

  /// 左边灰的按钮，没有就只有一个蓝的。
  final String? reject;
  final VoidCallback? onReject;
  final String accept;
  final VoidCallback onAccept;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: tokens.space.dialogEdge),
      child: Material(
        color: tokens.paper,
        borderRadius: BorderRadius.circular(tokens.radius.dialog),
        child: Padding(
          padding: EdgeInsets.fromLTRB(
            tokens.space.dialogX,
            tokens.space.dialogTop,
            tokens.space.dialogX,
            tokens.space.dialogBottom,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Label(
                title,
                style: tokens.text.dialogTitle.copyWith(color: tokens.ink),
              ),
              if (strong != null || text != null)
                SizedBox(height: tokens.space.dialogText),
              if (strong != null) _words(context, strong!, strong: true),
              if (text != null) _words(context, text!, strong: false),
              SizedBox(height: tokens.space.dialogButtons),
              Row(
                spacing: tokens.space.dialogButtonGap,
                children: [
                  if (reject != null)
                    _button(
                      context,
                      reject!,
                      onReject,
                      ink: tokens.ink,
                      fill: tokens.reject,
                    ),
                  _button(
                    context,
                    accept,
                    onAccept,
                    ink: tokens.paper,
                    fill: tokens.accent,
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _words(BuildContext context, String words, {required bool strong}) {
    final tokens = context.tokens;
    final gap = WidgetSpan(child: SizedBox(width: tokens.space.dialogNumber));
    return Label.rich(
      TextSpan(
        children: [
          for (final part in splitNumbers(words))
            if (part.isNumber) ...[
              gap,
              TextSpan(text: part.text, style: tokens.text.dialogNumber),
              gap,
            ] else
              TextSpan(text: part.text),
        ],
      ),
      style: tokens.text.dialogText.copyWith(
        color: strong ? tokens.ink : tokens.t2,
        fontWeight: strong ? FontWeight.w500 : null,
      ),
    );
  }

  Widget _button(
    BuildContext context,
    String label,
    VoidCallback? onTap, {
    required Color ink,
    required Color fill,
  }) {
    final tokens = context.tokens;
    return Expanded(
      child: Tap(
        onTap: onTap,
        child: Container(
          height: tokens.size.smallButton,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: fill,
            borderRadius: BorderRadius.circular(tokens.radius.key),
          ),
          child: Label(
            label,
            maxLines: 1,
            style: tokens.text.smallButton.copyWith(color: ink),
          ),
        ),
      ),
    );
  }
}
