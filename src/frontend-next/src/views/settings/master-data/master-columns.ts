import { formatDateTime } from '@/utils/format';
import type { MasterDataRecord, MasterDataResource } from '@/types/referenceData';

export interface MasterCategory {
  key: string;
  label: string;
  resource: MasterDataResource;
  permissionModel: string;
  countKey: string;
  title: string;
}

export interface MasterColumn {
  key: string;
  label: string;
  minWidth: number;
  /** 窄屏放不下时先不显示 */
  wideOnly?: boolean;
}

export const categories: MasterCategory[] = [
  {
    key: 'country',
    label: '国家 / 地区',
    resource: 'countries',
    permissionModel: 'country',
    countKey: 'countries',
    title: '国家 / 地区'
  },
  {
    key: 'currency',
    label: '币种',
    resource: 'currencies',
    permissionModel: 'currency',
    countKey: 'currencies',
    title: '币种'
  },
  {
    key: 'exchangeRate',
    label: '汇率',
    resource: 'exchange-rates',
    permissionModel: 'exchangerate',
    countKey: 'exchange_rates',
    title: '汇率历史'
  },
  { key: 'unit', label: '单位', resource: 'units', permissionModel: 'unit', countKey: 'units', title: '单位' },
  {
    key: 'incoterm',
    label: 'Incoterms',
    resource: 'incoterms',
    permissionModel: 'incoterm',
    countKey: 'incoterms',
    title: 'Incoterms'
  },
  {
    key: 'paymentMethod',
    label: '付款方式',
    resource: 'payment-methods',
    permissionModel: 'paymentmethod',
    countKey: 'payment_methods',
    title: '付款方式'
  },
  {
    key: 'transportMethod',
    label: '运输方式',
    resource: 'transport-methods',
    permissionModel: 'transportmethod',
    countKey: 'transport_methods',
    title: '运输方式'
  },
  { key: 'port', label: '港口', resource: 'ports', permissionModel: 'port', countKey: 'ports', title: '港口' },
  {
    key: 'courier',
    label: '快递公司',
    resource: 'couriers',
    permissionModel: 'courier',
    countKey: 'couriers',
    title: '快递公司'
  }
];

const englishName: MasterColumn = { key: 'english_name', label: '英文名称', minWidth: 170, wideOnly: true };
const status: MasterColumn = { key: 'status', label: '状态', minWidth: 86 };
const standardVersion: MasterColumn = { key: 'source_version', label: '标准版本', minWidth: 170 };
const plainColumns: MasterColumn[] = [
  { key: 'code', label: '代码', minWidth: 110 },
  { key: 'chinese_name', label: '中文名称', minWidth: 150 },
  englishName,
  status,
  { key: 'description', label: '说明', minWidth: 220 }
];

const columnsByCategory: Record<string, MasterColumn[]> = {
  country: [
    { key: 'code', label: 'Alpha-2', minWidth: 90 },
    { key: 'chinese_name', label: '中文名称', minWidth: 140 },
    { key: 'continent', label: '洲别', minWidth: 90 },
    englishName,
    status,
    { key: 'alpha3_code', label: 'Alpha-3', minWidth: 90 },
    { key: 'numeric_code', label: '数字码', minWidth: 90, wideOnly: true },
    standardVersion
  ],
  currency: [
    { key: 'code', label: '字母码', minWidth: 90 },
    { key: 'chinese_name', label: '中文名称', minWidth: 130 },
    englishName,
    { key: 'symbol', label: '符号', minWidth: 80 },
    { key: 'numeric_code', label: '数字码', minWidth: 90 },
    { key: 'decimal_places', label: '小数位', minWidth: 80 },
    status,
    standardVersion
  ],
  exchangeRate: [
    { key: 'effective_date', label: '生效日期', minWidth: 110 },
    { key: 'base_currency_code', label: '基础币种', minWidth: 90 },
    { key: 'quote_currency_code', label: '目标币种', minWidth: 90 },
    { key: 'rate', label: '汇率', minWidth: 130 },
    { key: 'source_name', label: '来源', minWidth: 130 },
    { key: 'source_version', label: '来源版本', minWidth: 140, wideOnly: true },
    { key: 'entered_by_name', label: '录入人', minWidth: 110 },
    status,
    { key: 'created_at', label: '录入时间', minWidth: 160 }
  ],
  unit: [
    { key: 'code', label: '代码', minWidth: 100 },
    { key: 'chinese_name', label: '中文名称', minWidth: 130 },
    englishName,
    { key: 'symbol', label: '符号', minWidth: 90 },
    { key: 'category', label: '类别', minWidth: 120 },
    { key: 'decimal_places', label: '允许小数位', minWidth: 100 },
    status,
    standardVersion
  ],
  incoterm: [
    { key: 'code', label: '代码', minWidth: 90 },
    { key: 'chinese_name', label: '中文名称', minWidth: 150 },
    englishName,
    { key: 'rules_version', label: '规则版本', minWidth: 110 },
    { key: 'transport_scope', label: '适用运输', minWidth: 170 },
    status,
    standardVersion
  ],
  port: [
    { key: 'code', label: 'UN/LOCODE', minWidth: 110 },
    { key: 'country_name', label: '国家 / 地区', minWidth: 130 },
    { key: 'chinese_name', label: '中文名称', minWidth: 140 },
    englishName,
    { key: 'administrative_area', label: '行政区', minWidth: 130 },
    status,
    standardVersion
  ],
  courier: [
    { key: 'code', label: '代码', minWidth: 100 },
    { key: 'chinese_name', label: '名称', minWidth: 150 },
    englishName,
    { key: 'tracking_url_template', label: '查询地址模板', minWidth: 260 },
    status
  ]
};

export function columnsOf(categoryKey: string, wide: boolean) {
  const columns = columnsByCategory[categoryKey] ?? plainColumns;
  return wide ? columns : columns.filter(column => !column.wideOnly);
}

const continentLabels: Record<string, string> = {
  Africa: '非洲',
  Americas: '美洲',
  Asia: '亚洲',
  Europe: '欧洲',
  Oceania: '大洋洲',
  Antarctica: '南极洲',
  SOUTHEAST_ASIA: '亚洲'
};

export function countryContinent(row: MasterDataRecord): string {
  const extra = 'extra_data' in row ? row.extra_data : {};
  const region = [extra?.region_name, extra?.region].find(value => typeof value === 'string') as string | undefined;
  return (region && (continentLabels[region] || region)) || '其他';
}

export const countryFlagUrl = (code: string) =>
  /^[A-Za-z]{2}$/.test(code) ? `https://flagcdn.com/24x18/${code.toLowerCase()}.png` : '';

const transportScopes: Record<string, string> = {
  ANY_MODE: '任意运输方式',
  SEA_INLAND_WATERWAY: '海运及内河运输'
};

export function cellValue(row: MasterDataRecord, key: string): string {
  if (key === 'continent') return countryContinent(row);
  const value = (row as unknown as Record<string, unknown>)[key];
  if (value === null || value === undefined || value === '') return '—';
  const text = String(value);
  if (key === 'created_at') return formatDateTime(text);
  if (key === 'transport_scope') return transportScopes[text] || text;
  // 汇率去掉末尾多余的 0，不转成浮点数以免丢精度
  if (key === 'rate') return text.replace(/0+$/, '').replace(/\.$/, '');
  return text;
}
