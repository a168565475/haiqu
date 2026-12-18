import { expect, it } from 'vitest'
import { apiClient } from './request'
import { fetchLeadCompanies, fetchLeadCompany, fetchLeadCompanyOptions } from './outreach'

it('客户列表与筛选选项允许等待 15 秒，客户详情保留 5 秒默认值', async () => {
  const adapter = apiClient.defaults.adapter
  const requests: Array<[string | undefined, number | undefined]> = []
  apiClient.defaults.adapter = async config => {
    requests.push([config.url, config.timeout])
    return { data: { data: [] }, status: 200, statusText: 'OK', headers: {}, config }
  }
  try {
    await fetchLeadCompanies({ page: 1, page_size: 20 })
    await fetchLeadCompanyOptions()
    await fetchLeadCompany('sample')
    expect(requests).toEqual([
      ['/api/v1/outreach/companies/', 15000],
      ['/api/v1/outreach/companies/options/', 15000],
      ['/api/v1/outreach/companies/sample/', 5000],
    ])
  } finally {
    apiClient.defaults.adapter = adapter
  }
})
