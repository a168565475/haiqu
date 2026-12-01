import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useAuthStore } from '@/stores/auth'
import WorkshopTrainingLink from './WorkshopTrainingLink.vue'

const available = vi.hoisted(() => vi.fn())
vi.mock('@/api/workshopTraining', () => ({ workshopTrainingAvailable: available }))
enableAutoUnmount(afterEach)

describe('手机新手引导入口', () => {
  it('同名员工只按服务端判定，切换身份后丢弃旧请求，退出即隐藏', async () => {
    const pinia = createPinia()
    const auth = useAuthStore(pinia)
    const page = mount(WorkshopTrainingLink, { global: { plugins: [pinia] } })
    const user = { id: 1, username: 'test-a', display_name: '同名主管', employee: null, is_superuser: false, permissions: [] }
    let old!: (value: boolean) => void
    available.mockReturnValueOnce(new Promise(resolve => { old = resolve })).mockResolvedValueOnce(false)
    expect(page.find('a').exists()).toBe(false)
    auth.user = user
    await flushPromises()
    auth.user = { ...user, id: 2 }
    auth.generation++
    await flushPromises()
    old(true); await flushPromises()
    expect(page.find('a').exists()).toBe(false)
    available.mockResolvedValueOnce(true)
    auth.user = user
    auth.generation++
    await flushPromises()
    expect(page.get('a').attributes('href')).toBe('/api/workshop-training/open/?device=mobile')
    expect(page.get('a').text()).toBe('新手引导')
    auth.clear(); await flushPromises()
    expect(page.find('a').exists()).toBe(false)
  })
})
