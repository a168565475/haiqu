<script setup lang="ts">
import { computed } from 'vue';
import { materialTrackingBomFileUrl } from '@/api/materialTracking';
import ProtectedAttachmentLink from '@/components/common/ProtectedAttachmentLink.vue';
import type { MaterialTrackingRow } from '@/types/materialTracking';

/** 资料列：上面是 BOM（有源文件就下载，没有就打开预览），下面是包装要求 */
const props = defineProps<{ row: MaterialTrackingRow }>();
const emit = defineEmits<{ openPackaging: [] }>();

const boms = computed(() => props.row.boms ?? []);
/** 合并后的任务行用 BOM 自己的产品编号取文件，旧数据没有时用本行的 */
const bom = computed(() => props.row.bom as (MaterialTrackingRow['bom'] & { product_id?: string }) | null);
const previewRoute = (bomId: string) => ({ name: 'bom-preview', params: { bomId } });
</script>

<template>
  <div class="document-links text-12px leading-20px">
    <ElDropdown v-if="boms.length > 1" trigger="click" :persistent="false">
      <button type="button" class="document-link text-12px" :aria-label="`选择 BOM（${boms.length}）`">
        BOM（{{ boms.length }}）
      </button>
      <template #dropdown>
        <ElDropdownMenu>
          <ElDropdownItem v-for="item in boms" :key="item.id">
            <ProtectedAttachmentLink
              v-if="item.file_name"
              :src="materialTrackingBomFileUrl(item.product_id, item.id)"
              :filename="item.file_name"
              download
            >
              {{ item.label }} · BOM 源文件
            </ProtectedAttachmentLink>
            <RouterLink v-else :to="previewRoute(item.id)">{{ item.label }} · BOM 预览</RouterLink>
          </ElDropdownItem>
        </ElDropdownMenu>
      </template>
    </ElDropdown>
    <template v-else-if="bom">
      <ProtectedAttachmentLink
        v-if="bom.file_name"
        class="document-link"
        :src="materialTrackingBomFileUrl(bom.product_id || row.id, bom.id)"
        :filename="bom.file_name"
        download
      >
        BOM 源文件
      </ProtectedAttachmentLink>
      <RouterLink v-else class="document-link" :to="previewRoute(bom.id)">BOM 预览</RouterLink>
    </template>
    <span v-else>—</span>
    <div>
      <button v-if="row.has_packaging_requirements" type="button" class="document-link" @click="emit('openPackaging')">
        包装要求
      </button>
      <span v-else>—</span>
    </div>
  </div>
</template>

<style scoped lang="scss">
.document-links :deep(.document-link),
.document-link {
  padding: 0;
  color: var(--erp-color-selected-text);
  background: transparent;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
  }
}
</style>
