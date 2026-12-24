<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { useRoute } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import TubeOutsourcingPlanDetail from './TubeOutsourcingPlanDetail.vue'
import SewingGroupPlanDetail from './SewingGroupPlanDetail.vue'
import { fetchTubeOrder } from '@/api/tubeOutsourcing'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing'
import type { TubeOrderDetail } from '@/types/tubeOutsourcing'

const props = defineProps<{ record: UnifiedOutsourcingOrder; action: 'dispatch' | 'return' }>()
const emit = defineEmits<{ closed: []; updated: [] }>()
const route = useRoute()
const owned = useIdentityOwnedStorage({ storage: 'local', key: 'outsourcing-action-host' })
const identityBlocked = computed(() => !owned.isCurrent())
// 独立外发单已退役，仓库收发只办理委外总单。
const plan = computed(() => props.record.record_type === 'TUBE' && props.record.is_plan === true)
const allowed = computed(() => route.meta?.outsourcingWorkspace === 'warehouse' && plan.value && props.record.warehouse_actions?.includes(props.action))
const title = computed(() => props.action === 'dispatch' ? '材料发出' : '外发入库')
const order = ref<TubeOrderDetail | null>(null)
const loading = ref(false)
const error = ref('')
let requestSequence = 0
let disposed = false
const ready = computed(() => Boolean(order.value))
// 新前端的操作引导要知道窗口里还差什么
const entry = ref<InstanceType<typeof TubeOutsourcingPlanDetail> | InstanceType<typeof SewingGroupPlanDetail> | null>(null)
defineExpose({ loading, error, entryState: computed(() => entry.value?.entryState) })

async function load() {
  if (!allowed.value || identityBlocked.value) return
  const sequence = ++requestSequence
  loading.value = true; error.value = ''
  try {
    owned.assertCurrent()
    const result = await fetchTubeOrder(props.record.id, true)
    owned.assertCurrent()
    if (disposed || sequence !== requestSequence) return
    if (!result.is_plan) throw new Error('当前单据类型已变化，请刷新列表后重新办理。')
    order.value = result
  } catch (cause) {
    if (!disposed && sequence === requestSequence && !isCancel(cause) && owned.isCurrent()) {
      error.value = isAxiosError(cause) ? cause.response?.data?.error?.message || cause.response?.data?.detail || '读取委外单失败，请重试。' : cause instanceof Error ? cause.message : '读取委外单失败，请重试。'
    }
  } finally { if (!disposed && sequence === requestSequence) loading.value = false }
}
function updatedPlan(value: TubeOrderDetail) { if (owned.isCurrent()) { order.value = value; emit('updated') } }
function close(value = false) { if (!value) emit('closed') }
onMounted(load)
onBeforeUnmount(() => { disposed = true; requestSequence += 1 })
</script>

<template>
  <AppWindowDialog v-if="identityBlocked || !allowed || !ready" :model-value="true" :title="title" :fullscreen="allowed && !identityBlocked" :width="720" @update:model-value="close">
    <div v-loading="loading" class="action-loading">
      <ElAlert v-if="identityBlocked" title="身份尚未核验或已变化，请核验身份后重新打开。" type="warning" :closable="false" />
      <ElAlert v-else-if="!allowed" title="当前列表未开放此操作，请刷新后核对权限和单据状态。" type="warning" :closable="false" />
      <ElAlert v-else-if="error" :title="error" type="error" :closable="false" />
      <p v-else>正在读取最新委外单…</p>
    </div>
    <template #footer><ElButton @click="close()">关闭</ElButton><ElButton v-if="!identityBlocked && allowed && error" :loading="loading" @click="load">重新读取</ElButton></template>
  </AppWindowDialog>
  <template v-else>
    <SewingGroupPlanDetail v-if="order?.sewing_group_id" ref="entry" :order="order" warehouse action-only :blocked="loading || Boolean(error)" :entry-action="action" @updated="updatedPlan" @refresh="load" @closed="close()" />
    <TubeOutsourcingPlanDetail v-else-if="order" ref="entry" :order="order" warehouse action-only :blocked="loading || Boolean(error)" :entry-action="action" @updated="updatedPlan" @refresh="load" @closed="close()" />
    <AppWindowDialog v-if="error && ready" :model-value="true" title="委外单读取失败" :width="720" @update:model-value="close">
      <ElAlert :title="error" type="error" :closable="false" />
      <template #footer><ElButton @click="close()">关闭</ElButton><ElButton :loading="loading" @click="load">重新读取</ElButton></template>
    </AppWindowDialog>
  </template>
</template>

<style scoped>
.action-loading { min-height: 100px; }
</style>
