<script setup lang="ts">
import { ArrowLeft, ArrowRight, DataAnalysis, Refresh } from '@element-plus/icons-vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import { shanghaiDate, shanghaiDateTime } from '@/views/attendance/attendancePresentation';
import JournalStatisticsDialog from '../JournalStatisticsDialog.vue';
import JournalPaper from './modules/journal-paper.vue';
import RecordList from './modules/record-list.vue';
import { useJournals } from './use-journals';

const {
  today,
  yesterday,
  date,
  department,
  template,
  keyword,
  saved,
  reading,
  statistics,
  loading,
  failure,
  journals,
  templates,
  departments,
  search,
  visible,
  index,
  current,
  denied,
  hasFilter,
  resetFilters,
  choose,
  refresh,
  moveDay,
  accessLost
} = useJournals();

const inFuture = (day: Date) => day > new Date(`${today.value}T23:59:59`);
</script>

<template>
  <ListPage title="工作日志" class="journals" :class="{ reading: reading && current }">
    <template v-if="!denied" #filters>
      <div class="journal-filters" role="search" aria-label="筛选日志">
        <div class="flex gap-4px">
          <ElButton :icon="ArrowLeft" aria-label="前一天" title="前一天" @click="moveDay(-1)" />
          <ElDatePicker
            v-model="date"
            class="!w-136px"
            aria-label="提交日期"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            :editable="false"
            :disabled-date="inFuture"
            @visible-change="today = shanghaiDate()"
          />
          <ElButton
            class="!ml-0"
            :icon="ArrowRight"
            aria-label="后一天"
            title="后一天"
            :disabled="date >= today"
            @click="moveDay(1)"
          />
        </div>
        <ElRadioGroup v-model="date" aria-label="快捷日期">
          <ElRadioButton :value="yesterday">昨天</ElRadioButton>
          <ElRadioButton :value="today">今天</ElRadioButton>
        </ElRadioGroup>
        <ElSelect
          v-model="department"
          class="!w-144px"
          aria-label="部门"
          placeholder="全部部门"
          filterable
          :empty-values="[null, undefined]"
        >
          <ElOption value="" label="全部部门" />
          <ElOption v-for="name in departments" :key="name" :value="name" :label="name" :title="name" />
        </ElSelect>
        <ElSelect
          v-model="template"
          class="!w-184px"
          aria-label="汇报模板"
          placeholder="全部模板"
          filterable
          :empty-values="[null, undefined]"
        >
          <ElOption value="" label="全部模板" />
          <ElOption v-for="[id, name] in templates" :key="id" :value="id" :label="name" :title="name" />
        </ElSelect>
        <ListSearch v-model="keyword" class="!w-224px" label="搜索姓名或日志内容" placeholder="搜索姓名或日志内容" />
        <ElButton :disabled="!hasFilter" @click="resetFilters">重置</ElButton>
      </div>
    </template>

    <template v-if="!denied" #actions>
      <time
        v-if="saved"
        class="saved-at self-center text-secondary"
        :datetime="saved.saved_at"
        title="点击刷新，从企业微信更新当天日志"
      >
        上次保存 {{ shanghaiDateTime(saved.saved_at).slice(0, 16) }}
      </time>
      <div class="actions flex gap-8px">
        <ElButton :icon="Refresh" aria-label="刷新" title="从企业微信刷新当天日志" :loading="loading" @click="refresh">
          刷新
        </ElButton>
        <ElButton
          v-if="templates.length"
          class="!ml-0"
          type="primary"
          :icon="DataAnalysis"
          :disabled="loading"
          @click="statistics = true"
        >
          提交统计
        </ElButton>
      </div>
    </template>

    <template v-if="failure && saved" #notice>
      <ElAlert class="stale" type="warning" title="刷新失败，仍显示上次保存的记录。" show-icon :closable="false">
        {{ failure.message }}
        <ElButton link type="primary" @click="refresh">重新读取</ElButton>
      </ElAlert>
    </template>

    <div v-if="denied || !journals.length || !current" class="journal-state" :aria-busy="loading">
      <template v-if="denied || (failure && !saved)">
        <h2 class="text-15px font-600" role="alert">
          {{ denied ? '当前账号无权查看工作日志' : '工作日志读取失败' }}
        </h2>
        <p class="text-secondary">{{ failure?.message || '请联系管理员核对工作日志查看权限。' }}</p>
        <ElButton v-if="!denied" @click="refresh">重新读取</ElButton>
      </template>
      <p v-else-if="loading" role="status">正在读取工作日志…</p>
      <template v-else>
        <h2 class="text-15px font-600">{{ journals.length ? '没有匹配的日志' : '当天暂无提交记录' }}</h2>
        <p class="text-secondary">
          {{ journals.length ? '试试其他姓名、内容或筛选条件。' : '如有新提交，点击刷新从企业微信更新。' }}
        </p>
        <ElButton v-if="journals.length" @click="resetFilters">清除筛选</ElButton>
        <ElButton v-else @click="moveDay(-1)">查看前一天</ElButton>
      </template>
    </div>
    <div v-else v-loading="loading" class="journal-body" :aria-busy="loading">
      <RecordList :rows="visible" :current-id="current.id" :pattern="search" @choose="choose" />
      <JournalPaper
        :journal="current"
        :index="index"
        :total="visible.length"
        :pattern="search"
        @choose="choose"
        @back="reading = false"
      />
    </div>

    <JournalStatisticsDialog
      v-if="templates.length"
      v-model="statistics"
      :date="date"
      :templates="templates"
      :initial-template="template || current?.template_id || templates[0]![0]"
      @denied="accessLost"
    />
  </ListPage>
</template>

<style scoped lang="scss">
.journals {
  container-type: inline-size;
}

.journal-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 16px 20px;
}

.journal-body {
  display: grid;
  flex: 1;
  min-height: 0;
  border-top: 1px solid var(--erp-color-border);
  grid-template-columns: clamp(280px, 26%, 400px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
}

.journal-state {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 24px 16px;
  text-align: center;
}

// 手机上先看列表，点开一篇再看正文
@container (max-width: 780px) {
  .journal-body {
    grid-template-columns: minmax(0, 1fr);
  }

  .journals:not(.reading) :deep(.journal-detail),
  .reading :deep(.journal-index) {
    display: none;
  }

  .journal-body :deep(.back) {
    display: inline-flex;
  }
}
</style>
