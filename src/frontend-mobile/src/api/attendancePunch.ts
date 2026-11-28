import { apiClient } from '@/utils/request'

export interface AttendanceLocation {
  name: string
  detail: string
  latitude: number
  longitude: number
  radius_m: number
}

export interface PunchStatus {
  employee_name: string
  date: string
  rule_name: string
  locations: AttendanceLocation[]
  records: Array<{ kind: string; time: string; location: string; exception: string }>
  blocked_reason: string
  etag: string
}

export interface PunchReceipt { time: string; location: string }
export interface Coordinates { latitude: number; longitude: number }

const path = '/api/v1/attendance/punch/'

export async function getPunchStatus() {
  return (await apiClient.get<{ data: PunchStatus }>(path)).data.data
}

export async function submitPunch(position: Coordinates, etag: string) {
  return (await apiClient.post<{ data: PunchReceipt }>(path, position, {
    headers: { 'If-Match': etag },
  })).data.data
}
