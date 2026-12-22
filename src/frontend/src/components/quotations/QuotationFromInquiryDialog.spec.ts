import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchInquiryQuotationContext } from '@/api/quotations'
import { fetchAllMasterDataRecords } from '@/api/referenceData'
import QuotationFromInquiryDialog from './QuotationFromInquiryDialog.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/api/quotations', () => ({ createQuotationFromInquiry: vi.fn(), fetchInquiryQuotationContext: vi.fn() }))
vi.mock('@/api/referenceData', () => ({ fetchAllMasterDataRecords: vi.fn() }))
vi.mock('@/components/inquiries/InquiryActionDialog.vue', () => ({ default: { template: '<div><slot /></div>' } }))

let wrapper: ReturnType<typeof mount> | undefined
afterEach(() => { wrapper?.unmount(); wrapper = undefined })

describe('询盘创建报价弹窗', () => {
  it('来源产品明细说明目标价按币种带入报价单价的规则', async () => {
    vi.mocked(fetchInquiryQuotationContext).mockResolvedValue({
      data: {
        inquiry: {
          id: 'inquiry-1', inquiry_number: 'INQ-TEST', subject: '测试询盘', status: 'READY_FOR_QUOTE', status_label: '待报价',
          customer_id: 'customer-1', customer_name: '测试客户', owner_name: '测试员工',
          items: [{ id: 'item-1', product_description: '测试产品', specification: '', quantity: '1', unit_code: 'PCS', target_currency_code: 'USD' }],
        },
        preflight: [{ code: 'ITEMS', label: '核心产品需求已填写', passed: true }],
        entities: [{ id: 'entity-1', entity_code: 'ENTITY-1', legal_name: '测试主体', registration_country_code: 'CN' }],
        requires_entity: false, can_create_entity: false, default_subject: '测试报价', default_currency_code: 'USD',
        existing_quotations: [], allowed: { create_quote: true },
      },
      etag: '"1"',
    })
    vi.mocked(fetchAllMasterDataRecords).mockResolvedValue([])

    wrapper = mount(QuotationFromInquiryDialog, {
      props: { modelValue: true, inquiryId: 'inquiry-1', inquiryEtag: '"1"' },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()

    const notice = wrapper.findAll('.inquiry-notice').find(item => item.text().includes('来源产品明细'))!
    expect(notice.text()).toContain('目标价与报价币种相同或未填币种时带入报价单价')
    expect(notice.text()).toContain('币种不同时单价留空，由报价人员录入')
  })
})
