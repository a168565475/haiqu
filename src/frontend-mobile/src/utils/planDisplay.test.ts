import { describe, expect, it } from 'vitest'
import { displayProductColor, displayQuantity, progressLabel } from './planDisplay'
import type { MobilePlan } from '@/types/mobilePlan'

describe('计划信息口径', () => {
  it('拆开带潘通前缀的色号和色名，保留已格式化颜色和其他手填原文', () => {
    expect(displayProductColor('潘通色号534C藏青')).toBe('藏青（534C）')
    expect(displayProductColor('PANTONE 16-0726 TCX 卡其')).toBe('卡其（16-0726TCX）')
    expect(displayProductColor('藏青（534C）')).toBe('藏青（534C）')
    expect(displayProductColor('红白拼色')).toBe('红白拼色')
  })
  it('保留大数量及小数，不经过浮点丢失精度', () => {
    expect(displayQuantity('1234567891234567.1200')).toBe('1234567891234567.12')
    expect(displayQuantity('0.0000')).toBe('0')
    expect(displayQuantity(null)).toBe('—')
  })
  it('没有权限的进度不会显示为零', () => {
    expect(progressLabel({ progress: null } as MobilePlan)).toBe('进度不可查看')
    expect(progressLabel({ progress: { status: 'NOT_CONFIGURED', percentage: null } } as MobilePlan)).toBe('待配置工序')
    expect(progressLabel({ progress: { status: 'READY', percentage: 0 } } as MobilePlan)).toBe('0%')
  })
})
