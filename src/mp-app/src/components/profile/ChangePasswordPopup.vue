<script setup lang="ts">
import { ref } from 'vue'
import UserAPI from '@/api/module_system/user'
import { PASSWORD_COMPLEXITY_HINT, validatePasswordComplexity } from '@/utils/password'

const props = defineProps<{
  show: boolean
  forced?: boolean
  mobile?: string
}>()

const emit = defineEmits<{
  'update:show': [value: boolean]
  'success': []
}>()

const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const submitting = ref(false)

async function handleSubmit() {
  if (!oldPassword.value) {
    uni.showToast({ title: '请输入原密码', icon: 'none' })
    return
  }
  const msg = validatePasswordComplexity(newPassword.value, oldPassword.value, props.mobile)
  if (msg) {
    uni.showToast({ title: msg, icon: 'none' })
    return
  }
  if (newPassword.value !== confirmPassword.value) {
    uni.showToast({ title: '两次输入的新密码不一致', icon: 'none' })
    return
  }
  submitting.value = true
  try {
    await UserAPI.changeCurrentUserPassword({
      old_password: oldPassword.value,
      new_password: newPassword.value,
      confirm_password: confirmPassword.value,
    })
    oldPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    uni.showToast({ title: '密码修改成功，请重新登录', icon: 'success' })
    emit('update:show', false)
    emit('success')
  }
  finally {
    submitting.value = false
  }
}
</script>

<template>
  <wd-popup
    :model-value="props.show"
    position="bottom"
    round
    :closable="!props.forced"
    :close-on-click-modal="!props.forced"
    custom-style="padding: 34rpx 28rpx calc(34rpx + env(safe-area-inset-bottom));"
    @close="emit('update:show', false)"
  >
    <view class="pwd-popup">
      <text class="pwd-popup__title">
        {{ props.forced ? '首次登录请先修改密码' : '修改登录密码' }}
      </text>
      <text class="pwd-popup__hint">
        {{ PASSWORD_COMPLEXITY_HINT }}
      </text>
      <view class="pwd-field">
        <wd-input v-model="oldPassword" placeholder="原密码" show-password no-border />
      </view>
      <view class="pwd-field">
        <wd-input v-model="newPassword" placeholder="新密码（8~32位）" show-password no-border />
      </view>
      <view class="pwd-field">
        <wd-input v-model="confirmPassword" placeholder="再次输入新密码" show-password no-border />
      </view>
      <wd-button type="primary" block :loading="submitting" @click="handleSubmit">
        确认修改密码
      </wd-button>
    </view>
  </wd-popup>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.pwd-popup {
  display: flex;
  flex-direction: column;
  gap: 16rpx;

  &__title {
    font-size: 31rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__hint {
    font-size: 21rpx;
    color: $text-secondary;
    line-height: 1.45;
  }
}

.pwd-field {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 12rpx;
  padding: 12rpx 16rpx;
}
</style>
