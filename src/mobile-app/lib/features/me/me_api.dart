import '../../core/api_client.dart';

/// 服务器按这两个名字说哪一项不对。
const currentPasswordField = 'current_password';
const newPasswordField = 'new_password';

Future<void> changePassword(
  ApiClient api, {
  required String current,
  required String next,
}) => api.post(
  '/api/v1/app/password/',
  body: {currentPasswordField: current, newPasswordField: next},
);
