import type { MediaTypeCode } from '@/constants/enums'
import { defineStore } from 'pinia'
import { formatDateTime } from '@/utils/date'
import { uploadEvidenceFile } from '@/utils/evidenceUpload'

export type UploadQueueStatus = 'uploading' | 'paused' | 'failed' | 'completed'

export interface UploadQueueItem {
  id: string
  projectId: number
  userId: number | null
  taskId: number | null
  nodeCode: string
  processName: string
  sitePart: string
  mediaType: MediaTypeCode
  filePath: string
  fileName: string
  fileSizeBytes: number
  chunkSizeBytes: number
  totalChunks: number
  receivedChunks: number
  percent: number
  sessionId: string | null
  status: UploadQueueStatus
  errorReason: string
  updatedAt: string
}

const CHUNK_BYTES = 2 * 1024 * 1024
const activeTasks = new Map<string, ReturnType<typeof uploadEvidenceFile>>()

/**
 * 真实弱网分片上传队列（与 evidenceUpload.ts 2MiB 断点续传会话联动）。
 * 不含任何静态 Mock 数据，状态由 Pinia persist 插件本地持久化。
 */
export const useUploadQueueStore = defineStore('mpUploadQueue', {
  state: () => ({
    items: [] as UploadQueueItem[],
  }),

  actions: {
    enqueue(params: {
      projectId: number
      userId: number | null
      taskId: number | null
      nodeCode: string
      processName: string
      sitePart: string
      mediaType: MediaTypeCode
      filePath: string
      fileName: string
      fileSizeBytes: number
      sessionId?: string | null
      status?: UploadQueueStatus
      errorReason?: string
    }): UploadQueueItem {
      const totalChunks = Math.max(1, Math.ceil(params.fileSizeBytes / CHUNK_BYTES))
      const item: UploadQueueItem = {
        id: `uq-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        projectId: params.projectId,
        userId: params.userId,
        taskId: params.taskId,
        nodeCode: params.nodeCode,
        processName: params.processName,
        sitePart: params.sitePart,
        mediaType: params.mediaType,
        filePath: params.filePath,
        fileName: params.fileName,
        fileSizeBytes: params.fileSizeBytes,
        chunkSizeBytes: CHUNK_BYTES,
        totalChunks,
        receivedChunks: params.status === 'completed' ? totalChunks : 0,
        percent: params.status === 'completed' ? 100 : 0,
        sessionId: params.sessionId ?? null,
        status: params.status ?? 'paused',
        errorReason: params.errorReason ?? '',
        updatedAt: formatDateTime(),
      }
      this.items.unshift(item)
      return item
    },

    updateItem(id: string, patch: Partial<UploadQueueItem>) {
      const idx = this.items.findIndex(i => i.id === id)
      if (idx < 0)
        return
      this.items[idx] = {
        ...this.items[idx],
        ...patch,
        updatedAt: formatDateTime(),
      }
    },

    async resumeItem(id: string): Promise<boolean> {
      const item = this.items.find(i => i.id === id)
      if (!item || item.status === 'completed' || item.status === 'uploading')
        return false
      this.updateItem(id, { status: 'uploading', errorReason: '' })
      const task = uploadEvidenceFile({
        projectId: item.projectId,
        filePath: item.filePath,
        fileSize: item.fileSizeBytes,
        onProgress: (progress) => {
          this.updateItem(id, {
            receivedChunks: progress.received,
            totalChunks: progress.total,
            percent: progress.percent,
          })
        },
      })
      activeTasks.set(id, task)
      try {
        const res = await task
        this.updateItem(id, {
          sessionId: res.sessionId,
          receivedChunks: item.totalChunks,
          percent: 100,
          status: 'completed',
          errorReason: '',
        })
        return true
      }
      catch (err) {
        const message = err instanceof Error ? err.message : '续传失败，请检查网络后重试'
        this.updateItem(id, {
          status: (err as Error)?.name === 'AbortError' ? 'paused' : 'failed',
          errorReason: message,
        })
        return false
      }
      finally {
        activeTasks.delete(id)
      }
    },

    async pauseItem(id: string) {
      const task = activeTasks.get(id)
      if (task) {
        await task.cancel()
        return
      }
      const item = this.items.find(i => i.id === id)
      if (item && item.status !== 'completed')
        this.updateItem(id, { status: 'paused' })
    },

    removeItem(id: string) {
      this.items = this.items.filter(i => i.id !== id)
    },

    listVisible(projectId: number, userId: number | null) {
      if (!projectId || userId === null)
        return []
      return this.items.filter(i => i.projectId === projectId && i.userId === userId)
    },

    countPending(projectId: number, userId: number | null) {
      return this.listVisible(projectId, userId).filter(i => i.status !== 'completed').length
    },
  },
})
