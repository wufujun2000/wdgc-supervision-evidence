<script setup lang="ts">
import type { ProjectOut } from '@/api/module_tenant'
import type { ProjectRoleCode } from '@/constants/enums'
import { computed } from 'vue'
import { PROJECT_ROLE, PROJECT_STATUS_META } from '@/constants/enums'
import { formatChineseToday } from '@/utils/date'
import { maskMobile } from '@/utils/password'

const props = defineProps<{
  userName: string
  userMobile: string | null | undefined
  project: ProjectOut
  projectRole: ProjectRoleCode | null
  enterpriseFrozen: boolean
}>()

const emit = defineEmits<{
  switchProject: []
}>()

const todayText = computed(() => formatChineseToday())
const statusMeta = computed(() => PROJECT_STATUS_META[props.project.status])
const roleLabel = computed(() =>
  props.projectRole ? PROJECT_ROLE[props.projectRole].label : '企业管理 / 只读成员',
)
</script>

<template>
  <view class="hero-card">
    <view class="hero-card__top">
      <view class="hero-card__identity">
        <text class="hero-card__greeting">
          {{ props.userName || '现场监理' }}
        </text>
        <text class="hero-card__role">
          {{ roleLabel }} · {{ maskMobile(props.userMobile, false) }}
        </text>
      </view>
      <view class="hero-card__switch" @click="emit('switchProject')">
        <text class="hero-card__switch-text">
          切换项目
        </text>
        <wd-icon name="swap" size="13px" color="#ffffff" />
      </view>
    </view>

    <view class="hero-card__project">
      <view class="hero-card__tags">
        <wd-tag :type="statusMeta.tagType" size="small">
          {{ statusMeta.label }}
        </wd-tag>
        <wd-tag v-if="props.enterpriseFrozen" type="danger" size="small">
          企业已冻结
        </wd-tag>
      </view>
      <text class="hero-card__project-name">
        {{ props.project.short_name || props.project.name }}
      </text>
      <text class="hero-card__meta">
        编码 {{ props.project.project_code }} · {{ todayText }}
      </text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.hero-card {
  background: $brand-hero-gradient;
  border-radius: 22rpx;
  padding: 26rpx 24rpx;
  color: $text-on-dark;
  box-shadow: $shadow-banner;
  display: flex;
  flex-direction: column;
  gap: 20rpx;

  &__top {
    display: flex;
    flex-direction: row;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12rpx;
  }

  &__identity {
    display: flex;
    flex-direction: column;
    gap: 4rpx;
    min-width: 0;
    flex: 1;
  }

  &__greeting {
    font-size: 32rpx;
    font-weight: 700;
  }

  &__role {
    font-size: 22rpx;
    color: $text-on-dark-muted;
  }

  &__switch {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 6rpx;
    padding: 8rpx 16rpx;
    border-radius: $radius-pill;
    background-color: rgba(255, 255, 255, 0.16);
    flex-shrink: 0;
  }

  &__switch-text {
    font-size: 22rpx;
    color: #ffffff;
  }

  &__project {
    display: flex;
    flex-direction: column;
    gap: 8rpx;
    padding-top: 14rpx;
    border-top: 1rpx solid rgba(255, 255, 255, 0.16);
  }

  &__tags {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 10rpx;
  }

  &__project-name {
    font-size: 29rpx;
    font-weight: 600;
    line-height: 1.35;
  }

  &__meta {
    font-size: 21rpx;
    color: #bfd0e6;
  }
}
</style>
