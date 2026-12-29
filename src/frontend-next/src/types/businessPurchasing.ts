/** 业务采购：业务部向外面工厂买成品，和工厂采购无关 */
export interface BizFile {
  id: string;
  name: string;
  content_type: string;
  url: string;
}

export interface BizPage<Row> {
  data: Row[];
  meta: { page: number; page_size: number; total: number; total_pages: number };
}

export interface Versioned<T> {
  data: T;
  etag: string;
}

export type RatingKey = 'quality' | 'price' | 'delivery' | 'cooperation';

export interface BizSupplier extends Record<RatingKey, number | null> {
  id: string;
  full_name: string;
  short_name: string;
  address: string;
  contact: string;
  phone: string;
  wechat: string;
  factory_area: string;
  strengths: string;
  remark: string;
  is_disabled: boolean;
  account: { holder: string; bank: string; number: string; masked: boolean; exists: boolean };
  photos: BizFile[];
  recorded_by: string;
  created_at: string;
}

export interface BuyerCompany {
  id: string;
  full_name: string;
  short_name: string;
  return_address: string;
  is_disabled: boolean;
  has_seal?: boolean;
  seal?: BizFile | null;
  etag?: string;
}

export interface Clause {
  key: string;
  title: string;
  body: string;
  /** 条款里有 {包装} 时，这一单选的包装方式 */
  fill?: string;
}

export interface TaxedPair {
  taxed: string;
  untaxed: string;
}

export interface TemplateContent {
  clauses: Clause[];
  payment_sentences: Record<string, TaxedPair>;
  overridden_sentences: Record<string, TaxedPair>;
  footer: string;
}

export interface TemplateVersion {
  id: string;
  version_number: number;
  content: TemplateContent;
  created_at: string;
}

export interface StaffAlias {
  employee_id: string;
  name: string;
  alias: string;
}

export type PhraseKind = 'PRODUCT' | 'SPEC' | 'NOTE' | 'PACKING';

/** 录单时能直接挑的常用内容 */
export interface Phrase {
  id: string;
  kind: PhraseKind;
  /** 规格才有：哪一项 */
  label: string;
  text: string;
  used_count: number;
  is_default: boolean;
}

export interface BizSettings {
  buyers: BuyerCompany[];
  template: TemplateVersion | null;
  aliases: StaffAlias[];
  phrases: Phrase[];
}

export interface StaffOption {
  id: string;
  name: string;
  alias: string;
  /** 首字母和全拼，打 zs 能找到张三 */
  pinyin: string;
  is_sales: boolean;
  is_middle: boolean;
}

export interface BizOptions {
  buyers: BuyerCompany[];
  suppliers: { id: string; full_name: string; short_name: string; pinyin: string; is_disabled: boolean }[];
  employees: StaffOption[];
  payment_terms: { value: string; label: string }[];
  template: TemplateVersion | null;
  phrases: Phrase[];
  me: string;
}

export type OrderRole = 'salesperson' | 'purchaser' | 'order_follower' | 'inspector';
export type OrderStatus = 'DRAFT' | 'ACTIVE' | 'COMPLETED' | 'CANCELLED';
export type DeliveryKind = 'DATE' | 'AFTER_READY' | 'BATCHES' | 'TEXT';
export type AttachmentUse = 'APPENDIX' | 'ARCHIVE';

export interface OrderRow extends Record<OrderRole, string> {
  id: string;
  order_no: string;
  status: OrderStatus;
  status_label: string;
  supplier_name: string;
  supplier_full_name: string;
  buyer_name: string;
  product_name: string;
  quantity: number;
  unit_price: string;
  amount: string;
  payment_label: string;
  deposit_amount: string | null;
  signed_on: string | null;
  delivery_on: string | null;
  original_received_on: string | null;
  internal_note: string;
}

export interface OrderLine {
  id: string | null;
  key: string;
  color: string;
  color_image: BizFile | null;
  quantity: number | null;
  cartons: string | null;
  unit_price: string | null;
  amount?: string;
  is_sample: boolean;
}

export interface OrderProduct {
  id: string | null;
  name: string;
  specs: { label: string; value: string }[];
  note: string;
  internal_note: string;
  images: BizFile[];
  lines: OrderLine[];
}

export interface OrderBatch {
  id: string | null;
  delivery_on: string | null;
  note: string;
  quantities: Record<string, number>;
}

export interface OrderContent extends Record<OrderRole, string | null> {
  order_no: string;
  buyer: string | null;
  supplier: string | null;
  signed_on: string | null;
  delivery_kind: DeliveryKind;
  delivery_on: string | null;
  delivery_days: number | null;
  delivery_ready_on: string | null;
  delivery_text: string;
  payment_term: string;
  payment_text: string;
  taxed: boolean;
  deposit_overridden: boolean;
  deposit_amount: string | null;
  internal_note: string;
  template_version: string | null;
  template_outdated: boolean;
  /** 这张单子用的那一版条款 */
  template?: TemplateContent | null;
  people: Record<OrderRole, { id: string; name: string } | null>;
  clauses: Clause[];
  products: OrderProduct[];
  batches: OrderBatch[];
  attachments: (BizFile & { use: AttachmentUse })[];
}

export type OrderAction = 'edit' | 'generate' | 'delete' | 'complete' | 'cancel' | 'reopen' | 'original';

export interface OrderDetail extends OrderContent {
  id: string;
  status: OrderStatus;
  status_label: string;
  status_reason: string;
  row: OrderRow;
  buyer_name: string;
  supplier_name: string;
  delivery_label: string;
  totals: { quantity: number; cartons: string; amount: string };
  changed_clauses: string[];
  contract_outdated: boolean;
  contracts: { version_number: number; created_at: string; created_by: string }[];
  original: { received_on: string | null; version_number: number | null; files: BizFile[] };
  /** 生成合同前还差什么 */
  problems: { field: string; message: string }[];
  duplicate_count: number;
  allowed_actions: OrderAction[];
  created_by: string;
  created_at: string;
}

export interface LastPrice {
  unit_price: string;
  color: string;
  taxed: boolean;
  signed_on: string | null;
  supplier_name: string;
  order_no: string | null;
}

export interface LastPrices {
  same_supplier: LastPrice[];
  others: LastPrice[];
}

export interface WorkbenchOrder {
  id: string;
  order_no: string;
  supplier_name: string;
  product_name: string;
  quantity: number;
}

export interface WorkbenchDelivery extends WorkbenchOrder {
  delivery_on: string | null;
  /** 分批的：现在看的是第几批 */
  batch: number | null;
  batch_count: number;
}

interface Listed<Row> {
  count: number;
  rows: Row[];
}

export interface BizWorkbench {
  as_of: string;
  own_only: boolean;
  active: { count: number; amount: string };
  deliveries: WorkbenchDelivery[];
  changed: Listed<WorkbenchOrder>;
  originals: Listed<WorkbenchOrder & { days: number | null }>;
  drafts: Listed<WorkbenchOrder & { updated_at: string }>;
  months: { month: string; amount: string }[];
  suppliers: { supplier: string; name: string; amount: string; orders: number }[];
}
