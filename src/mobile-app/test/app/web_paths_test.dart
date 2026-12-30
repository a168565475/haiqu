import 'package:erp/app/feature_registry.dart';
import 'package:erp/app/web_paths.dart';
import 'package:erp/features/outsourcing/module.dart';
import 'package:erp/features/wages/module.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/assistant.dart';

void main() {
  WebPaths paths(Set<String> entries) =>
      WebPaths(FeatureRegistry([outsourcingModule, wagesModule]), entries);
  final all = paths({
    'outsourcing.printing',
    'outsourcing.sewing',
    'workshop.wages',
  });

  test('every address the phone has a page for', () {
    for (final (path, target) in [
      ('/workshop/wage-schemes', {'kind': 'wage_approvals'}),
      ('/workshop/wage-schemes/$wageId', {'kind': 'wage', 'id': wageId}),
      ('/workshop/wage-approval/$wageId', {'kind': 'wage', 'id': wageId}),
      ('/workshop/outsourcing', {'kind': 'outsourcing_list'}),
      (
        '/workshop/outsourcing/tube/$orderId',
        {'kind': 'outsourcing_order', 'id': orderId},
      ),
    ]) {
      expect(all.resolve(path), target, reason: path);
      expect(all.resolve('$path?status=TO_APPROVE&page=2'), target);
      expect(all.resolve('$path/'), target);
      expect(all.resolve('$path#x'), target);
    }
  });

  test('the others are for the computer', () {
    for (final path in [
      '',
      '/',
      '/production-tasks/$orderId',
      '/workshop/wage-schemes/new',
      '/workshop/wage-schemes/$wageId/change',
      '/workshop/outsourcing/tube/new',
      '/workshop/outsourcing-movements',
      '/workshop/outsourcing/screen-printing/new',
      'https://example.com/workshop/outsourcing',
      '//example.com/workshop/outsourcing',
      '%',
    ]) {
      expect(all.resolve(path), isNull, reason: path);
    }
  });

  test('only where this person has the way in', () {
    final outside = paths({'outsourcing.sewing'});
    expect(outside.resolve('/workshop/outsourcing'), isNotNull);
    expect(outside.resolve('/workshop/outsourcing/tube/$orderId'), isNotNull);
    expect(outside.resolve('/workshop/wage-schemes'), isNull);
    expect(outside.resolve('/workshop/wage-schemes/$wageId'), isNull);
    final chief = paths({'workshop.wages'});
    expect(chief.resolve('/workshop/outsourcing'), isNull);
    expect(chief.resolve('/workshop/wage-schemes'), isNotNull);
    expect(paths({}).resolve('/workshop/outsourcing'), isNull);
  });
}
