import 'package:erp/core/config.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('without a build argument the app talks to the local 8080', () {
    expect(apiBase, 'http://127.0.0.1:8080');
  });

  test('plain http is refused in a release build', () {
    expect(
      () => checkApiBase('http://127.0.0.1:8080', release: true),
      throwsStateError,
    );
  });

  test('plain http is allowed in a debug build', () {
    expect(
      () => checkApiBase('http://127.0.0.1:8080', release: false),
      returnsNormally,
    );
  });

  test('https is allowed in a release build', () {
    expect(
      () => checkApiBase('https://erp.example.test', release: true),
      returnsNormally,
    );
  });
}
