<script setup lang="ts">
import { useTemplateRef, watch } from 'vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import DepartmentLayout from '../components/department-layout.vue';
import SheetFrame from '../components/sheet-frame.vue';
import { useRowWindow } from '../components/use-row-window';
import PayrollNotice from './modules/payroll-notice.vue';
import PayrollRow from './modules/payroll-row.vue';
import { usePayroll } from './use-payroll';

const {
  canView,
  canManage,
  editable,
  month,
  isPastMonth,
  department,
  keyword,
  appliedSearch,
  data,
  loading,
  loadError,
  generating,
  exporting,
  statusBusy,
  payDate,
  payDateChanged,
  departmentOptions,
  activeLabel,
  visibleItems,
  displaySummary,
  loadPayroll,
  applySearch,
  resetSearch,
  generateOrRefresh,
  saveRow,
  editRemark,
  saveRemark,
  changeAmount,
  changeStatus,
  exportExcel
} = usePayroll();

const amountColumns = ['基础工资', '计件工资', '奖金', '加班费', '全勤奖', '考勤扣款', '罚款'];
const deductionColumns = ['社保(个人)', '个人所得税', '预支'];

const sheet = useTemplateRef<InstanceType<typeof SheetFrame>>('sheet');
const { focusedId, showEditors, backToTop } = useRowWindow(() => sheet.value?.scroller, 56);
watch([month, department, appliedSearch], backToTop);
</script>

<template>
  <ListPage title="工资管理">
    <template v-if="canView" #filters>
      <ListFilters label="筛选工资" @search="applySearch" @reset="resetSearch">
        <ElDatePicker
          v-model="month"
          class="!w-144px"
          type="month"
          format="YYYY 年 MM 月"
          value-format="YYYY-MM"
          aria-label="工资月份"
          :clearable="false"
          :editable="false"
        />
        <ListSearch
          v-model="keyword"
          label="搜索姓名、部门或车间"
          placeholder="搜索姓名、部门或车间"
          @search="applySearch"
        />
      </ListFilters>
    </template>

    <template v-if="canView" #actions>
      <ElButton :loading="exporting" :disabled="!visibleItems.length || payDateChanged" @click="exportExcel">
        导出工资 Excel
      </ElButton>
      <template v-if="canManage && data?.exists">
        <ElButton
          v-if="data.batch.status !== 'DRAFT'"
          class="!ml-0"
          :loading="statusBusy"
          @click="changeStatus('DRAFT')"
        >
          退回草稿
        </ElButton>
        <ElButton
          v-if="data.batch.status === 'DRAFT'"
          class="!ml-0"
          type="warning"
          plain
          :loading="statusBusy"
          :disabled="payDateChanged || generating"
          @click="changeStatus('CONFIRMED')"
        >
          核对锁定
        </ElButton>
        <ElButton
          v-if="data.batch.status === 'CONFIRMED'"
          class="!ml-0"
          type="success"
          :loading="statusBusy"
          @click="changeStatus('PAID')"
        >
          标记已发放
        </ElButton>
      </template>
      <ElButton v-if="editable" class="!ml-0" type="primary" :loading="generating" @click="generateOrRefresh">
        {{ data?.exists ? '刷新考勤并重算' : '从考勤生成工资表' }}
      </ElButton>
    </template>

    <template v-if="canView && data" #notice>
      <PayrollNotice
        v-model:pay-date="payDate"
        :data="data"
        :summary="displaySummary"
        :is-past-month="isPastMonth"
        :editable="editable"
        :busy="generating || loading || statusBusy"
        :pay-date-changed="payDateChanged"
      />
    </template>

    <p v-if="!canView" class="px-20px pb-20px text-danger" role="alert">
      当前账号无权查看工厂工资，请联系管理员在角色权限中开通「查看工厂工资」。
    </p>
    <DepartmentLayout v-else v-model="department" :options="departmentOptions">
      <p v-if="loading && !data" class="state" role="status">正在加载 {{ month }} 工厂工资表…</p>
      <p v-else-if="loadError" class="state" role="alert">
        {{ loadError }}
        <ElButton link type="primary" @click="loadPayroll">重新加载</ElButton>
      </p>
      <div v-else-if="data?.exists && !data.items.length" class="state">
        <p>{{ month }} 工资表已生成，但里面没有员工。</p>
        <p>请先确认这个月有考勤记录、「薪资档案」里打开了「纳入工厂发薪」，再点击上方「刷新考勤并重算」。</p>
      </div>
      <div v-else-if="!data?.exists" class="state">
        <p>{{ month }} 尚未生成工厂工资表。</p>
        <p>请先在左侧菜单「薪资档案」设置好工厂员工底薪、社保与个税，再点击上方「从考勤生成工资表」。</p>
      </div>
      <p v-else-if="!visibleItems.length" class="state">{{ activeLabel || '当前筛选下' }}暂无工资记录。</p>
      <SheetFrame v-else ref="sheet" v-loading="loading" class="payroll-sheet" label="工厂月度工资表" :busy="loading">
        <colgroup>
          <col class="w-136px" />
          <col class="w-116px" />
          <col v-for="name in amountColumns" :key="name" class="w-98px" />
          <col class="w-108px" />
          <col v-for="name in deductionColumns" :key="name" class="w-98px" />
          <col />
          <col class="w-112px" />
        </colgroup>
        <thead>
          <tr>
            <th class="is-name">姓名</th>
            <th>考勤汇总</th>
            <th v-for="name in amountColumns" :key="name">{{ name }}</th>
            <th class="is-number">应发(税前)</th>
            <th v-for="name in deductionColumns" :key="name">{{ name }}</th>
            <th>备注/说明</th>
            <th class="is-end is-number">实发工资</th>
          </tr>
        </thead>
        <tbody>
          <PayrollRow
            v-for="(item, index) in visibleItems"
            :key="item.id"
            :item="item"
            :editable="editable"
            :show-editors="showEditors(index, item.id)"
            @focusin="focusedId = item.id"
            @focusout="focusedId = ''"
            @amount="(key, value) => changeAmount(item, key, value)"
            @remark="editRemark(item, $event)"
            @save-remark="saveRemark(item)"
            @reset-tax="saveRow(item, { reset_income_tax: true })"
          />
        </tbody>
      </SheetFrame>
    </DepartmentLayout>
  </ListPage>
</template>

<style scoped lang="scss">
.payroll-sheet {
  :deep(table) {
    min-width: 1610px;
    table-layout: fixed;
  }

  :deep(:is(td, th):not(.is-name)) {
    padding-inline: 5px;
  }

  :deep(.el-input-number .el-input__wrapper) {
    padding-inline: 8px;
  }
}

.state {
  padding: 48px 16px;
  color: var(--erp-color-text-secondary);
  text-align: center;
}
</style>
