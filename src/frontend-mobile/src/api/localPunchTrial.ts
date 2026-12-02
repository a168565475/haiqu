import type { PunchAssignment, PunchReportLine } from './attendancePunch'
import { apiClient } from '@/utils/request'
import { createRequestId } from '@/utils/requestId'

export interface LocalPunchSession {
  employeeName: string
  loadAssignments: () => Promise<PunchAssignment[]>
  submitReports: (lines: PunchReportLine[]) => Promise<void>
}

export function createPunchReportSession(employeeName: string, source: 'training' | { employeeId: string; signal: AbortSignal }): LocalPunchSession {
  const training = source === 'training'
  const path = training ? '/api/workshop-training/employee-punch/'
    : '/api/v1/workshop-reporting/trial-employees/' + encodeURIComponent(source.employeeId) + '/punch-reports/'
  let etag = ''
  let requestId = createRequestId()
  return {
    employeeName,
    async loadAssignments() {
      const { data } = await apiClient.get<{ data: { assignments: PunchAssignment[]; etag: string } }>(path, { signal: training ? undefined : source.signal })
      if (!data.data?.etag || !Array.isArray(data.data.assignments)) throw new Error('派工清单不完整，请重新读取。')
      etag = data.data.etag
      return data.data.assignments
    },
    async submitReports(lines) {
      const { data } = await apiClient.post<{ data: { count: number } }>(path, {
        client_request_id: requestId, report_lines: lines,
      }, { headers: { 'If-Match': etag } })
      if (data.data?.count !== lines.length) throw new Error('未收到完整报工结果，请先核对今日报工记录。')
      requestId = createRequestId()
    },
  }
}
