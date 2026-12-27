<script setup lang="ts">
import { computed } from 'vue'
import { getMpNavMetrics } from '@/utils/mpLayout'

const props = withDefaults(defineProps<{
  title: string
  subtitle?: string
  showBack?: boolean
  dark?: boolean
  reserveCapsule?: boolean
}>(), {
  subtitle: '',
  showBack: false,
  dark: true,
  reserveCapsule: true,
})

const emit = defineEmits<{
  back: []
}>()

const metrics = computed(() => getMpNavMetrics())
const totalPaddingRight = computed(() => (props.reserveCapsule ? `${metrics.value.capsuleRightInset}px` : '16px'))

function handleBack() {
  emit('back')
  if (getCurrentPages().length > 1) {
    uni.navigateBack({ delta: 1 })
    return
  }
  uni.reLaunch({ url: '/pages/home/index' })
}
</script>

<template>
  <view
    class="mp-nav"
    :class="props.dark ? 'mp-nav--dark' : 'mp-nav--light'"
    :style="{ paddingTop: `${metrics.statusBarHeight}px` }"
  >
    <view
      class="mp-nav__bar"
      :style="{ height: `${metrics.navBarHeight}px`, paddingRight: totalPaddingRight }"
    >
      <view v-if="props.showBack" class="mp-nav__back" @click="handleBack">
        <wd-icon name="arrow-left" size="20px" :color="props.dark ? '#ffffff' : '#253449'" />
      </view>
      <view class="mp-nav__title-wrap">
        <text class="mp-nav__title">
          {{ props.title }}
        </text>
        <text v-if="props.subtitle" class="mp-nav__subtitle">
          {{ props.subtitle }}
        </text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.mp-nav {
  position: sticky;
  top: 0;
  z-index: 90;
  width: 100%;
  box-sizing: border-box;

  &--dark {
    background: #1d5fd1;
    color: $text-on-dark;
  }

  &--light {
    background: $bg-card;
    color: $text-primary;
    border-bottom: 1rpx solid $border-divider;
  }

  &__bar {
    display: flex;
    flex-direction: row;
    align-items: center;
    padding-left: 24rpx;
    box-sizing: border-box;
    gap: 12rpx;
  }

  &__back {
    width: 56rpx;
    height: 56rpx;
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: $radius-pill;
    flex-shrink: 0;
  }

  &__title-wrap {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
  }

  &__title {
    font-size: 32rpx;
    font-weight: 700;
    line-height: 1.25;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__subtitle {
    font-size: 20rpx;
    opacity: 0.82;
    line-height: 1.2;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
</style>
