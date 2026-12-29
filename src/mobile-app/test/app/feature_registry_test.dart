import 'package:erp/app/feature_registry.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/features.dart';

void main() {
  test('registry answers only for registered keys and kinds', () {
    final registry = FeatureRegistry([
      fakeModule(entries: ['outsourcing.printing'], kinds: ['order']),
    ]);
    expect(registry.hasEntry('outsourcing.printing'), isTrue);
    expect(registry.hasEntry('outsourcing.sewing'), isFalse);
    expect(registry.hasTarget('order'), isTrue);
    expect(registry.hasTarget('issue'), isFalse);
  });

  test('two modules cannot claim the same entry or kind', () {
    expect(
      () => FeatureRegistry([
        fakeModule(entries: ['a']),
        fakeModule(entries: ['a']),
      ]),
      throwsArgumentError,
    );
    expect(
      () => FeatureRegistry([
        fakeModule(kinds: ['a']),
        fakeModule(kinds: ['a']),
      ]),
      throwsArgumentError,
    );
  });
}
