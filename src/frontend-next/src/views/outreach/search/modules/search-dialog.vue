<script setup lang="ts">
import { computed, watch } from 'vue';
import { ElMessage } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BilingualSelect from '../../BilingualSelect.vue';
import type { useGuidedSearch } from '../use-guided-search';
import type { useManualSearch } from '../use-search-launch';
import { useSearchPageContext } from '../use-search-page';
import GuidedForm from './guided-form.vue';

const props = defineProps<{
  manual: ReturnType<typeof useManualSearch>;
  guided: ReturnType<typeof useGuidedSearch>;
}>();
const { busy, countryOptions, searchProducts, searchBuyerTypes, pinnedMarkets } = useSearchPageContext();
const { searchVisible, searchTab, searchError, searchForm, maxCount, maxMarkets, startSearch } = props.manual;
const { guidedError, cost, writing, resetGuided, startGuided } = props.guided;

const isGuided = computed(() => searchTab.value === 'guided');
const error = computed(() => (isGuided.value ? guidedError.value : searchError.value));

watch(searchVisible, open => {
  if (open) resetGuided();
});

async function start() {
  if (!isGuided.value) {
    await startSearch();
    return;
  }
  if (!(await startGuided())) return;
  searchVisible.value = false;
  ElMessage.success('已开始搜索');
}
</script>

<template>
  <AppWindowDialog v-model="searchVisible" title="搜索" :width="820" :close-on-click-modal="false">
    <ElTabs v-model="searchTab">
      <ElTabPane label="普通搜索" name="normal" />
      <ElTabPane label="指令搜索" name="guided" />
    </ElTabs>
    <ElAlert v-if="error" class="mb-12px!" type="error" show-icon :closable="false" :title="error" />
    <GuidedForm v-if="isGuided" :guided="guided" :max-markets="maxMarkets" />
    <ElForm v-else label-position="top" @submit.prevent>
      <div class="grid grid-cols-3 gap-x-16px">
        <ElFormItem :label="`国家（最多 ${maxMarkets} 个）`" required>
          <BilingualSelect
            v-model="searchForm.markets"
            :options="countryOptions"
            show-code
            :limit="maxMarkets"
            :pinned="pinnedMarkets"
            placeholder="选择国家"
          />
        </ElFormItem>
        <ElFormItem label="品类" required>
          <BilingualSelect
            v-model="searchForm.products"
            :options="searchProducts"
            allow-create
            placeholder="选择或输入"
          />
        </ElFormItem>
        <ElFormItem label="买家类型">
          <BilingualSelect
            v-model="searchForm.buyer_types"
            :options="searchBuyerTypes"
            allow-create
            placeholder="不限"
          />
        </ElFormItem>
      </div>
      <ElFormItem :label="`每个国家找（家，最多 ${maxCount}）`">
        <ElInputNumber v-model="searchForm.count" class="w-136px!" :min="1" :max="maxCount" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <div class="flex items-center justify-end gap-8px">
        <div v-if="isGuided" class="mr-auto flex-y-center gap-12px">
          <ElButton @click="writing = !writing">{{ writing ? '收起' : '自己写一句' }}</ElButton>
          <span v-if="cost" class="text-secondary">预计 ${{ cost.toFixed(2) }}</span>
        </div>
        <ElButton @click="searchVisible = false">取消</ElButton>
        <ElButton
          type="primary"
          :loading="busy === 'search' || busy === 'guided'"
          :disabled="busy === 'sentence'"
          @click="start"
        >
          开始搜索
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>
