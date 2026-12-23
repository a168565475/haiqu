<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';

defineProps<{ visible: boolean; count: number; publishing: boolean; error: string }>();
const emit = defineEmits<{ cancel: []; confirm: [] }>();
</script>

<template>
  <AppWindowDialog
    :model-value="visible"
    title="批量发布采购表"
    width="480px"
    :close-on-click-modal="!publishing"
    :close-on-press-escape="!publishing"
    :show-close="!publishing"
    destroy-on-close
    @update:model-value="!$event && emit('cancel')"
  >
    <p>
      本次将发布
      <strong class="text-20px font-600">{{ count }}</strong>
      张供应商采购表，请确认数量无误。
    </p>
    <ElAlert
      class="mt-12px"
      type="warning"
      title="发布后将锁定当前版本"
      description="当前版本将变为只读；如需修改，请创建新版本。"
      :closable="false"
      show-icon
    />
    <p v-if="error" class="mt-12px break-words text-danger" role="alert">{{ error }}</p>
    <template #footer>
      <ElButton :disabled="publishing" @click="emit('cancel')">取消</ElButton>
      <ElButton type="primary" :loading="publishing" :disabled="publishing || !count" @click="emit('confirm')">
        确认发布
      </ElButton>
    </template>
  </AppWindowDialog>
</template>
