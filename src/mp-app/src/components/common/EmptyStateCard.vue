<script setup lang="ts">
const props = withDefaults(defineProps<{
  mode?: 'card' | 'inline'
  icon?: string
  title: string
  desc?: string
}>(), {
  mode: 'card',
  icon: 'info-circle',
  desc: '',
})
</script>

<template>
  <view class="empty-state" :class="props.mode === 'inline' ? 'empty-state--inline' : 'empty-state--card'">
    <view class="empty-state__icon-wrap">
      <wd-icon :name="props.icon" size="24px" color="#8c98a8" />
    </view>
    <text class="empty-state__title">
      {{ props.title }}
    </text>
    <text v-if="props.desc" class="empty-state__desc">
      {{ props.desc }}
    </text>
    <slot />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10rpx;

  &--card {
    @include card-surface;
    padding: 48rpx 32rpx;
  }

  &--inline {
    padding: 36rpx 24rpx;
  }

  &__icon-wrap {
    width: 72rpx;
    height: 72rpx;
    border-radius: $radius-pill;
    background-color: $bg-subcard;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 4rpx;
  }

  &__title {
    font-size: 27rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__desc {
    font-size: 23rpx;
    line-height: 1.55;
    color: $text-secondary;
  }
}
</style>
