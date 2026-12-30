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
  /** 四项评分的平均，没打过分的是空的 */
  overall: number | null;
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

/** 提醒设置，和按现在的设置今天会发给谁 */
export interface ReminderRule {
  enabled: boolean;
  delivery_days: number[];
  invoice_days: number;
  last_run_on: string | null;
  today: { name: string; title: string; body: string }[];
  /** 今天该收到、但没有查看权限的人 */
  missed: string[];
}

/** 审批单上的一个格子；表格里还有格子 */
export interface ApprovalField {
  key: string;
  name: string;
  component: string;
  required: boolean;
  options: string[];
  fillable: boolean;
  children?: ApprovalField[];
}
export interface ApprovalRule {
  source: string;
  text?: string;
  choices?: Record<string, string>;
}
/** 货款走哪张钉钉审批单；密钥不回显 */
export interface ApprovalSetting {
  enabled: boolean;
  client_id: string;
  configured: boolean;
  process_code: string;
  form_name: string;
  fields: ApprovalField[];
  mapping: Record<string, ApprovalRule>;
  /** 还差什么才能打开 */
  problems: string[];
  sources: { key: string; label: string }[];
  /** 每种格子能填什么 */
  allowed: Record<string, string[]>;
  people: { employee_id: string; name: string; mobile: string; found: boolean }[];
  failure: { order_no: string; error: string; at: string } | null;
}

/** 样品费发到哪个钉钉群；地址和密钥不回显 */
export interface RobotSetting {
  enabled: boolean;
  configured: boolean;
  last: { title: string; sent: boolean; error: string; at: string } | null;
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
  /** 付款一级一级批，每级几个人都行；payers 是批完付款的人 */
  approvers: { steps: string[][]; payers: string[] };
  /** 打开了钉钉审批的才给设置 */
  dingtalk: boolean;
  /** 谁审盖章合同 */
  reviewers: string[];
  everyone: { id: string; name: string; pinyin: string }[];
}

export interface StaffOption {
  id: string;
  name: string;
  alias: string;
  /** 首字母和全拼，打 zs 能找到张三 */
  pinyin: string;
  /** 能填在订单的哪几格：业务员、采购、跟单、验货各从自己的部门选 */
  jobs: OrderRole[];
}

export interface BizOptions {
  buyers: BuyerCompany[];
  suppliers: { id: string; full_name: string; short_name: string; pinyin: string; is_disabled: boolean }[];
  employees: StaffOption[];
  payment_terms: { value: string; label: string }[];
  template: TemplateVersion | null;
  phrases: Phrase[];
  me: string;
  /** 业务员看不到供应商是哪家 */
  sees_supplier: boolean;
}

export type OrderRole = 'salesperson' | 'purchaser' | 'order_follower' | 'inspector';
export type OrderStatus = 'DRAFT' | 'ACTIVE' | 'COMPLETED' | 'CANCELLED';
export type DeliveryKind = 'DATE' | 'AFTER_READY' | 'BATCHES' | 'TEXT';
export type AttachmentUse = 'APPENDIX' | 'ARCHIVE';

/** 走到哪一步，和后端 stages.py 一致 */
export type OrderStage =
  | 'DRAFT'
  | 'NO_SUPPLIER'
  | 'NO_CONTRACT'
  | 'TO_SIGN'
  | 'TO_REVIEW'
  | 'REJECTED'
  | 'PAYABLE'
  | 'RUNNING'
  | 'COMPLETED'
  | 'CANCELLED';

export interface OrderRow extends Record<OrderRole, string> {
  id: string;
  stage: OrderStage;
  stage_label: string;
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
  deposit_paid_on: string | null;
  /** 应付减定金，登记表上的“余款金额” */
  balance: string;
  balance_paid_on: string | null;
  owing: string;
  invoice: InvoiceState;
  /** 导进来的旧合同，没有付款和出货记录 */
  historic: boolean;
  shipped_on: string | null;
  shipped: number;
  /** 出货减数量；还没出货是 null */
  difference: number | null;
}

/** 不含税、没收到、收到一部分、收齐 */
export type InvoiceState = 'UNTAXED' | 'MISSING' | 'PART' | 'RECEIVED';
export type PaymentKind = 'DEPOSIT' | 'BALANCE' | 'SAMPLE';
export type PaymentStatus = 'PENDING' | 'APPROVED' | 'PAID' | 'REJECTED' | 'WITHDRAWN';
export type PaymentAction = 'approve' | 'reject' | 'withdraw' | 'pay' | 'undo' | 'resend';

export interface PaymentStep {
  state: 'done' | 'rejected' | 'now' | 'later';
  who: string[];
  at: string | null;
  reason: string;
}

export interface Payment {
  id: string;
  etag: string;
  kind: PaymentKind;
  kind_label: string;
  status: PaymentStatus;
  status_label: string;
  amount: string;
  note: string;
  /** 申请时该提醒审批人的 */
  warnings: string[];
  order_id: string | null;
  sample_id: string | null;
  source_no: string;
  product_name: string;
  /** 用哪家公司付；第一个批的人定 */
  payer: { id: string; name: string } | null;
  /** 批完谁付款 */
  cashiers: string[];
  /** 批到哪了，照先后排；不用批的是空的 */
  steps: PaymentStep[];
  supplier_name: string;
  payee: { holder: string; bank: string; number: string };
  applied_by: string;
  applied_at: string;
  decided_by: string;
  decided_at: string | null;
  reason: string;
  paid_on: string | null;
  paid_by: string;
  receipts: BizFile[];
  /** 没发到钉钉群的原因 */
  robot_error: string;
  /** 没发到钉钉审批的原因 */
  approval_error: string;
  in_dingtalk: boolean;
  allowed_actions: PaymentAction[];
}

export interface PaymentPage extends BizPage<Payment> {
  counts: { PENDING: number; APPROVED: number };
}

export type RecordKind = 'shipment' | 'invoice' | 'adjustment' | 'refund';

export interface OrderProgress {
  money: Record<
    'goods' | 'adjusted' | 'payable' | 'paid' | 'refunded' | 'owing' | 'in_flight' | 'available' | 'invoiced',
    string
  >;
  has_account: boolean;
  payments: Payment[];
  /** 出一次货一条，先出的在前；by 是谁登记的 */
  shipments: { id: string; shipped_on: string; quantity: number; batch: number | null; note: string; by: string }[];
  batch_progress: { id: string; delivery_on: string | null; quantity: number; shipped: number }[];
  invoices: { id: string; received_on: string; amount: string; files: BizFile[] }[];
  adjustments: {
    id: string;
    kind: 'ADJUST' | 'REFUND' | 'SAMPLE_OFFSET';
    kind_label: string;
    amount: string;
    happened_on: string;
    reason: string;
    /** 样品费抵的，要到样品单里改 */
    fixed: boolean;
  }[];
  /** 点“完成”时还没办的 */
  unfinished: string[];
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

export type OrderAction =
  | 'edit'
  | 'generate'
  | 'delete'
  | 'complete'
  | 'cancel'
  | 'reopen'
  | 'choose_supplier'
  | 'submit_review'
  | 'review_approve'
  | 'review_reject'
  | 'apply'
  | 'record'
  | 'refund'
  /** 下载合同；合同上印着供应商，业务员没有 */
  | 'download';

export interface OrderDetail extends OrderContent, OrderProgress {
  id: string;
  status: OrderStatus;
  status_label: string;
  status_reason: string;
  steps: OrderSteps;
  /** 从哪份旧 Excel 导进来的，自己录的是空的 */
  imported_from: string;
  row: OrderRow;
  buyer_name: string;
  supplier_name: string;
  delivery_label: string;
  totals: { quantity: number; cartons: string; amount: string };
  changed_clauses: string[];
  contract_outdated: boolean;
  contracts: { version_number: number; created_at: string; created_by: string; signed: BizFile[] }[];
  /** 印在合同上的条款，空都填好了 */
  paper: { clauses: { key: string; title: string; body: string }[]; footer: string; batches: string[] };
  /** 供应商盖过章的合同审到哪了 */
  review: {
    status: '' | 'PENDING' | 'APPROVED' | 'REJECTED';
    label: string;
    files: BizFile[];
    sent_by: string;
    sent_at: string | null;
    by: string;
    at: string | null;
    reason: string;
    reviewers: string[];
  };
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

export type WorkbenchStepKey = 'supplier' | 'contract' | 'signed' | 'review' | 'pay' | 'ship' | 'invoice';
export interface WorkbenchStep {
  /** now 现在该办；part 办了一部分、还没轮到下一次；none 不用办，或者以前没记 */
  state: 'done' | 'now' | 'part' | 'todo' | 'none';
  note: string;
  percent: number | null;
  late: boolean;
  /** 办完的时间，只有订单详情里有；付款、出货、收票只到哪天 */
  on?: string | null;
}
export type OrderSteps = Record<WorkbenchStepKey, WorkbenchStep>;

interface PlannedRow {
  order: string;
  order_no: string;
  supplier: string;
  supplier_name: string;
  /** 哪天；没定交期的是空的 */
  on: string | null;
  amount: string;
}
/** 还没出的货，分批的一批一条 */
export interface PlannedGoods extends PlannedRow {
  batch: number | null;
  quantity: number;
}
/** 还没付的钱，照付款方式算出哪天该付 */
export interface PlannedBill extends PlannedRow {
  deposit: boolean;
}

export interface BizWorkbench {
  as_of: string;
  /** 看得到哪些订单 */
  scope: 'ALL' | 'TEAM' | 'OWN';
  /** 业务员看不到供应商是哪家 */
  sees_supplier: boolean;
  /** 下一个正月初一 */
  new_year: string | null;
  /** 进行中的有几张 */
  active: number;
  goods: PlannedGoods[];
  bills: PlannedBill[];
  /** unrecorded：旧合同里没登记过付款的有几张 */
  money: Record<'payable' | 'paid' | 'in_flight' | 'owing', string> & { unrecorded: number };
  /** 每一步卡着几张 */
  waiting: Record<WorkbenchStepKey, number>;
  payments: Record<'pending' | 'approved', { count: number; amount: string }>;
  refunds: { count: number; amount: string };
  people: { id: string; name: string; orders: number; quantity: number; amount: string }[];
  months: { month: string; amount: string }[];
}

export type SampleRefund = '' | 'WAITING' | 'REFUNDED' | 'OFFSET' | 'NOT_NEEDED';
export type SampleAction = 'edit' | 'delete' | 'apply';
/** 印在样品生产任务单上的 */
export type SampleSheetField = 'model_no' | 'coating' | 'packing' | 'specification' | 'print_note';

export interface Sample extends Record<SampleSheetField, string> {
  id: string;
  etag: string;
  sample_no: string;
  name: string;
  quantity: number | null;
  supplier: string | null;
  supplier_name: string;
  has_account: boolean;
  purchaser: string;
  salesperson: string;
  people: Record<'purchaser' | 'salesperson', { id: string; name: string } | null>;
  fee: string | null;
  fee_paid_on: string | null;
  ordered_on: string | null;
  due_on: string | null;
  is_ordered: boolean | null;
  refund: SampleRefund;
  refund_label: string;
  refunded_on: string | null;
  offset_order: { id: string; order_no: string } | null;
  remark: string;
  images: BizFile[];
  payment_status: PaymentStatus | '';
  payment_label: string;
  robot_error: string;
  allowed_actions: SampleAction[];
}
