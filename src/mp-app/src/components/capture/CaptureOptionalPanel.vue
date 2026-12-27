<script setup lang="ts">
const props = defineProps<{
  supplementNote: string
  gps: string
  bimCode: string
}>()

const emit = defineEmits<{
  'update:supplementNote': [value: string]
  'update:gps': [value: string]
  'update:bimCode': [value: string]
}>()

function fetchGps() {
  uni.getLocation({
    type: 'gcj02',
    success: (res) => {
      emit('update:gps', `${res.latitude.toFixed(6)},${res.longitude.toFixed(6)}`)
    },
    fail: () => {
      uni.showToast({ title: '定位未授权或暂不可用，可留空继续', icon: 'none' })
    },
  })
}
</script>

<template>
  <view class="opt-card">
    <text class="opt-card__title">
      补充信息（选填）
    </text>
    <view class="opt-field">
      <text class="opt-field__label">
        常规影像补充说明（B104，最多 50 字）
      </text>
      <wd-textarea
        :model-value="props.supplementNote"
        :maxlength="50"
        show-word-limit
        auto-height
        placeholder="填写常规拍摄简要补充（不写入隐患说明字段）"
        @update:model-value="emit('update:supplementNote', $event)"
      />
    </view>
    <view class="opt-row">
      <view class="opt-field opt-field--flex">
        <text class="opt-field__label">
          GPS 坐标（B101）
        </text>
        <wd-input
          :model-value="props.gps"
          placeholder="如 31.230400,121.473700"
          clearable
          no-border
          @update:model-value="emit('update:gps', $event)"
        />
      </view>
      <wd-button size="small" plain type="primary" @click="fetchGps">
        获取定位
      </wd-button>
    </view>
    <view class="opt-field">
      <text class="opt-field__label">
        BIM 构件编码（B102）
      </text>
      <wd-input
        :model-value="props.bimCode"
        placeholder="选填：如 ZC-01-12"
        clearable
        no-border
        @update:model-value="emit('update:bimCode', $event)"
      />
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.opt-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 14rpx;

  &__title {
    font-size: 27rpx;
    font-weight: 600;
    color: $text-primary;
  }
}

.opt-row {
  display: flex;
  flex-direction: row;
  align-items: flex-end;
  gap: 12rpx;
}

.opt-field {
  background-color: $bg-subcard;
  border: 1rpx solid $border-card;
  border-radius: 10rpx;
  padding: 10rpx 14rpx;
  display: flex;
  flex-direction: column;
  gap: 6rpx;

  &--flex {
    flex: 1;
  }

  &__label {
    font-size: 21rpx;
    color: $text-tertiary;
  }
}
</style>
