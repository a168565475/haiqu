import { apiClient } from './request'
import type { DirectoryEntryQuery, DirectoryResponse, DirectoryEntriesResponse } from '@/types/financeLedgerDirectory'

const directory = '/api/v1/finance/supplier-ledger/directory/'

export async function fetchLedgerDirectory(signal: AbortSignal) {
  return (await apiClient.get<DirectoryResponse>(directory, { signal })).data
}

export async function fetchLedgerDirectoryEntries(code: string, params: DirectoryEntryQuery, signal: AbortSignal) {
  return (await apiClient.get<DirectoryEntriesResponse>(directory + encodeURIComponent(code) + '/entries/', { params, signal })).data
}
