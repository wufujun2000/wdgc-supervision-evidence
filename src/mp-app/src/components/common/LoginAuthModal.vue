<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{
  show: boolean
  loading: boolean
  hint?: string
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'submit': [payload: { username: string, password: string }]
}>()

const username = ref('')
const password = ref('')

function close() {
  emit('update:show', false)
}

function submit() {
  if (!username.value.trim() || !password.value) {
    uni.showToast({ title: '请输入账号和密码', icon: 'none' })
    return
  }
  emit('submit', { username: username.value.trim(), password: password.value })
}
</script>

<template>
  <wd-popup
    :model-value="props.show"
    position="bottom"
    closable
    round
    custom-style="padding: 36rpx 28rpx calc(36rpx + env(safe-area-inset-bottom));"
    @close="close"
  >
    <view class="bind-modal">
      <text class="bind-modal__title">
        绑定当前微信并登录
      </text>
      <text class="bind-modal__desc">
        {{ props.hint || '当前微信尚未绑定项目账号。请输入企业已开通的登录账号与密码复核后完成双向唯一绑定（高权账号禁止微信绑定）。' }}
      </text>
      <view class="bind-field">
        <wd-input v-model="username" placeholder="登录账号或手机号" clearable no-border />
      </view>
      <view class="bind-field">
        <wd-input v-model="password" placeholder="登录密码" show-password no-border />
      </view>
      <wd-button type="primary" block :loading="props.loading" @click="submit">
        核验账密并绑定登录
      </wd-button>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.bind-modal {
  display: flex;
  flex-direction: column;
  gap: 18rpx;

  &__title {
    font-size: 32rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__desc {
    font-size: 23rpx;
    line-height: 1.55;
    color: $text-secondary;
  }
}

.bind-field {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 12rpx;
  padding: 12rpx 18rpx;
}
</style>
