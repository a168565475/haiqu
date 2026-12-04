<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { isAxiosError } from 'axios'
import { Empty as VanEmpty, Icon as VanIcon, List as VanList, PullRefresh as VanPullRefresh, Search as VanSearch } from 'vant'
import 'vant/es/empty/style'
import 'vant/es/icon/style'
import 'vant/es/list/style'
import 'vant/es/pull-refresh/style'
import 'vant/es/search/style'
import { fetchMobileOutsourcingOrders } from '@/api/outsourcingMobile'
import OutsourcingProgressCard from './OutsourcingProgressCard.vue'
import WorkbenchBackButton from './WorkbenchBackButton.vue'
import { useMobileList } from '@/kit/useMobileList'
import {
  canEnterPrintingOutsourcing,
  canEnterSewingOutsourcing,
  canTransferPrintedPieces,
} from '@/registry/modules'
import { useAuthStore } from '@/stores/auth'
import type { MobileOutsourcingRow, OutsourcingFactoryOption } from '@/types/outsourcingMobile'
import { errorMessage } from '@/utils/errors'
import { shanghaiToday } from '@/utils/reporting'

const props = defineProps<{
  craftCode: 'SEWING' | 'SCREEN_PRINTING'
}>()

const router = useRouter()
const filtersOpen = ref(false)
const today = ref(shanghaiToday())
const weekday = computed(() => new Intl.DateTimeFormat('zh-CN', {weekday: 'short', timeZone: 'Asia/Shanghai'}).format(new Date(today.value + 'T00:00:00+08:00')))
const auth = useAuthStore()
const selectedStatus = ref<'' | 'PROCESSING' | 'PENDING_DISPATCH' | 'COMPLETED'>('')

const warehouseMode = ref(canTransferPrintedPieces(auth.hasPermission))
const dualAccess = ref(false)
const factoryId = ref('')
const factories = ref<OutsourcingFactoryOption[]>([])

const statusFilters = [
  { value: '', label: '全部' },
  { value: 'PROCESSING', label: '加工中' },
  { value: 'PENDING_DISPATCH', label: '待外发' },
  { value: 'COMPLETED', label: '已完成' },
] as const

const title = computed(() => (props.craftCode === 'SEWING' ? '车缝外发' : '丝印外发'))
const allowed = computed(() =>
  props.craftCode === 'SEWING'
    ? canEnterSewingOutsourcing(auth.hasPermission)
    : canEnterPrintingOutsourcing(auth.hasPermission),
)
const canPickup = computed(() =>
  props.craftCode === 'SCREEN_PRINTING' && canTransferPrintedPieces(auth.hasPermission),
)

const loadedPages = new Map<string, number>()
const changedRows = new Set<string>()
const refreshError = ref('')
let listVersion = 0

const list = useMobileList<MobileOutsourcingRow>({
  pageSize: 12,
  temporaryErrorText: `${title.value}资料暂时无法读取，请稍后重试`,
  fallbackError: `${title.value}列表读取失败，请重试`,
  fetcher: async (query, signal) => {
    if (query.page === 1) {
      listVersion++
      loadedPages.clear()
      changedRows.clear()
      refreshError.value = ''
    }
    const result = await fetchMobileOutsourcingOrders({
      craftCode: props.craftCode,
      hasPermission: auth.hasPermission,
      generation: auth.generation,
      page: query.page,
      pageSize: query.page_size,
      search: query.search,
      status: selectedStatus.value || undefined,
      factoryId: factoryId.value,
      warehouse: warehouseMode.value,
      signal,
    })
    if (!signal.aborted) for (const row of result.data) loadedPages.set(row.row_key, query.page)
    if (!signal.aborted && result.options) {
      factories.value = result.options.factories
      dualAccess.value = result.options.dualAccess
      warehouseMode.value = result.options.warehouseMode
    }
    return result
  },
})

function markChanged(event: Event) {
  const {printId, printGroupId, sewingId, sewingGroupId} = (event as CustomEvent).detail
  for (const row of list.items.value) {
    if (row.id === printId || row.id === sewingId || (row.sewing_group_id && [printGroupId, sewingGroupId].includes(row.sewing_group_id))) {
      changedRows.add(row.row_key)
    }
  }
}

async function refreshChangedRows() {
  if (!allowed.value || !changedRows.size) return
  const version = listVersion
  refreshError.value = ''
  for (const key of [...changedRows]) {
    const row = list.items.value.find(item => item.row_key === key)
    const page = loadedPages.get(key)
    if (!row || !page) continue
    const params = {craftCode: props.craftCode, hasPermission: auth.hasPermission, generation: auth.generation,
      warehouse: row.warehouseMode, status: selectedStatus.value || undefined, factoryId: factoryId.value, pageSize: 12}
    try {
      // 更新后排序可能移到首页。先读原页，再用唯一业务单号区分移页和退出筛选。
      let updated: MobileOutsourcingRow | undefined
      try {
        const original = await fetchMobileOutsourcingOrders({...params, page, search: list.searchedKeyword.value})
        updated = original.data.find(item => item.row_key === key)
      } catch (error) {
        // 最后一页只剩一单时，单据退出状态筛选后该页会直接返回 404。
        if (page === 1 || !isAxiosError(error) || error.response?.status !== 404) throw error
      }
      if (!updated) {
        const exact = await fetchMobileOutsourcingOrders({...params, page: 1, search: row.order_number})
        updated = exact.data.find(item => item.row_key === key)
      }
      if (version !== listVersion) return
      const index = list.items.value.findIndex(item => item.row_key === key)
      if (index >= 0) {
        if (updated) list.items.value.splice(index, 1, updated)
        else {
          list.items.value.splice(index, 1)
          list.total.value--
        }
      }
      changedRows.delete(key)
    } catch (error) {
      if (version === listVersion) refreshError.value = errorMessage(error, '外发单最新进度暂时无法读取')
      return
    }
  }
}

onMounted(() => {
  window.addEventListener('mobile-outsourcing-updated', markChanged)
  if (allowed.value) void list.load(true)
})
onActivated(() => {
  today.value = shanghaiToday()
  void refreshChangedRows()
})
onBeforeUnmount(() => {
  listVersion++
  window.removeEventListener('mobile-outsourcing-updated', markChanged)
})

function selectStatus(next: typeof selectedStatus.value) {
  if (selectedStatus.value === next) return
  selectedStatus.value = next
  void list.load(true)
}

function moveStatus(event: KeyboardEvent, nextIndex: number) {
  const index = (nextIndex + statusFilters.length) % statusFilters.length
  const tab = event.currentTarget as HTMLButtonElement
  tab.parentElement?.querySelectorAll('button')[index]?.focus()
  selectStatus(statusFilters[index].value)
}

function changeScope() {
  factoryId.value = ''
  void list.load(true)
}

function canRowPickup(row: MobileOutsourcingRow): boolean {
  return Boolean(
    canPickup.value
      && row.record_type === 'TUBE'
      && row.is_plan
      && row.warehouse_actions?.includes('dispatch')
      && row.status !== 'CANCELLED'
      && (Number(row.plan_summary?.receivable_quantity) > 0 || row.plan_summary?.quantity_totals?.some(q => Number(q.receivable_quantity) > 0)),
  )
}

function openDetail(row: MobileOutsourcingRow, section?: 'pickup' | 'receipts') {
  const pickupMember = section === 'pickup'
    ? row.sewing_products?.find(member => member.receivable_quantities?.some(q => Number(q.quantity) > 0))
    : undefined
  void router.push({
    path: '/outsourcing/detail',
    query: {
      id: pickupMember?.id ?? row.id,
      craft: props.craftCode,
      access: row.detail_access,
      type: row.record_type,
      ...(row.warehouseMode ? { warehouse: '1' } : {}),
      ...(section === 'pickup' ? { pickup: '1' } : {}),
      ...(section === 'receipts' ? { focus: 'receipts' } : {}),
    },
  })
}
</script>

<template>
  <main class="work-page outsourcing-page" :class="craftCode === 'SEWING' ? 'sewing' : 'printing'">
    <header class="list-hero">
      <WorkbenchBackButton />
      <h1>{{ title }}</h1>
      <p>今天 <time :datetime="today">{{ today }}</time>（{{ weekday }}）</p>
    </header>

    <VanEmpty v-if="!allowed" :description="`当前账号没有查看${title}的权限`" />
    <template v-else>
      <section class="order-tools" :aria-label="`查找${title}`">
        <form class="order-search" role="search" @submit.prevent="list.search()">
          <VanSearch
            v-model="list.keyword.value"
            aria-label="搜索生产任务单号、外发单号、产品"
            placeholder="搜任务单号、外发单号"
            @search="list.search()"
            @clear="list.clearSearch()"
          >
            <template #left-icon>
              <button type="submit" aria-label="搜索" class="search-icon"><VanIcon name="search" aria-hidden="true" /></button>
            </template>
          </VanSearch>
          <button v-if="dualAccess || factories.length" type="button" class="filter-toggle"
            :class="{ active: filtersOpen || factoryId }" aria-label="筛选查看范围和加工厂"
            :aria-expanded="filtersOpen" @click="filtersOpen = !filtersOpen">
            <VanIcon name="filter-o" aria-hidden="true" />
          </button>
        </form>
        <div v-if="filtersOpen" class="scope-filters">
          <label v-if="dualAccess">查看范围
            <select v-model="warehouseMode" @change="changeScope">
              <option :value="false">车间查看</option>
              <option :value="true">仓库收发</option>
            </select>
          </label>
          <label v-if="factories.length">加工厂
            <select v-model="factoryId" @change="list.load(true)">
              <option value="">全部加工厂</option>
              <option v-for="factory in factories" :key="factory.id" :value="factory.id">{{ factory.name }}</option>
            </select>
          </label>
        </div>
        <div class="order-status" role="tablist" aria-label="外发状态筛选">
          <button v-for="(tab, index) in statusFilters" :key="tab.value" type="button"
            role="tab" :aria-selected="selectedStatus === tab.value" :tabindex="selectedStatus === tab.value ? 0 : -1"
            @keydown.left.prevent="moveStatus($event, index - 1)" @keydown.right.prevent="moveStatus($event, index + 1)"
            @click="selectStatus(tab.value)">{{ tab.label }}</button>
        </div>
      </section>

      <section class="orders" :aria-label="`${title}单据`">
        <div v-if="list.error.value || refreshError" class="error-panel" role="alert">
          <p>{{ list.error.value || refreshError }}</p>
          <button type="button" class="action-link" @click="list.error.value ? list.load(true) : refreshChangedRows()">重新加载</button>
        </div>
        <VanPullRefresh v-model="list.refreshing.value" @refresh="list.load(true)">
          <VanList v-model:loading="list.loading.value" :finished="list.finished.value" :error="Boolean(list.error.value)"
            :immediate-check="false" @load="list.load()">
            <OutsourcingProgressCard v-for="row in list.items.value" :key="row.row_key"
              :row="row" :sewing="craftCode === 'SEWING'" :can-pickup="canRowPickup(row)"
              @open="openDetail(row, $event)" />
          </VanList>
          <VanEmpty v-if="!list.loading.value && !list.items.value.length && !list.error.value"
            image-size="76" :description="list.searchedKeyword.value ? '未找到匹配的外发单' : `暂无可查看的${title}单`" />
        </VanPullRefresh>
        <button v-if="!list.loading.value && !list.error.value" class="list-refresh action-link" type="button" @click="list.load(true)">
          <VanIcon name="replay" aria-hidden="true" /> 刷新列表
        </button>
      </section>
    </template>
  </main>
</template>

<style scoped>
.outsourcing-page {
  --ink: #101d36;
  --accent: #1466ef;
  --line: #dfe7ef;
  color: var(--ink);
  background: linear-gradient(#e9f5ff, #f6f9fc 280px, #f3f7fb);
  padding-bottom: max(24px, env(safe-area-inset-bottom));
}
.list-hero {
  padding: max(10px, env(safe-area-inset-top)) 22px 12px;
  position: relative;
  isolation: isolate;
}
.list-hero::before {
  content: '';
  position: absolute;
  z-index: -1;
  inset: 0 0 0 auto;
  width: min(48%, 210px);
  mask-image: linear-gradient(to right, transparent, black 24%), linear-gradient(to top, transparent, black 12%);
  mask-composite: intersect;
  background-position: right top;
  background-size: auto 100%;
  background-repeat: no-repeat;
}
.sewing .list-hero::before { background-image: url('@/assets/outsourcing/sewing-header.webp'); }
.printing .list-hero::before { background-image: url('@/assets/outsourcing/printing-header.webp'); }
.list-hero :deep(.workbench-back) { padding: 0; gap: 5px; min-height: 40px; border: 0; background: transparent; border-radius: 4px; color: var(--ink); }
.list-hero h1 { margin: 8px 0 0; font-size: 32px; font-weight: 700; line-height: 1.28; letter-spacing: .01em; }
.list-hero p { margin: 2px 0 0; color: #536376; font-size: 14px; }
.order-tools { margin: 0 14px 14px; }
.order-search { display: flex; align-items: center; padding: 0 5px; border: 7px solid #ffffffd9; border-radius: 17px; background: #eaf0f6; }
.order-search :deep(.van-search) { padding: 0; min-width: 0; flex: 1; background: transparent; }
.order-search :deep(.van-search__content) { background: transparent; }
.order-search :deep(.van-field) { min-height: 42px; padding: 9px 2px; align-items: center; }
.order-search :deep(.van-search .van-field__left-icon) { margin-right: 8px; color: #536376; }
.search-icon { display: grid; place-items: center; min-width: 28px; padding: 0; border: 0; background: transparent; color: #536376; font-size: 20px; }
.filter-toggle { position: relative; display: grid; place-items: center; width: 42px; height: 42px; border: 0; background: transparent; color: #425571; font-size: 22px; }
.filter-toggle::before { position: absolute; left: 0; top: 10px; bottom: 10px; width: 1px; content: ''; background: #c8d4e2; }
.filter-toggle.active { color: var(--accent); }
.scope-filters { display: flex; flex-wrap: wrap; gap: 8px; padding: 8px; background: white; border-radius: 10px; }
.scope-filters label { display: grid; flex: 1; min-width: 120px; gap: 3px; font-size: 12px; color: #52617a; }
.scope-filters select { width: 100%; min-height: 42px; padding: 0 6px; border: 1px solid var(--line); border-radius: 6px; background: white; color: var(--ink); font-size: 15px; }
.order-status { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); margin: 7px 2px 0; border-bottom: 1px solid var(--line); }
.order-status button { position: relative; padding: 0; min-height: 44px; border: 0; color: var(--ink); background: transparent; }
.order-status button[aria-selected="true"] { color: var(--accent); font-weight: 650; }
.order-status button[aria-selected="true"]::after { position: absolute; bottom: -1px; left: 50%; transform: translateX(-50%); width: 32px; height: 3px; border-radius: 3px; background: var(--accent); content: ''; }
.orders { margin-inline: 14px; }
.orders :deep(.van-pull-refresh) { touch-action: pan-y pinch-zoom; }
.list-refresh { display: block; margin: 12px auto 0; font-size: 13px; color: #57687d; }
</style>
