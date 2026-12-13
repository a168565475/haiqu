export interface HistoricalPayableLine {
  id: string
  party_name: string
  business_date: string
  document_number: string
  task_number: string
  item_name: string
  specification: string
  quantity: string | null
  unit_price: string | null
  amount: string
  source_row: number
  price_basis: 'O' | 'AA' | null
}

export interface HistoricalPayableList {
  data: HistoricalPayableLine[]
  meta: {
    page: number
    page_size: number
    total: number
    party_count: number
    amount_total: string
  }
}
