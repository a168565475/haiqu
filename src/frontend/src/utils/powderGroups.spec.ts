import { describe, expect, it } from 'vitest'
import { allocateTubeQuantity, groupPowderLines } from './powderGroups'

describe('相同喷塑管件', () => {
  const line = { powder_stock_key: 'wall-07', factory_id: 'factory', expected_return_date: '2026-12-18', price_unit: 'PIECE', unit_price: '2', unit_area_sqm: '0.12' }
  it('按真实管件、加工厂、日期和计价分行，旧记录缺少实物依据时分开', () => {
    const rows = [line, {...line, unit_price: '2.0000'}, {...line, powder_stock_key: 'wall-08'}, {...line, factory_id: 'another'}, {...line, price_unit: 'SQUARE_METER'}, {...line, expected_return_date: '2026-12-19'}, {...line, powder_stock_key: undefined}, {...line, powder_stock_key: undefined}]
    expect(groupPowderLines(rows, row => row).map(g => g.length)).toEqual([2,1,1,1,1,1,1])
  })
  it('按剩余量分整数支，尾数确定且合计守恒', () => {
    expect(allocateTubeQuantity(50, [60,40])).toEqual([30,20])
    expect(allocateTubeQuantity(2, [1,1,1])).toEqual([1,1,0])
    expect(allocateTubeQuantity(5, [0,7])).toEqual([0,5])
  })
})
