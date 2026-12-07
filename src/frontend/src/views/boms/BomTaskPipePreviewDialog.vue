<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { AxiosError } from 'axios'
import { ArrowRight } from '@element-plus/icons-vue'
import { fetchBomTaskPipePreview } from '@/api/boms'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import type { BomTaskPipePreview, TaskPipeGroup } from '@/types/bom'

const props = defineProps<{ bomId: string }>()
const emit = defineEmits<{ close: [] }>()
const data = ref<BomTaskPipePreview>()
const error = ref('')
const attempt = ref(0)
const expanded = ref(new Set<string>())
const knownPipeKinds = computed(() => data.value?.groups.filter(group => !group.identity_pending).length ?? 0)
const formatter = new Intl.NumberFormat('zh-CN')
const bars = (value: number | null) => value === null ? '待核' : formatter.format(value)
const partNames = (group: TaskPipeGroup) => [...new Set(group.boms.flatMap(bom => bom.part_names))].join('、')

watch([() => props.bomId, attempt], async ([id], _, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  data.value = undefined
  expanded.value.clear()
  error.value = ''
  try {
    const result = await fetchBomTaskPipePreview(id, controller.signal)
    if (!controller.signal.aborted) data.value = result
  } catch (cause) {
    if (controller.signal.aborted) return
    error.value = cause instanceof AxiosError && cause.response?.data?.error?.message
      || '整单管材读取失败，请重试。'
  }
}, { immediate: true })

function toggle(id: string) {
  if (expanded.value.has(id)) expanded.value.delete(id)
  else expanded.value.add(id)
}
</script>

<template>
  <AppWindowDialog :model-value="true" title="整单管材预览" width="920px" @update:model-value="emit('close')">
    <div v-if="error" role="alert">{{ error }} <ElButton link type="primary" @click="attempt++">重新加载</ElButton></div>
    <p v-else-if="!data" role="status">正在读取已保存的 BOM…</p>
    <template v-else>
      <header class="pipe-overview">
        <div><strong>生产任务单号 {{ data.task_number }}</strong>
          <p>共 {{ data.product_count }} 款，已保存 {{ data.draft_count + data.verified_count }} 份 BOM（{{ data.draft_count }} 草稿，{{ data.verified_count }} 已确认），{{ data.product_count - data.draft_count - data.verified_count }} 款未建</p>
        </div>
        <div class="pipe-total"><span>{{ knownPipeKinds }} 种已匹配原管 · {{ data.totals.pending_lines ? '已知含余量合计' : '含余量合计' }}</span>
          <strong>{{ bars(data.totals.known_total_bars) }} 根</strong>
        </div>
      </header>
      <p v-if="data.totals.pending_lines" class="pending">另有 {{ data.totals.pending_lines }} 行根数待补。</p>
      <div v-if="data.groups.length" class="pipe-scroll">
        <table aria-label="各规格已保存原管需求">
          <thead><tr><th>原管规格 / 部位</th><th>原管长度（米）</th><th>基础（根）</th><th>已加余量（根）</th><th>含余量（根）</th></tr></thead>
          <tbody>
            <template v-for="group in data.groups" :key="group.id">
              <tr>
                <th scope="row">
                  <button type="button" class="expand" :aria-expanded="expanded.has(group.id)" @click="toggle(group.id)">
                    <ElIcon><ArrowRight /></ElIcon>
                    <span>{{ group.specification || '规格待补' }}<small>{{ partNames(group) }}<template v-if="group.identity_pending"> · 原管待核</template></small></span>
                  </button>
                </th>
                <td>{{ group.length_m || '待核' }}</td><td>{{ bars(group.base_bars) }}</td><td>{{ bars(group.allowance_bars) }}</td><td><b>{{ bars(group.total_bars) }}</b></td>
              </tr>
              <tr v-if="expanded.has(group.id)" class="detail"><td colspan="5">
                <table aria-label="按款色查看管材明细">
                  <thead><tr><th>款色 / 部位</th><th>BOM 编号</th><th>基础（根）</th><th>已加余量（根）</th><th>含余量（根）</th></tr></thead>
                  <tbody><tr v-for="bom in group.boms" :key="bom.bom_number">
                    <td>{{ bom.color || '颜色待补' }} · {{ bom.part_names.join('、') }}</td><td>{{ bom.bom_number }}</td>
                    <td>{{ bars(bom.base_bars) }}</td><td>{{ bars(bom.allowance_bars) }}</td><td>{{ bars(bom.total_bars) }}</td>
                  </tr></tbody>
                </table>
              </td></tr>
            </template>
          </tbody>
          <tfoot><tr><th scope="row" colspan="2">合计</th><td>{{ bars(data.totals.base_bars) }}</td><td>{{ bars(data.totals.allowance_bars) }}</td><td>{{ bars(data.totals.total_bars) }}</td></tr></tfoot>
        </table>
      </div>
      <ElEmpty v-else description="已保存的 BOM 暂无需要采购的原管" :image-size="60" />
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.pipe-overview { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
.pipe-overview p, small { margin: 4px 0 0; color: var(--erp-color-text-secondary); font-size: 13px; font-weight: normal; }
.pipe-total { display: grid; text-align: right; font-size: 13px; }
.pipe-total strong { font-size: 22px; font-variant-numeric: tabular-nums; }
.pending { color: var(--el-color-warning-dark-2); }
.pipe-scroll { overflow-x: auto; }
table { width: 100%; min-width: 600px; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { padding: 9px 10px; text-align: right; border-bottom: 1px solid var(--el-border-color-lighter); }
th:first-child, td:first-child, .detail th:nth-child(2), .detail td:nth-child(2) { text-align: left; }
thead, tfoot { background: var(--erp-table-header-background); }
tfoot { font-weight: 600; }
.expand { display: inline-flex; align-items: center; gap: 8px; padding: 2px; border: 0; color: inherit; background: none; font: inherit; text-align: left; cursor: pointer; }
.expand small { display: block; }
.expand[aria-expanded="true"] .el-icon { transform: rotate(90deg); }
.detail > td { padding: 6px 14px 12px 26px; background: var(--el-fill-color-lighter); }
.detail table { min-width: 0; }
</style>
