<script setup lang="ts">
import type { AdaptedNodeTask } from '@/adapter'
import { computed } from 'vue'
import HomeHeroCard from '@/components/common/HomeHeroCard.vue'
import HomeStatsPanel from '@/components/common/HomeStatsPanel.vue'
import HomeWorkbenchPanel from '@/components/common/HomeWorkbenchPanel.vue'
import MobileTabBar from '@/components/common/MobileTabBar.vue'
import MpNavBar from '@/components/common/MpNavBar.vue'
import ScopeGuardCard from '@/components/common/ScopeGuardCard.vue'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUploadQueueStore } from '@/store/uploadQueueStore'
import { useUserStore } from '@/store/userStore'
import { reLaunchLogin, switchToTab } from '@/utils/mpNav'

definePage({
  name: 'home',
  style: {
    navigationBarTitleText: '工作台',
    navigationStyle: 'custom',
  },
})

const userStore = useUserStore()
const sessionStore = useMpSessionStore()
const queueStore = useUploadQueueStore()

const project = computed(() => sessionStore.currentProject)
const hasSiteDuty = computed(() => sessionStore.myProjectRole !== null)
const queueCount = computed(() =>
  queueStore.countPending(sessionStore.selectedProjectId, userStore.userInfo?.id ?? null),
)

onShow(async () => {
  if (!userStore.isLoggedIn() || sessionStore.isPlatformRole)
    return
  if (!sessionStore.selectedProjectId) {
    reLaunchLogin(true)
    return
  }
  try {
    await sessionStore.refreshCurrentProject()
  }
  catch {
    // 冻结或网络异常时保留已加载视图与错误提示
  }
})

function sealedCountByNode(nodeId: number): number {
  return sessionStore.projectSealedMediaByNode(nodeId).filter(m => m.status === 'sealed').length
}

function handleTaskClick(task: AdaptedNodeTask) {
  sessionStore.activeTaskId = task.id
  if (task.node_status === 'pending') {
    uni.navigateTo({ url: '/pages/capture/index' })
    return
  }
  if (task.node_status === 'pending_rectify' || task.node_status === 'closed_rectified') {
    uni.navigateTo({ url: '/pages/hazard/index' })
    return
  }
  sessionStore.tasksInitialTab = 'closed'
  switchToTab('/pages/tasks/index')
}

function goSelectNode() {
  sessionStore.tasksAutoOpenSelectNode = true
  switchToTab('/pages/tasks/index')
}

function goRectify() {
  sessionStore.tasksInitialTab = 'pending_rectify'
  switchToTab('/pages/tasks/index')
}

function goSpecial() {
  uni.navigateTo({ url: '/pages/special-evidence/index' })
}

function goQueue() {
  switchToTab('/pages/upload-queue/index')
}
</script>

<template>
  <view class="home-page">
    <MpNavBar title="监理履职工作台" :subtitle="project?.short_name || ''" dark />
    <view class="home-body">
      <ScopeGuardCard
        v-if="sessionStore.isPlatformRole"
        mode="platform_isolated"
        title="平台管理账号不可进入现场工作台"
        desc="请使用电脑平台端进行企业治理与标准节点库管理。"
        action-text="返回登录页"
        @action="reLaunchLogin(false)"
      />

      <ScopeGuardCard
        v-else-if="!project"
        mode="no_project"
        title="尚未选择工程项目"
        desc="请选择您已获任命的工程项目进入现场工作台。"
        action-text="选择项目"
        @action="reLaunchLogin(true)"
      />

      <template v-else>
        <HomeHeroCard
          :user-name="userStore.userInfo?.name || userStore.userInfo?.username || ''"
          :user-mobile="userStore.userInfo?.mobile"
          :project="project"
          :project-role="sessionStore.myProjectRole"
          :enterprise-frozen="sessionStore.enterpriseFrozen"
          @switch-project="reLaunchLogin(true)"
        />

        <ScopeGuardCard
          v-if="sessionStore.enterpriseFrozen"
          mode="tenant_frozen"
          title="企业已冻结（只读模式）"
          desc="当前企业已被冻结，所有拍摄、提交与销项写入入口已关闭；已加载的历史记录仍保留只读查阅。"
        />

        <HomeStatsPanel
          :workbench="sessionStore.workbench"
          :queue-count="queueCount"
          :has-site-duty="hasSiteDuty"
          @go-select-node="goSelectNode"
          @go-rectify="goRectify"
          @go-special="goSpecial"
          @go-queue="goQueue"
        />

        <ScopeGuardCard
          v-if="!hasSiteDuty"
          mode="enterprise_no_site_role"
          title="企业管理身份（无本项目现场任命）"
          desc="依据权责隔离原则，企业拥有者或管理员未经项目任命不可直接代采、销项或代行总监批注。"
        />

        <HomeWorkbenchPanel
          :tasks="sessionStore.tasks"
          :project-status="project.status"
          :enterprise-frozen="sessionStore.enterpriseFrozen"
          :project-role="sessionStore.myProjectRole"
          :bound-categories="sessionStore.myHazardCodes"
          :current-user-id="userStore.userInfo?.id ?? null"
          :sealed-count-by-node="sealedCountByNode"
          @task-click="handleTaskClick"
          @view-all-tasks="switchToTab('/pages/tasks/index')"
        />
      </template>
    </view>
    <MobileTabBar active="home" />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.home-page {
  min-height: 100vh;
  background-color: $bg-page;
  display: flex;
  flex-direction: column;
}

.home-body {
  padding: 20rpx $space-page $tabbar-safe-padding;
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}
</style>
