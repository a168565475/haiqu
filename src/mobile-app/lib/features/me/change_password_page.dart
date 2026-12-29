import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_error.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'me_api.dart';
import 'strings.dart';

class ChangePasswordPage extends ConsumerStatefulWidget {
  const ChangePasswordPage({super.key});

  @override
  ConsumerState<ChangePasswordPage> createState() => _ChangePasswordPageState();
}

class _ChangePasswordPageState extends ConsumerState<ChangePasswordPage> {
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _again = TextEditingController();
  bool _sending = false;

  /// 哪一项不对 → 服务器的话。
  Map<String, String> _errors = const {};

  /// 不属于哪一项的，如没连上，显示在最后一行下面。
  String? _general;

  bool get _canSave =>
      !_sending &&
      _current.text.isNotEmpty &&
      _next.text.isNotEmpty &&
      _next.text == _again.text;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _again.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_canSave) return;
    setState(() {
      _sending = true;
      _errors = const {};
      _general = null;
    });
    var errors = const <String, String>{};
    String? general;
    try {
      await changePassword(
        ref.read(apiClientProvider),
        current: _current.text,
        next: _next.text,
      );
      if (mounted) Navigator.pop(context);
      return;
    } on ValidationError catch (error) {
      errors = {
        for (final MapEntry(:key, :value) in error.fields.entries)
          key: value.join(),
      };
      if (errors.isEmpty) general = error.detail;
    } on ApiError {
      general = CommonStrings.notConnected;
    }
    if (!mounted) return;
    setState(() {
      _sending = false;
      _errors = errors;
      _general = general;
    });
  }

  void _edited(String _) => setState(() {
    _errors = const {};
    _general = null;
  });

  @override
  Widget build(BuildContext context) {
    return AppPage(
      header: NavBar(
        title: MeStrings.changePassword,
        onBack: () => Navigator.pop(context),
      ),
      bottom: BottomBar(
        child: PrimaryButton(
          label: MeStrings.save,
          onPressed: _canSave ? _save : null,
        ),
      ),
      children: [
        SectionBlock(
          children: [
            SecretRow(
              label: MeStrings.currentPassword,
              controller: _current,
              hint: CommonStrings.inputHint,
              error: _errors[currentPasswordField],
              onChanged: _edited,
            ),
            SecretRow(
              label: MeStrings.newPassword,
              controller: _next,
              hint: CommonStrings.inputHint,
              error: _errors[newPasswordField],
              onChanged: _edited,
            ),
            SecretRow(
              label: MeStrings.again,
              controller: _again,
              hint: CommonStrings.inputHint,
              error: _general,
              onChanged: _edited,
              onSubmitted: _save,
            ),
          ],
        ),
      ],
    );
  }
}
