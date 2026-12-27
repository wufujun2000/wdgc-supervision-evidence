<script setup lang="ts">
import { computed } from 'vue'

/**
 * 权限隔离与无项目空态卡片：
 * 改用纯 CSS/SCSS 几何徽章 + @wot-ui/ui 原生图标，彻底消除内联 SVG Data URI 真机兼容风险（DoD #15）。
 */
export type GuardMode
  = | 'platform_isolated'
    | 'tenant_frozen'
    | 'no_project'
    | 'enterprise_no_site_role'

const props = defineProps<{
  mode: GuardMode
  title: string
  desc: string
  actionText?: string
}>()

const emit = defineEmits<{
  action: []
}>()

const badgeStyle = computed(() => {
  switch (props.mode) {
    case 'platform_isolated':
      return { icon: 'close-circle', bg: '#fef2f2', ring: '#fbd5d5', fg: '#cf5a52' }
    case 'tenant_frozen':
      return { icon: 'lock-on', bg: '#fff8eb', ring: '#fde6c4', fg: '#d97706' }
    case 'no_project':
      return { icon: 'folder', bg: '#edf4ff', ring: '#d5e4fb', fg: '#2d69c1' }
    case 'enterprise_no_site_role':
    default:
      return { icon: 'user', bg: '#edf4ff', ring: '#d5e4fb', fg: '#2d69c1' }
  }
})
</script>

<template>
  <view class="guard-card">
    <view
      class="guard-card__halo"
      :style="{ backgroundColor: badgeStyle.bg, borderColor: badgeStyle.ring }"
    >
      <view class="guard-card__inner">
        <wd-icon :name="badgeStyle.icon" size="34px" :color="badgeStyle.fg" />
      </view>
    </view>
    <text class="guard-card__title">
      {{ props.title }}
    </text>
    <text class="guard-card__desc">
      {{ props.desc }}
    </text>
    <view v-if="props.actionText" class="guard-card__btn">
      <wd-button type="primary" size="small" @click="emit('action')">
        {{ props.actionText }}
      </wd-button>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.guard-card {
  @include card-surface;
  padding: 52rpx 36rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 14rpx;

  &__halo {
    width: 156rpx;
    height: 156rpx;
    border-radius: $radius-pill;
    border: 2rpx solid transparent;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 8rpx;
  }

  &__inner {
    width: 112rpx;
    height: 112rpx;
    border-radius: $radius-pill;
    background-color: #ffffff;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 8rpx 20rpx rgba(29, 59, 105, 0.08);
  }

  &__title {
    font-size: 31rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__desc {
    font-size: 24rpx;
    line-height: 1.65;
    color: $text-secondary;
  }

  &__btn {
    margin-top: 12rpx;
  }
}
</style>
