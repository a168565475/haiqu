<script setup lang="ts">
import type { FormInstance } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { emailProviderGuides } from '../provider-guides';
import { accountRules } from '../use-account-editor';
import type { AccountEditor } from '../use-account-editor';

const { editor } = defineProps<{ editor: AccountEditor }>();
const {
  editorVisible,
  saving,
  saveError,
  editingId,
  formRef,
  form,
  selectedProviderKey,
  editorTitle,
  selectedProviderGuide,
  applyProviderPreset,
  saveAccount
} = editor;

function bindForm(instance: unknown) {
  formRef.value = instance as FormInstance | undefined;
}
</script>

<template>
  <AppWindowDialog v-model="editorVisible" :title="editorTitle" :width="960" align-center destroy-on-close>
    <ElAlert v-if="saveError" class="mb-12px" :title="saveError" type="error" :closable="false" show-icon />
    <ElForm :ref="bindForm" :model="form" :rules="accountRules" label-position="top">
      <section class="guide" data-testid="email-provider-guide">
        <h3 class="text-14px font-600">第 1 步：选择邮箱服务商</h3>
        <p class="text-secondary">系统只会代填公开的服务器参数，不会读取或保存你的邮箱登录密码。</p>
        <div class="my-8px flex flex-wrap gap-8px" role="group" aria-label="邮箱服务商">
          <ElButton
            v-for="provider in emailProviderGuides"
            :key="provider.key"
            class="ml-0!"
            size="small"
            plain
            :data-testid="`provider-${provider.key}`"
            :type="selectedProviderKey === provider.key ? 'primary' : undefined"
            @click="applyProviderPreset(provider.key)"
          >
            {{ provider.label }}
          </ElButton>
        </div>
        <ElAlert
          v-if="!selectedProviderGuide.supported"
          title="当前系统暂不支持该邮箱"
          :description="selectedProviderGuide.notice"
          type="warning"
          :closable="false"
          show-icon
        />
        <h3 class="mt-12px text-14px font-600">第 2 步：获取 {{ selectedProviderGuide.authorizationName }}</h3>
        <div class="flex flex-wrap gap-24px">
          <div class="min-w-0 flex-1 basis-400px">
            <ol class="steps">
              <li v-for="step in selectedProviderGuide.steps" :key="step">{{ step }}</li>
            </ol>
            <p v-if="selectedProviderGuide.notice && selectedProviderGuide.supported" class="text-secondary">
              {{ selectedProviderGuide.notice }}
            </p>
            <a
              v-if="selectedProviderGuide.helpUrl"
              class="text-primary"
              :href="selectedProviderGuide.helpUrl"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ selectedProviderGuide.helpLabel }}（新窗口打开）
            </a>
          </div>
          <dl v-if="selectedProviderGuide.smtpHost" class="parameters">
            <dt>SMTP 服务器</dt>
            <dd>{{ selectedProviderGuide.smtpHost }}</dd>
            <dt>端口</dt>
            <dd>{{ selectedProviderGuide.smtpPort }}</dd>
            <dt>加密方式</dt>
            <dd>{{ selectedProviderGuide.smtpSecurity === 'SSL' ? 'SSL/TLS' : 'STARTTLS' }}</dd>
            <dt>用户名</dt>
            <dd>完整邮箱地址</dd>
          </dl>
        </div>
      </section>

      <h3 class="mb-8px mt-16px text-14px font-600">第 3 步：填写并保存</h3>
      <div class="field-grid">
        <ElFormItem label="配置名称" prop="display_name">
          <ElInput v-model="form.display_name" placeholder="例如：工作邮箱" maxlength="100" />
          <p class="help">自行命名，仅用于系统内识别，不需要去邮箱后台获取。</p>
        </ElFormItem>
        <ElFormItem label="发件人名称" prop="sender_name">
          <ElInput v-model="form.sender_name" placeholder="例如：姓名 / 公司简称" maxlength="150" />
          <p class="help">收件人看到的发件人名称。</p>
        </ElFormItem>
        <ElFormItem label="发件邮箱" prop="sender_email">
          <ElInput v-model="form.sender_email" placeholder="name@example.com" />
          <p class="help">填写邮箱网页版账号信息中显示的完整邮箱地址。</p>
        </ElFormItem>
        <ElFormItem label="SMTP 用户名" prop="smtp_username">
          <ElInput v-model="form.smtp_username" placeholder="通常为完整邮箱地址" />
          <p class="help">通常与发件邮箱相同；企业邮箱以管理员提供的账号为准。</p>
        </ElFormItem>
        <ElFormItem label="SMTP 服务器" prop="smtp_host">
          <ElInput v-model="form.smtp_host" placeholder="例如：smtp.example.com" />
          <p class="help">常见服务商已自动填写；其他邮箱请从客户端设置或管理员处获取。</p>
        </ElFormItem>
        <ElFormItem label="端口" prop="smtp_port">
          <ElInputNumber v-model="form.smtp_port" class="w-112px!" :min="1" :max="65535" :controls="false" />
          <p class="help">端口必须和加密方式配套，不能只改其中一项。</p>
        </ElFormItem>
        <ElFormItem label="加密方式" prop="smtp_security">
          <ElSelect v-model="form.smtp_security">
            <ElOption label="STARTTLS（通常为 587）" value="STARTTLS" />
            <ElOption label="SSL/TLS（通常为 465）" value="SSL" />
          </ElSelect>
          <p class="help">按邮箱服务商给出的安全类型选择；本系统不支持不加密连接。</p>
        </ElFormItem>
        <ElFormItem label="SMTP 授权码" prop="smtp_password">
          <ElInput
            v-model="form.smtp_password"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="editingId ? '留空则保留已保存授权码' : `填写${selectedProviderGuide.authorizationName}`"
          />
          <p class="help">填写上方教程生成的 {{ selectedProviderGuide.authorizationName }}，通常不是邮箱登录密码。</p>
        </ElFormItem>
      </div>
      <ElSwitch v-model="form.is_enabled" active-text="启用此邮件账户" inactive-text="停用此邮件账户" />
    </ElForm>
    <template #footer>
      <ElButton @click="editorVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!selectedProviderGuide.supported" @click="saveAccount">
        保存
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.guide {
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-subtle);
}

.steps {
  padding-left: 20px;
  margin: 4px 0;
  line-height: 22px;
  list-style: decimal;
}

.parameters {
  display: grid;
  align-content: start;
  gap: 4px 12px;
  grid-template-columns: auto auto;

  dt {
    color: var(--erp-color-text-secondary);
  }
}

.help {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}
</style>
