import { outsourcingPriceError } from '@/utils/outsourcingPrices';
import { isCuttingSource, tubeSourceLabels, wholeTubeQuantity } from '@/utils/tubeOutsourcing';
import type { TubePendingOrderInput } from '@/types/tubeOutsourcing';

type PendingLine = TubePendingOrderInput['lines'][number];
type PendingMaterial = NonNullable<TubePendingOrderInput['materials']>[number];
type PendingProduct = NonNullable<TubePendingOrderInput['products']>[number];
interface EntryMode {
  printEntry: boolean;
  cutting: boolean;
}

const isText = (value: unknown): value is string => typeof value === 'string';
const isPositive = (value: string) => (wholeTubeQuantity(value) || 0) > 0;

function validPrice(line: PendingLine) {
  const unitKnown = line.price_unit === undefined || line.price_unit === 'PIECE' || line.price_unit === 'SQUARE_METER';
  const price = line.unit_price;
  return unitKnown && (price === null || price === undefined || (isText(price) && !outsourcingPriceError(price)));
}

function validLine(line: PendingLine) {
  if (!line || !isText(line.component_identity) || !isText(line.factory_id) || !isText(line.quantity)) return false;
  return isPositive(line.quantity) && validPrice(line);
}

function validMaterial(line: PendingMaterial, isPlan: boolean) {
  if (!line || !isText(line.bom_line_id)) return false;
  if (!isText(line.zone_id) && !(isPlan && line.zone_id === undefined)) return false;
  const bound =
    ('factory_id' in line && isText(line.factory_id)) ||
    ('component_identity' in line && isText(line.component_identity));
  return bound && isText(line.quantity) && /^\d+(?:\.\d{1,4})?$/.test(line.quantity) && Number(line.quantity) > 0;
}

function validMaterials(value: TubePendingOrderInput) {
  const { materials } = value;
  if (materials === undefined) return true;
  if (!Array.isArray(materials) || !materials.every(line => validMaterial(line, value.is_plan === true))) return false;
  return !materials.length || isText(value.material_source_revision);
}

function validSource(kind: string, cutting: boolean) {
  return kind in tubeSourceLabels && isCuttingSource(kind) === cutting;
}

function validHeader(value: TubePendingOrderInput, printEntry: boolean) {
  const required = [
    value?.client_request_id,
    value?.source_revision,
    (printEntry && value?.product_line_id) || value?.schedule_product_id,
    value?.planned_dispatch_date,
    value?.expected_return_date
  ];
  return required.every(item => isText(item) && item.length > 0) && isText(value?.remark);
}

function validProduct(group: PendingProduct, mode: EntryMode) {
  if (!(mode.printEntry ? group.product_line_id : group.schedule_product_id) || !group.source_revision) return false;
  if (!validSource(group.source_kind, mode.cutting) || !Array.isArray(group.lines) || !group.lines.length) return false;
  return group.lines.every(
    line =>
      line.component_identity &&
      line.factory_id &&
      isPositive(line.quantity) &&
      !outsourcingPriceError(line.unit_price ?? '')
  );
}

/** 读回浏览器里的待核对请求。内容不完整就抛错，由页面停用新建，不猜测也不改写 */
export function parsePendingRecord(raw: string, mode: EntryMode): TubePendingOrderInput {
  const value = JSON.parse(raw) as TubePendingOrderInput;
  const complete =
    validHeader(value, mode.printEntry) &&
    (value.zone_id === null || isText(value.zone_id)) &&
    Array.isArray(value.lines) &&
    value.lines.length > 0 &&
    value.lines.every(validLine) &&
    validMaterials(value) &&
    validSource(value.source_kind, mode.cutting) &&
    (!mode.cutting || (isText(value.craft_id) && value.craft_id.length > 0));
  if (!complete) throw new Error('记录不完整');
  const { products } = value;
  if (products === undefined) return value;
  const productsComplete =
    Array.isArray(products) &&
    value.is_plan === true &&
    products.length >= 2 &&
    products.every(group => validProduct(group, mode));
  if (!productsComplete) throw new Error('多产品记录不完整');
  return value;
}
