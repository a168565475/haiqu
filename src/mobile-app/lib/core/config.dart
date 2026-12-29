/// 接口地址。打包时用 `--dart-define=API_BASE=https://…` 换。
const apiBase = String.fromEnvironment(
  'API_BASE',
  defaultValue: 'http://127.0.0.1:8080',
);

/// 正式包只许连 HTTPS：安卓的明文开关管不到 Dart 自己的网络层，在这里拦。
void checkApiBase(String base, {required bool release}) {
  if (release && !base.startsWith('https://')) {
    throw StateError('正式包的 API_BASE 必须是 https 地址');
  }
}
