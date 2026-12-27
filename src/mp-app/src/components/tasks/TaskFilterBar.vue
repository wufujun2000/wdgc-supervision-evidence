<script setup lang="ts">
const props = defineProps<{
  activeTab: 'pending' | 'pending_rectify' | 'closed'
  keyword: string
  counts: { pending: number, pending_rectify: number, closed: number }
}>()

const emit = defineEmits<{
  'update:activeTab': [value: 'pending' | 'pending_rectify' | 'closed']
  'update:keyword': [value: string]
}>()

const tabs: Array<{ key: 'pending' | 'pending_rectify' | 'closed', label: string }> = [
  { key: 'pending', label: '待留证' },
  { key: 'pending_rectify', label: '待整改复查' },
  { key: 'closed', label: '已闭环' },
]
</script>

<template>
  <view class="filter-bar">
    <view class="tabs-row">
      <view
        v-for="tab in tabs"
        :key="tab.key"
        class="tab-pill"
        :class="{ 'tab-pill--active': props.activeTab === tab.key }"
        @click="emit('update:activeTab', tab.key)"
      >
        <text>{{ tab.label }}（{{ props.counts[tab.key] }}）</text>
      </view>
    </view>
    <view class="search-wrap">
      <wd-search
        :model-value="props.keyword"
        placeholder="搜索节点编码、工序名称或工点部位"
        hide-cancel
        @update:model-value="emit('update:keyword', $event)"
      />
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.filter-bar {
  @include card-surface;
  padding: 16rpx 18rpx;
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.tabs-row {
  display: flex;
  flex-direction: row;
  gap: 10rpx;
}

.tab-pill {
  flex: 1;
  text-align: center;
  padding: 12rpx 6rpx;
  border-radius: 10rpx;
  background-color: $bg-subcard;
  font-size: 23rpx;
  color: $text-secondary;

  &--active {
    background-color: $brand-primary-soft;
    color: $brand-primary;
    font-weight: 600;
  }
}

.search-wrap {
  margin: 0 -8rpx;
}
</style>
