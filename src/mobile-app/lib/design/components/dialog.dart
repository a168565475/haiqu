import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';
import 'num.dart';
import 'tap.dart';

enum DialogAnswer { accept, reject }

/// 弹一句话出来，点外面不会关。只有一个按钮的，按手机的返回键也能关；
/// 两个按钮的必须选一个。
///
/// 给了 [onAccept] 时，按蓝的先去办它，办的时候两个按钮都按不动：回来是空的
/// 才关；回来一句话就不关，按钮上面用红字写出来，还能再按。
Future<DialogAnswer?> showAppDialog(
  BuildContext context, {
  required String title,
  String? strong,
  String? text,
  String? reject,
  required String accept,
  Future<String?> Function()? onAccept,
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
        child: _Asking(
          onAccept: onAccept,
          builder: (note, onReject, onAccept) => AppDialog(
            title: title,
            strong: strong,
            text: text,
            note: note,
            reject: reject,
            onReject: onReject,
            accept: accept,
            onAccept: onAccept,
          ),
        ),
      ),
    ),
  ),
);

/// 记着弹出来的这一次办到哪了。
class _Asking extends StatefulWidget {
  const _Asking({required this.onAccept, required this.builder});

  final Future<String?> Function()? onAccept;
  final Widget Function(
    String? note,
    VoidCallback? onReject,
    VoidCallback? onAccept,
  )
  builder;

  @override
  State<_Asking> createState() => _AskingState();
}

class _AskingState extends State<_Asking> {
  bool _busy = false;
  String? _note;

  void _close(DialogAnswer answer) => Navigator.pop(context, answer);

  Future<void> _accept() async {
    final onAccept = widget.onAccept;
    if (onAccept != null) {
      setState(() => _busy = true);
      final note = await onAccept();
      if (!mounted) return;
      if (note != null) {
        setState(() {
          _busy = false;
          _note = note;
        });
        return;
      }
    }
    _close(DialogAnswer.accept);
  }

  @override
  Widget build(BuildContext context) => widget.builder(
    _note,
    _busy ? null : () => _close(DialogAnswer.reject),
    _busy ? null : _accept,
  );
}

/// `.dlg`：标题，黑字一行，灰字一段，一个或两个按钮。
class AppDialog extends StatelessWidget {
  const AppDialog({
    super.key,
    required this.title,
    this.strong,
    this.text,
    this.note,
    this.reject,
    this.onReject,
    required this.accept,
    required this.onAccept,
  });

  final String title;
  final String? strong;
  final String? text;

  /// 按钮上面的一句红字，如没收到结果。
  final String? note;

  /// 左边灰的按钮，没有就只有一个蓝的。
  final String? reject;
  final VoidCallback? onReject;
  final String accept;

  /// 空的就是按不动，和主按钮一样变淡。
  final VoidCallback? onAccept;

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
              if (note != null) ...[
                SizedBox(height: tokens.space.dialogText),
                Label(
                  note!,
                  style: tokens.text.note.copyWith(color: tokens.red),
                ),
              ],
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
                    fill: onAccept == null ? tokens.accentOff : tokens.accent,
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
