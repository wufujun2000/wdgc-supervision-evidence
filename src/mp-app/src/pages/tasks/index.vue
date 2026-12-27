<script setup lang="ts">
import type { AdaptedCatalogNode, AdaptedNodeTask } from '@/adapter'
import { computed, ref } from 'vue'
import { resolveTaskActionGuard } from '@/adapter'
import EmptyStateCard from '@/components/common/EmptyStateCard.vue'
import MobileTabBar from '@/components/common/MobileTabBar.vue'
import SelectNodePopup from '@/components/tasks/SelectNodePopup.vue'
import TaskCardItem from '@/components/tasks/TaskCardItem.vue'
import TaskDetailPopup from '@/components/tasks/TaskDetailPopup.vue'
import TaskFilterBar from '@/components/tasks/TaskFilterBar.vue'
import { PROJECT_STATUS_META } from '@/constants/enums'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUserStore } from '@/store/userStore'

definePage({
  name: 'tasks',
  style: {
    navigationBarTitleText: '项目节点任务',
  },
})

const userStore = useUserStore()
const sessionStore = useMpSessionStore()

const activeTab = ref<'pending' | 'pending_rectify' | 'closed'>('pending')
const keyword = ref('')
const showSelectPopup = ref(false)
const catalogLoading = ref(false)
const showDetail = ref(false)
const detailTaskId = ref(0)

const project = computed(() => sessionStore.currentProject)
const canSelectNode = computed(() =>
  Boolean(project.value && !sessionStore.enterpriseFrozen && sessionStore.myProjectRole && PROJECT_STATUS_META[project.value.status].canSelectNode),
)

const counts = computed(() => ({
  pending: sessionStore.tasks.filter(t => t.node_status === 'pending').length,
  pending_rectify: sessionStore.tasks.filter(t => t.node_status === 'pending_rectify').length,
  closed: sessionStore.tasks.filter(t => t.node_status === 'closed_normal' || t.node_status === 'closed_rectified').length,
}))

const filteredTasks = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return sessionStore.tasks.filter((t) => {
    const matchTab = activeTab.value === 'closed'
      ? (t.node_status === 'closed_normal' || t.node_status === 'closed_rectified')
      : t.node_status === activeTab.value
    if (!matchTab)
      return false
    if (!kw)
      return true
    return `${t.node_code} ${t.process_name} ${t.site_part}`.toLowerCase().includes(kw)
  })
})

const detailTask = computed(() => sessionStore.tasks.find(t => t.id === detailTaskId.value) ?? null)
const detailMedia = computed(() => detailTask.value ? sessionStore.projectSealedMediaByNode(detailTask.value.id) : [])
const detailReviews = computed(() => detailTask.value ? (sessionStore.reviewsByNodeId[detailTask.value.id] ?? []) : [])

function sealedCountOf(nodeId: number): number {
  return sessionStore.projectSealedMediaByNode(nodeId).filter(m => m.status === 'sealed').length
}

function guardOf(task: AdaptedNodeTask) {
  const nodeMedia = sessionStore.projectSealedMediaByNode(task.id)
  return resolveTaskActionGuard({
    task,
    sealedEvidenceCount: nodeMedia.filter(m => m.status === 'sealed').length,
    linkedEvidenceCount: nodeMedia.length,
    projectStatus: project.value?.status ?? 1,
    enterpriseFrozen: sessionStore.enterpriseFrozen,
    projectRole: sessionStore.myProjectRole,
    boundCategories: sessionStore.myHazardCodes,
    currentUserId: userStore.userInfo?.id ?? null,
  })
}

async function openSelectPopup() {
  showSelectPopup.value = true
  await searchCatalog('')
}

async function searchCatalog(kw: string) {
  catalogLoading.value = true
  try {
    await sessionStore.loadNodeCatalog(kw)
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '加载节点目录失败', icon: 'none' })
  }
  finally {
    catalogLoading.value = false
  }
}

async function handleCreateNode(payload: { node: AdaptedCatalogNode, sitePart: string, description: string }) {
  try {
    await sessionStore.addNodeTask(payload.node, payload.sitePart, payload.description)
    showSelectPopup.value = false
    activeTab.value = 'pending'
    uni.showToast({ title: '已添加节点任务', icon: 'success' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '添加节点任务失败', icon: 'none' })
  }
}

async function openDetail(taskId: number) {
  detailTaskId.value = taskId
  showDetail.value = true
  try {
    await sessionStore.loadNodeReviews(taskId)
  }
  catch {
    // 保留已有缓存，错误提示由 HTTP 拦截器处理
  }
}

function goCapture(taskId: number) {
  const task = sessionStore.tasks.find(t => t.id === taskId)
  if (!task)
    return
  const g = guardOf(task)
  if (!g.canCapture) {
    uni.showModal({ title: '暂不可执行采集', content: g.captureReason || '当前仅支持只读查看。', showCancel: false, confirmText: '知道了' })
    return
  }
  sessionStore.activeTaskId = taskId
  uni.navigateTo({ url: '/pages/capture/index' })
}

function goHazard(taskId: number) {
  sessionStore.activeTaskId = taskId
  // 冻结/停工/竣工/无权均放行进入 P-MP-05 只读查阅历史记录（DoD #17）
  uni.navigateTo({ url: '/pages/hazard/index' })
}

function handleVoidTask(task: AdaptedNodeTask) {
  uni.showModal({
    title: '作废空白待留证任务',
    content: `确认作废【${task.node_code} · ${task.site_part}】？仅零证据空白任务允许作废。`,
    confirmText: '确认作废',
    cancelText: '取消',
    success: async (res) => {
      if (!res.confirm)
        return
      try {
        await sessionStore.voidBlankTask(task.id, task.lock_version)
        uni.showToast({ title: '已作废空白任务', icon: 'success' })
      }
      catch (err) {
        uni.showToast({ title: err instanceof Error ? err.message : '作废失败，请重试', icon: 'none' })
      }
    },
  })
}

async function handleVerifyHash(mediaId: number) {
  try {
    const res = await sessionStore.verifyMediaHash(mediaId)
    uni.showToast({ title: res.verified ? '哈希核验通过' : '哈希异常', icon: res.verified ? 'success' : 'none' })
  }
  catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '核验失败', icon: 'none' })
  }
}

onShow(async () => {
  if (sessionStore.tasksInitialTab) {
    activeTab.value = sessionStore.tasksInitialTab
    sessionStore.tasksInitialTab = null
  }
  if (sessionStore.selectedProjectId) {
    try {
      await sessionStore.refreshCurrentProject()
    }
    catch {
      // 保留当前视图
    }
  }
  if (sessionStore.tasksAutoOpenSelectNode && canSelectNode.value) {
    sessionStore.tasksAutoOpenSelectNode = false
    openSelectPopup()
  }
})
</script>

<template>
  <view class="tasks-page">
    <view class="tasks-body">
      <view v-if="canSelectNode" class="top-action">
        <wd-button type="primary" block @click="openSelectPopup">
          + 按工点部位选加节点
        </wd-button>
      </view>

      <TaskFilterBar
        v-model:active-tab="activeTab"
        v-model:keyword="keyword"
        :counts="counts"
      />

      <view v-if="filteredTasks.length > 0" class="task-stack">
        <TaskCardItem
          v-for="task in filteredTasks"
          :key="task.id"
          :task="task"
          :guard="guardOf(task)"
          :sealed-count="sealedCountOf(task.id)"
          @open-detail="openDetail"
          @go-capture="goCapture"
          @go-hazard="goHazard"
          @void-task="handleVoidTask"
        />
      </view>
      <EmptyStateCard v-else title="当前筛选下暂无节点任务" desc="在监或筹备中项目可通过上方按钮选加标准或扩展节点。" />
    </view>

    <SelectNodePopup
      v-model:show="showSelectPopup"
      :nodes="sessionStore.catalogNodes"
      :baseline-code="sessionStore.catalogBaselineCode"
      :loading="catalogLoading"
      @search="searchCatalog"
      @submit="handleCreateNode"
    />

    <TaskDetailPopup
      v-model:show="showDetail"
      :task="detailTask"
      :media-items="detailMedia"
      :reviews="detailReviews"
      @preview-media="sessionStore.previewControlledMedia"
      @verify-hash="handleVerifyHash"
    />

    <MobileTabBar active="tasks" />
  </view>
</template>

<style lang="scss" scoped>
@use '../../styles/tokens.scss' as *;

.tasks-page {
  min-height: 100vh;
  background-color: $bg-page;
}

.tasks-body {
  padding: $space-page $space-page $tabbar-safe-padding;
  display: flex;
  flex-direction: column;
  gap: 16rpx;
}

.task-stack {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}
</style>
