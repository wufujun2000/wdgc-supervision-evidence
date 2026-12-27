<script setup lang="ts">
import type { ProjectOut } from '@/api/module_tenant'
import { PROJECT_STATUS_META } from '@/constants/enums'

const props = defineProps<{
  projects: ProjectOut[]
  selectedId: number
  loading: boolean
}>()

const emit = defineEmits<{
  select: [projectId: number]
  logout: []
}>()
</script>

<template>
  <view class="selector-card">
    <view class="selector-card__head">
      <text class="selector-card__title">
        选择要进入的工程项目
      </text>
      <text class="selector-card__sub">
        共 {{ props.projects.length }} 个可见项目
      </text>
    </view>

    <view v-if="props.projects.length > 0" class="project-list">
      <view
        v-for="proj in props.projects"
        :key="proj.id"
        class="project-item"
        :class="{ 'project-item--active': proj.id === props.selectedId }"
        @click="emit('select', proj.id)"
      >
        <view class="project-item__top">
          <wd-tag :type="PROJECT_STATUS_META[proj.status].tagType" size="small">
            {{ PROJECT_STATUS_META[proj.status].label }}
          </wd-tag>
          <text class="project-item__code">
            {{ proj.project_code }}
          </text>
        </view>
        <text class="project-item__name">
          {{ proj.name }}
        </text>
        <text v-if="proj.region_city || proj.address" class="project-item__meta">
          {{ [proj.region_province, proj.region_city, proj.region_district, proj.address].filter(Boolean).join(' ') }}
        </text>
      </view>
    </view>

    <view v-else class="selector-card__empty">
      <text class="selector-card__empty-title">
        暂无获任命的工程项目
      </text>
      <text class="selector-card__empty-desc">
        请联系企业拥有者或管理员在电脑端完成项目成员任命后重试。
      </text>
    </view>

    <wd-button plain type="default" block :loading="props.loading" @click="emit('logout')">
      退出当前账号
    </wd-button>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.selector-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 18rpx;

  &__head {
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: baseline;
  }

  &__title {
    font-size: 30rpx;
    font-weight: 700;
    color: $text-primary;
  }

  &__sub {
    font-size: 22rpx;
    color: $text-tertiary;
  }

  &__empty {
    padding: 32rpx 20rpx;
    text-align: center;
    display: flex;
    flex-direction: column;
    gap: 8rpx;
  }

  &__empty-title {
    font-size: 27rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__empty-desc {
    font-size: 23rpx;
    color: $text-secondary;
  }
}

.project-list {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.project-item {
  border: 1rpx solid $border-card;
  border-radius: 14rpx;
  padding: 18rpx 20rpx;
  background-color: $bg-subcard;
  display: flex;
  flex-direction: column;
  gap: 8rpx;

  &--active {
    border-color: $brand-primary;
    background-color: $brand-primary-soft;
  }

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 21rpx;
    color: $text-secondary;
  }

  &__name {
    font-size: 27rpx;
    font-weight: 600;
    color: $text-primary;
    line-height: 1.35;
  }

  &__meta {
    font-size: 22rpx;
    color: $text-tertiary;
  }
}
</style>
