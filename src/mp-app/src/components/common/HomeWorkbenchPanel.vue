<script setup lang="ts">
import type { AdaptedNodeTask } from '@/adapter'
import type { HazardCategoryCode, ProjectRoleCode, ProjectStatusCode } from '@/constants/enums'
import { computed, ref } from 'vue'
import { resolveTaskActionGuard } from '@/adapter'
import EmptyStateCard from '@/components/common/EmptyStateCard.vue'
import { CAPTURE_MODE, getCategoryShort, getStageLabel, getStatusLabel } from '@/constants/enums'
import { isDeadlineOverdue } from '@/utils/date'

const props = defineProps<{
  tasks: AdaptedNodeTask[]
  projectStatus: ProjectStatusCode
  enterpriseFrozen: boolean
  projectRole: ProjectRoleCode | null
  boundCategories: HazardCategoryCode[]
  currentUserId: number | null
  sealedCountByNode: (nodeId: number) => number
}>()

const emit = defineEmits<{
  taskClick: [task: AdaptedNodeTask]
  viewAllTasks: []
}>()

type TaskTabKey = 'all' | 'pending' | 'pending_rectify' | 'closed'
const activeTab = ref<TaskTabKey>('all')

const TASK_TABS: Array<{ key: TaskTabKey, label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待留证' },
  { key: 'pending_rectify', label: '待整改' },
  { key: 'closed', label: '已闭环' },
]

const filteredTasks = computed(() => {
  if (activeTab.value === 'all')
    return props.tasks
  if (activeTab.value === 'pending')
    return props.tasks.filter(t => t.node_status === 'pending')
  if (activeTab.value === 'pending_rectify')
    return props.tasks.filter(t => t.node_status === 'pending_rectify')
  return props.tasks.filter(t => t.node_status === 'closed_normal' || t.node_status === 'closed_rectified')
})

function actionOf(task: AdaptedNodeTask): { label: string, disabled: boolean } {
  const guard = resolveTaskActionGuard({
    task,
    sealedEvidenceCount: props.sealedCountByNode(task.id),
    projectStatus: props.projectStatus,
    enterpriseFrozen: props.enterpriseFrozen,
    projectRole: props.projectRole,
    boundCategories: props.boundCategories,
    currentUserId: props.currentUserId,
  })
  if (task.node_status === 'pending')
    return { label: guard.captureShortLabel, disabled: !guard.canCapture && guard.captureShortLabel !== '查看详情 ›' && guard.captureShortLabel !== '只读查看 ›' }
  if (task.node_status === 'pending_rectify')
    return { label: guard.rectifyShortLabel, disabled: !guard.canRectify && guard.rectifyShortLabel !== '查看详情 ›' && guard.rectifyShortLabel !== '只读查看 ›' }
  return { label: '查看记录 ›', disabled: false }
}
</script>

<template>
  <view class="panel-card">
    <view class="panel-card__head">
      <view class="panel-card__title-wrap">
        <text class="panel-card__title">
          我的现场任务
        </text>
        <text class="panel-card__count">
          {{ props.tasks.length }}
        </text>
      </view>
      <text class="panel-card__link" @click="emit('viewAllTasks')">
        查看全部 ›
      </text>
    </view>

    <view class="tabs-row">
      <view
        v-for="tab in TASK_TABS"
        :key="tab.key"
        class="tab-item"
        :class="{ 'tab-item--active': activeTab === tab.key }"
        @click="activeTab = tab.key"
      >
        <text>{{ tab.label }}</text>
      </view>
    </view>

    <view v-if="filteredTasks.length > 0" class="task-list">
      <view
        v-for="task in filteredTasks.slice(0, 6)"
        :key="task.id"
        class="task-card"
        @click="emit('taskClick', task)"
      >
        <view class="task-card__top">
          <text
            class="mode-badge"
            :class="task.capture_mode === 'V' ? 'mode-badge--v' : 'mode-badge--p'"
          >
            {{ CAPTURE_MODE[task.capture_mode].short }}
          </text>
          <text class="task-card__code">
            {{ task.node_code }}
          </text>
          <text class="task-card__status">
            {{ getStatusLabel(task.node_status) }}
          </text>
        </view>
        <view class="task-card__title">
          {{ task.process_name }}
        </view>
        <view class="task-card__meta">
          <text>{{ getCategoryShort(task.category_code) }}</text>
          <text class="meta-dot">
            ｜
          </text>
          <text>{{ getStageLabel(task.stage_code) }}</text>
          <text class="meta-dot">
            ｜
          </text>
          <text>{{ task.site_part }}</text>
        </view>
        <view class="task-card__bottom">
          <text
            v-if="task.node_status === 'pending_rectify' && isDeadlineOverdue(task.rectify_deadline)"
            class="task-card__overdue"
          >
            已超期（截止 {{ task.rectify_deadline }}）
          </text>
          <text
            v-else-if="task.node_status === 'pending_rectify' && task.rectify_deadline"
            class="task-card__time"
          >
            期限：{{ task.rectify_deadline }}
          </text>
          <text v-else class="task-card__time">
            {{ task.submitted_at_display || task.created_at_display }}
          </text>
          <text
            class="task-card__action"
            :class="{ 'task-card__action--disabled': actionOf(task).disabled }"
          >
            {{ actionOf(task).label }}
          </text>
        </view>
      </view>
    </view>
    <EmptyStateCard v-else mode="inline" icon="list" title="当前分类下暂无匹配任务" />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.panel-card {
  @include card-surface;
  display: flex;
  flex-direction: column;
  gap: 16rpx;

  &__head {
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
  }

  &__title-wrap {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
  }

  &__title {
    font-size: 29rpx;
    font-weight: 600;
    color: $text-primary;
  }

  &__count {
    font-size: 22rpx;
    padding: 2rpx 12rpx;
    border-radius: 8rpx;
    background-color: #f0f3f8;
    color: $text-secondary;
  }

  &__link {
    font-size: 22rpx;
    color: $text-tertiary;
  }
}

.tabs-row {
  display: flex;
  flex-direction: row;
  border-bottom: 1rpx solid $border-divider;
}

.tab-item {
  flex: 1;
  text-align: center;
  padding: 6rpx 4rpx 14rpx;
  font-size: 25rpx;
  color: $text-secondary;
  border-bottom: 4rpx solid transparent;

  &--active {
    color: $brand-primary;
    font-weight: 600;
    border-bottom-color: $brand-primary;
  }
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}

.task-card {
  border: 1rpx solid $border-card;
  border-radius: 14rpx;
  padding: 18rpx 18rpx 14rpx;
  background-color: $bg-card;
  display: flex;
  flex-direction: column;
  gap: 10rpx;

  &__top {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
  }

  &__code {
    font-family: monospace;
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__status {
    margin-left: auto;
    font-size: 22rpx;
    color: $text-tertiary;
  }

  &__title {
    font-size: 28rpx;
    font-weight: 600;
    color: $text-primary;
    line-height: 1.4;
  }

  &__meta {
    display: flex;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    gap: 4rpx;
    font-size: 22rpx;
    color: $text-secondary;
  }

  &__bottom {
    margin-top: 4rpx;
    padding-top: 12rpx;
    border-top: 1rpx solid $border-divider;
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: center;
    gap: 12rpx;
  }

  &__overdue {
    font-size: 22rpx;
    font-weight: 600;
    color: $status-danger;
  }

  &__time {
    font-size: 22rpx;
    color: $text-tertiary;
  }

  &__action {
    font-size: 23rpx;
    font-weight: 600;
    color: $brand-primary;
    flex-shrink: 0;

    &--disabled {
      color: $text-tertiary;
      font-weight: 500;
    }
  }
}

.mode-badge {
  font-size: 20rpx;
  padding: 4rpx 10rpx;
  border-radius: 6rpx;
  font-weight: 500;

  &--v {
    background-color: $soft-red-bg;
    color: $soft-red-fg;
  }

  &--p {
    background-color: $soft-blue-bg;
    color: $soft-blue-fg;
  }
}

.meta-dot {
  color: $border-light;
}
</style>
