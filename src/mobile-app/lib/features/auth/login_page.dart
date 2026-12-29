import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_error.dart';
import '../../core/session.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import 'phone_format.dart';
import 'strings.dart';

class LoginPage extends ConsumerStatefulWidget {
  const LoginPage({super.key});

  @override
  ConsumerState<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends ConsumerState<LoginPage> {
  final _phone = TextEditingController();
  final _password = TextEditingController();
  bool _sending = false;
  String? _error;

  String get _username => PhoneFormat.strip(_phone.text);

  bool get _canSend =>
      !_sending && _username.isNotEmpty && _password.text.isNotEmpty;

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!_canSend) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    String? error;
    try {
      await ref.read(sessionProvider.notifier).login(_username, _password.text);
    } on ValidationError {
      error = AuthStrings.wrong;
    } on ApiError {
      error = CommonStrings.notConnected;
    }
    if (!mounted) return;
    setState(() {
      _sending = false;
      _error = error;
    });
  }

  void _edited(String _) => setState(() => _error = null);

  @override
  Widget build(BuildContext context) {
    return BrandScaffold(
      brand: CommonStrings.brand,
      children: [
        AppField(
          label: AuthStrings.phone,
          controller: _phone,
          hint: CommonStrings.inputHint,
          number: true,
          formatters: [PhoneFormat()],
          onChanged: _edited,
        ),
        AppField(
          label: AuthStrings.password,
          controller: _password,
          hint: CommonStrings.inputHint,
          secret: true,
          bad: _error == AuthStrings.wrong,
          onChanged: _edited,
          onSubmitted: _send,
        ),
        if (_error != null) FieldError(_error!),
        SheetButton(
          label: AuthStrings.signIn,
          onPressed: _canSend ? _send : null,
        ),
      ],
    );
  }
}
