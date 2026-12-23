export interface MasterField {
  key: string;
  label: string;
  type?: 'text' | 'number' | 'date' | 'textarea' | 'select';
  required?: boolean;
  placeholder?: string;
  options?: Array<{ value: string; label: string }>;
  lookup?: 'countries' | 'currencies';
  max?: number;
}

const code: MasterField = { key: 'code', label: '代码', required: true, placeholder: '请输入大写稳定编码' };
const commonFields: MasterField[] = [
  { key: 'chinese_name', label: '中文名称', required: true },
  { key: 'english_name', label: '英文名称' },
  { key: 'sort_order', label: '排序', type: 'number' },
  { key: 'source_version', label: '标准 / 来源版本' },
  { key: 'description', label: '说明', type: 'textarea' }
];

const extraFields: Record<string, MasterField[]> = {
  country: [
    { key: 'alpha3_code', label: 'Alpha-3', required: true },
    { key: 'numeric_code', label: '数字码', required: true, placeholder: '三位数字，如 156' }
  ],
  currency: [
    { key: 'numeric_code', label: '数字码', required: true, placeholder: '三位数字，如 840' },
    { key: 'decimal_places', label: '小数位', type: 'number', max: 6, required: true },
    { key: 'symbol', label: '符号' }
  ],
  unit: [
    { key: 'symbol', label: '符号' },
    { key: 'category', label: '类别' },
    { key: 'decimal_places', label: '允许小数位', type: 'number', max: 6, required: true }
  ],
  incoterm: [
    { key: 'rules_version', label: '规则版本', required: true, placeholder: '如 2020' },
    {
      key: 'transport_scope',
      label: '适用运输',
      type: 'select',
      required: true,
      options: [
        { value: 'ANY_MODE', label: '任意运输方式' },
        { value: 'SEA_INLAND_WATERWAY', label: '海运及内河运输' }
      ]
    }
  ],
  port: [
    { key: 'country', label: '国家 / 地区', type: 'select', lookup: 'countries', required: true },
    { key: 'administrative_area', label: '行政区' }
  ],
  courier: [{ key: 'tracking_url_template', label: '查询地址模板', placeholder: 'https://example.com/track/{number}' }]
};

/** 汇率更正不能改币种，并且必须写明原因 */
function exchangeRateFields(correcting: boolean): MasterField[] {
  const currencies: MasterField[] = [
    { key: 'base_currency', label: '基础币种', type: 'select', lookup: 'currencies', required: true },
    { key: 'quote_currency', label: '目标币种', type: 'select', lookup: 'currencies', required: true }
  ];
  return [
    ...(correcting ? [] : currencies),
    { key: 'rate', label: '汇率', required: true, placeholder: '必须大于 0' },
    { key: 'effective_date', label: '生效日期', type: 'date', required: true },
    { key: 'source_name', label: '来源', required: true },
    { key: 'source_version', label: '来源版本' },
    {
      key: 'description',
      label: correcting ? '更正原因' : '说明',
      type: 'textarea',
      required: correcting
    }
  ];
}

export function fieldsOf(categoryKey: string, correcting: boolean): MasterField[] {
  if (categoryKey === 'exchangeRate') return exchangeRateFields(correcting);
  return [code, ...(extraFields[categoryKey] ?? []), ...commonFields];
}
