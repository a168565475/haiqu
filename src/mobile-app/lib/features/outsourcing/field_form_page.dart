import 'package:material_ui/material_ui.dart';

import '../../design/components/components.dart';
import 'field_form_controller.dart';
import 'outsourcing_api.dart';
import 'record_form_page.dart';
import 'strings.dart';

/// 发料、回货共用的：顶上写哪张单，中间按颜色分段填数。
abstract class FieldFormPage extends RecordFormPage {
  FieldFormPage(this.order, {super.key, this.only = false})
    : super(orderId: order.id);

  /// 从哪张车缝单进来的，合单的是整单的头。
  final OrderRow order;

  /// 只登合单里的这一个颜色。
  final bool only;
}

abstract class FieldFormState<P extends FieldFormPage, F extends FieldForm>
    extends RecordFormState<P, F> {
  Widget head(List<Widget> rows) => SectionBlock(
    lead: TitleBlock(
      name: widget.order.productName,
      soft: widget.order.colorName,
      number: widget.order.taskNumber,
    ),
    children: rows,
  );

  /// [note] 是一行里数字前面的字。
  Widget quantities({
    required String title,
    required String Function(FieldLine line) note,
  }) => SectionBlock(
    title: title,
    action: LinkText(OutsourcingStrings.fillAll, onTap: unlocked(form.fillAll)),
    children: [
      QtyGroups([
        for (final product in form.products)
          if (product.lines.isNotEmpty)
            (
              form.headOf(product),
              [
                for (final line in product.lines)
                  QtyRow(
                    key: ValueKey((product.planId, line.id)),
                    label: line.name,
                    note: note(line),
                    limit: line.open,
                    capped: form.capped,
                    unit: line.unit,
                    value: form.quantityOf(product, line),
                    locked: form.locked,
                    onChanged: (quantity) =>
                        form.setQuantity(product, line, quantity),
                  ),
              ],
            ),
      ]),
    ],
  );
}
