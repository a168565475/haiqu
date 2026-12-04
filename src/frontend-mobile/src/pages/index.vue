<script setup lang="ts">
import { computed, onActivated, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Button as VanButton, Empty as VanEmpty, Icon as VanIcon } from 'vant'
import 'vant/es/button/style'
import 'vant/es/empty/style'
import 'vant/es/icon/style'
import { fetchOutsourcingCraftScope, resetOutsourcingScopeCache, type OutsourcingScopeResult } from '@/api/outsourcingMobile'
import WorkshopTrainingLink from '@/components/WorkshopTrainingLink.vue'
import {
  getVisibleModuleGroups,
  hasAnyOutsourcingPermission,
  type MobileModuleDefinition,
} from '@/registry/modules'
import { useAuthStore } from '@/stores/auth'
import { errorMessage } from '@/utils/errors'
import { usePendingReportCount } from '@/utils/pendingReportCount'

import workerAvatar from '@/assets/workbench/avatar-worker.webp'
import outsourcingSewingArt from '@/assets/workbench/outsourcing-sewing.webp'
import outsourcingPrintingArt from '@/assets/workbench/outsourcing-printing.webp'
import iconIssueArt from '@/assets/workbench/icon-issue.webp'
import iconReportArt from '@/assets/workbench/icon-report.webp'
import iconReceiptArt from '@/assets/workbench/icon-receipt.webp'
import iconAssignmentsArt from '@/assets/workbench/icon-assignments.webp'
import iconWagesArt from '@/assets/workbench/icon-wages.webp'
import iconConfigArt from '@/assets/workbench/icon-config.webp'

defineOptions({ name: 'WorkbenchHomePage' })

const artworkMap: Record<MobileModuleDefinition['artworkKey'], string> = {
  'outsourcing-sewing': outsourcingSewingArt,
  'outsourcing-printing': outsourcingPrintingArt,
  'workshop-issue': iconIssueArt,
  'workshop-report': iconReportArt,
  'workshop-receipt': iconReceiptArt,
  'workshop-assignments': iconAssignmentsArt,
  'workshop-wages': iconWagesArt,
  'workshop-config': iconConfigArt,
}

const router = useRouter()
const auth = useAuthStore()
const refreshing = ref(false)
const actionError = ref('')
const craftScope = ref<OutsourcingScopeResult>()
const craftState = ref<'loading' | 'ready' | 'error'>('loading')

const displayName = computed(() =>
  auth.user?.employee?.display_name || auth.user?.display_name || auth.user?.username || '员工',
)
const canReturnAdmin = computed(() => Boolean(auth.accountSwitch?.can_return))
const canReadReports = computed(() => auth.hasPermission('workshop_reporting.view_workreport'))
const { current: pendingCount, refresh: refreshCount } = usePendingReportCount(auth)

const groups = computed(() =>
  getVisibleModuleGroups(auth.hasPermission, {
    user: auth.user,
    allowedOutsourcingCrafts: new Set(craftScope.value?.crafts.map(craft => craft.outsourcing_code)),
    warehouseCrafts: new Set(craftScope.value?.warehouse.crafts.map(craft => craft.outsourcing_code)),
  }),
)

async function syncOutsourcingScope() {
  const user = auth.user
  craftScope.value = undefined
  if (!user || !hasAnyOutsourcingPermission(auth.hasPermission)) {
    craftState.value = 'ready'
    return
  }
  craftState.value = 'loading'
  try {
    const scope = await fetchOutsourcingCraftScope(auth.hasPermission, auth.generation)
    if (auth.user !== user) return
    craftScope.value = scope
    craftState.value = 'ready'
  } catch {
    if (auth.user === user) craftState.value = 'error'
  }
}

watch(() => auth.user, () => {
  resetOutsourcingScopeCache()
  void syncOutsourcingScope()
}, { immediate: true })
watch(() => [canReadReports.value, auth.generation], () => refreshCount(), { immediate: true })
onActivated(() => refreshCount())

function openModule(item: MobileModuleDefinition) {
  void router.push(item.path)
}

function openTodayReports() {
  if (canReadReports.value) void router.push('/production-report?view=today')
}

async function refreshAccess() {
  if (refreshing.value) return
  refreshing.value = true
  actionError.value = ''
  try {
    await auth.refresh(true)
  } catch (error) {
    actionError.value = errorMessage(error, '刷新权限状态失败，请稍后重试')
  } finally {
    refreshing.value = false
  }
}
</script>

<template>
  <div class="work-page workbench-page">
    <header class="wb-hero">
      <div class="wb-topbar">
        <span class="wb-woven-tag">嗨趣 ERP</span>
        <div class="wb-actions">
          <WorkshopTrainingLink class="wb-top-pill" />
          <a v-if="canReturnAdmin" class="wb-top-pill wb-return-link" href="/">返回 ERP 恢复身份</a>
        </div>
        <div class="wb-user-badge" aria-label="当前登录员工">
          <strong class="wb-user-name" :title="displayName">{{ displayName }}</strong>
          <img class="wb-avatar" :src="workerAvatar" alt="" draggable="false">
        </div>
      </div>
      <h1>嗨趣工作台</h1>
    </header>

    <main class="wb-content">
      <div v-if="actionError" class="error-panel" role="alert">
        <p>{{ actionError }}</p>
      </div>

      <!-- 横幅下方仅保留一条「今日待核实报工」，有查看权限者才显示 -->
      <button
        v-if="canReadReports"
        type="button"
        class="wb-pending-bar"
        @click="openTodayReports"
      >
        <span class="pending-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none">
            <rect x="2" y="2" width="16" height="16" rx="4" fill="#F4801A" />
            <path d="M6 7H14M6 10H14M6 13H11" stroke="#FFFFFF" stroke-width="1.8" stroke-linecap="round" />
          </svg>
        </span>
        <span class="pending-divider" aria-hidden="true" />
        <span class="pending-label">今日待核实报工</span>
        <strong
          class="pending-number"
          :aria-label="pendingCount?.failed ? '今日未核实数量读取失败' : pendingCount?.count == null ? '正在读取数量' : `今天未核实 ${pendingCount.count} 条`"
        >
          {{ pendingCount?.failed ? '?' : (pendingCount?.count ?? '—') }}
        </strong>
        <span class="pending-cta">
          去核实 <VanIcon name="arrow" size="13" aria-hidden="true" />
        </span>
      </button>

      <div v-if="craftState === 'error'" class="error-panel" role="alert">
        外发入口加载失败。
        <VanButton size="small" plain type="primary" aria-label="重试加载外发入口" @click="syncOutsourcingScope">重试</VanButton>
      </div>
      <template v-if="groups.length">
        <section
          v-for="group in groups"
          :key="group.key"
          class="wb-section"
          :aria-label="group.title"
        >
          <header class="wb-section-header">
            <span class="section-bar" aria-hidden="true" />
            <h2>{{ group.title }}</h2>
          </header>

          <!-- 外发协同：两张并排大卡；只有一个入口有权限时自动显示为一张宽卡 -->
          <div
            v-if="group.key === 'outsourcing'"
            class="outsourcing-cards"
            :class="{ 'is-single': group.modules.length === 1 }"
          >
            <button
              v-for="item in group.modules"
              :key="item.key"
              type="button"
              class="outsourcing-card"
              :class="`is-${item.key}`"
              :data-module-key="item.key"
              @click="openModule(item)"
            >
              <div class="outsourcing-card-head">
                <strong class="tile-title">{{ item.title }}</strong>
                <VanIcon name="arrow" size="15" aria-hidden="true" />
              </div>
              <img class="outsourcing-art" :src="artworkMap[item.artworkKey]" alt="" draggable="false">
            </button>
          </div>

          <!-- 生产车间：白底大圆角容器 + 三列立体图标宫格 -->
          <div v-else class="workshop-board">
            <div class="workshop-grid">
              <button
                v-for="item in group.modules"
                :key="item.key"
                type="button"
                class="workshop-cell"
                :data-module-key="item.key"
                @click="openModule(item)"
              >
                <img class="workshop-art" :src="artworkMap[item.artworkKey]" alt="" draggable="false">
                <strong class="tile-title">{{ item.title }}</strong>
              </button>
            </div>
          </div>
        </section>
      </template>

      <p v-else-if="craftState === 'loading'" role="status">正在加载外发入口…</p>
      <section v-else-if="craftState === 'ready'" class="workshop-board wb-empty">
        <VanEmpty image-size="68">
          <template #image>
            <div class="empty-icon-box">
              <VanIcon name="shield-o" size="32" />
            </div>
          </template>
          <template #description>
            <h3>暂无已开通的手机应用</h3>
            <p>当前账号尚未分配手机端可用的模块权限，请联系管理员配置后刷新。</p>
          </template>
          <VanButton
            plain
            type="primary"
            icon="replay"
            :loading="refreshing"
            @click="refreshAccess"
          >
            刷新权限
          </VanButton>
        </VanEmpty>
      </section>
    </main>
  </div>
</template>

<style scoped>
.workbench-page {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 100dvh;
  padding-top: env(safe-area-inset-top);
  container-type: inline-size;
  overflow-x: clip;
  background: #f3f8fe;
}

.wb-hero {
  position: relative;
  width: 100%;
  aspect-ratio: 852 / 532;
  background: linear-gradient(to bottom, transparent 94%, #f3f8fe),
    #d4e9fc url('@/assets/workbench/hero-products.webp') center / 100% 100% no-repeat;
}
.wb-topbar {
  position: absolute;
  inset: 11% 5% auto 5.8%;
  display: flex;
  align-items: center;
  gap: clamp(4px, 1.5cqw, 10px);
}
.wb-woven-tag {
  display: grid;
  place-items: center;
  flex: 0 0 31.5%;
  aspect-ratio: 240 / 77;
  padding: 0 5% 0 3%;
  background: url('@/assets/workbench/brand-ribbon.webp') center / 100% 100% no-repeat;
  color: #fff;
  font-size: clamp(14px, 4.55cqw, 27px);
  font-weight: 750;
  line-height: 1;
  white-space: nowrap;
}
.wb-actions {
  display: grid;
  justify-items: end;
  gap: 2px;
  min-width: 0;
  margin-inline-start: auto;
}
.wb-top-pill {
  padding: 3px 7px;
  border-radius: 6px;
  background: rgb(255 255 255 / 82%);
  color: #163a65;
  font-size: clamp(11px, 2.8cqw, 14px);
  line-height: 1.4;
  text-align: center;
  text-decoration: none;
}
.wb-user-badge {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}
.wb-avatar {
  display: block;
  width: clamp(30px, 10.5cqw, 54px);
  height: auto;
}
.wb-user-name {
  max-width: clamp(46px, 17cqw, 92px);
  overflow: hidden;
  color: #153658;
  font-size: clamp(12px, 3.1cqw, 16px);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wb-hero h1 {
  position: absolute;
  top: 48%;
  left: 5.8%;
  margin: 0;
  color: #091832;
  font-size: clamp(24px, 8.05cqw, 48px);
  font-weight: 800;
  line-height: 1.15;
}
.wb-content {
  display: flex;
  flex-direction: column;
  gap: clamp(16px, 5.6cqw, 30px);
  padding: 4px clamp(8px, 2.85cqw, 18px) calc(20px + env(safe-area-inset-bottom));
}
/* 今日待核实报工单行横条 */
.wb-pending-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 52px;
  padding: 8px 14px;
  border: 1px solid #e6effa;
  border-radius: 14px;
  background: #ffffff;
  box-shadow: 0 6px 18px rgba(24, 68, 138, 0.05);
  text-align: left;
  cursor: pointer;
  transition: transform 0.12s ease;
}
.wb-pending-bar:active {
  transform: scale(0.99);
}
.pending-icon {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 24px;
  height: 24px;
}
.pending-icon svg {
  width: 24px;
  height: 24px;
}
.pending-divider {
  width: 1px;
  height: 18px;
  background: #e3ebf5;
  flex-shrink: 0;
}
.pending-label {
  font-size: 15px;
  font-weight: 650;
  color: #13294b;
}
.pending-number {
  font-size: 22px;
  font-weight: 800;
  color: #f07613;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}
.pending-cta {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: 14px;
  font-weight: 650;
  color: #1f64e0;
  white-space: nowrap;
}

.wb-section {
  display: grid;
  gap: clamp(10px, 3.5cqw, 19px);
  min-width: 0;
}
.wb-section-header {
  display: flex;
  align-items: center;
  gap: clamp(7px, 2.6cqw, 15px);
  padding-inline: 1.5%;
}
.section-bar {
  width: clamp(5px, 1.75cqw, 9px);
  height: clamp(17px, 5.4cqw, 29px);
  border-radius: 9px;
  background: #2679f5;
}
.wb-section-header h2 {
  margin: 0;
  color: #102641;
  font-size: clamp(18px, 5.3cqw, 28px);
  line-height: 1.25;
  font-weight: 750;
}
.outsourcing-cards, .workshop-grid {
  display: grid;
  gap: clamp(6px, 1.9cqw, 12px);
}
.outsourcing-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.outsourcing-cards.is-single { grid-template-columns: minmax(0, 1fr); }
.outsourcing-card, .workshop-cell {
  position: relative;
  min-width: 0;
  width: 100%;
  border: 0;
  padding: 0;
  overflow: clip;
  cursor: pointer;
  color: #0a1c36;
}
.outsourcing-card:active, .workshop-cell:active { filter: brightness(.96); }
.outsourcing-card {
  aspect-ratio: 395 / 322;
  border-radius: clamp(11px, 3.65cqw, 20px);
  background: #d8eafc;
}
.outsourcing-card.is-outsourcing-printing { background: #d8f1e8; }
.outsourcing-art, .workshop-art {
  display: block;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.outsourcing-card-head {
  position: absolute;
  top: 10.2%;
  inset-inline-start: 10.5%;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: clamp(15px, 5cqw, 25px);
  line-height: 1.2;
}
.outsourcing-cards.is-single .outsourcing-card {
  aspect-ratio: auto;
  height: clamp(100px, 31cqw, 166px);
  display: flex;
  justify-content: flex-end;
}
.outsourcing-cards.is-single .outsourcing-art {
  width: auto;
  max-width: 55%;
  object-fit: contain;
  mask-image: linear-gradient(to right, transparent, #000 18%);
}
.outsourcing-cards.is-single .outsourcing-card-head {
  top: 50%;
  inset-inline-start: 6%;
  transform: translateY(-50%);
}
.workshop-board {
  padding: clamp(10px, 3.7cqw, 21px) clamp(7px, 2.3cqw, 14px);
  border-radius: clamp(14px, 4cqw, 24px);
  background: #fff;
}
.workshop-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.workshop-cell {
  display: block;
  aspect-ratio: 244 / 234;
  border-radius: clamp(9px, 3.3cqw, 19px);
  background: #eff5fc;
}
.workshop-cell .tile-title {
  position: absolute;
  inset: auto 2% 11.5%;
  color: #0b1c33;
  font-size: clamp(12px, 4cqw, 22px);
  line-height: 1.18;
  font-weight: 650;
  white-space: nowrap;
}
.wb-empty {
  padding-block: 32px;
}
.empty-icon-box {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  border-radius: 18px;
  background: var(--mobile-primary-soft);
  color: var(--mobile-primary);
}
.wb-empty h3 {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
  color: var(--mobile-text);
}
.wb-empty p {
  margin: 8px 0 0;
  font-size: 14px;
  line-height: 1.65;
  color: var(--mobile-muted);
}
</style>
