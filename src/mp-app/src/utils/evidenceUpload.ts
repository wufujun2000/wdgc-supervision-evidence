import type {
  EvidenceContentType,
  EvidenceMultipartInitParams,
  EvidenceMultipartSession,
} from '@/api/module_evidence'
import { sha256 } from 'js-sha256'
import { EvidenceMultipartAPI } from '@/api/module_evidence'
import { Storage } from '@/utils/storage'

export const EVIDENCE_CHUNK_SIZE_BYTES = 2 * 1024 * 1024

const DEFAULT_MAX_RETRIES = 3
const DEFAULT_RETRY_DELAY_MS = 1_000
const DEFAULT_POLL_INTERVAL_MS = 1_000
const DEFAULT_POLL_TIMEOUT_MS = 60_000
const SESSION_KEY_PREFIX = 'evidence-multipart-v1'

export interface EvidenceUploadProgress {
  /** 服务端已确认接收的分片数，不是本地已发送字节数。 */
  received: number
  total: number
  percent: number
}

export interface EvidenceUploadResult {
  sessionId: string
  legalHoldStatus: string | null
}

export interface EvidenceUploadOptions {
  projectId: number
  filePath: string
  fileSize: number
  onProgress?: (progress: EvidenceUploadProgress) => void
}

export interface EvidenceUploadTask extends Promise<EvidenceUploadResult> {
  /** 取消当前 Alova 请求并保留会话；不会调用服务端 DELETE。 */
  cancel: () => Promise<void>
  abort: () => Promise<void>
}

export interface EvidenceFileReader {
  read: (filePath: string, position: number, length: number) => Promise<ArrayBuffer>
}

export type EvidenceRequest<T> = PromiseLike<T> & {
  abort?: () => void | Promise<void>
}

export interface EvidenceMultipartClient {
  init: (params: EvidenceMultipartInitParams) => EvidenceRequest<EvidenceMultipartSession>
  get: (sessionId: string) => EvidenceRequest<EvidenceMultipartSession>
  uploadChunk: (
    sessionId: string,
    chunkIndex: number,
    chunk: ArrayBuffer,
    chunkSha256: string,
  ) => EvidenceRequest<EvidenceMultipartSession>
  complete: (sessionId: string) => EvidenceRequest<EvidenceMultipartSession>
}

export interface EvidenceSessionStorage {
  get: <T>(key: string) => T | undefined
  set: (key: string, value: unknown) => void
  remove: (key: string) => void
}

/** 注入点用于小型单元测试；生产默认始终为 2MiB、微信 reader 和真实 API。 */
export interface EvidenceUploadDependencies {
  api?: EvidenceMultipartClient
  reader?: EvidenceFileReader
  storage?: EvidenceSessionStorage
  chunkSize?: number
  maxRetries?: number
  retryDelayMs?: number
  pollIntervalMs?: number
  pollTimeoutMs?: number
  sleep?: (milliseconds: number) => Promise<void>
  now?: () => number
}

interface PersistedEvidenceSession {
  sessionId: string
  projectId: number
  fileSha: string
  filePath: string
  fileSize: number
  fileName: string
  contentType: EvidenceContentType
}

interface UploadControl {
  throwIfCancelled: () => void
  send: <T>(request: EvidenceRequest<T>) => Promise<T>
  sleep: (milliseconds: number) => Promise<void>
}

export class EvidenceUploadCancelledError extends Error {
  constructor() {
    super('证据上传已取消，会话已保留，可从断点继续上传')
    this.name = 'AbortError'
  }
}

export function getEvidenceSessionStorageKey(projectId: number, fileSha: string): string {
  return `${SESSION_KEY_PREFIX}:${encodeURIComponent(String(projectId))}:${fileSha}`
}

export function getEvidenceFileMetadata(filePath: string): {
  fileName: string
  contentType: EvidenceContentType
} {
  const baseName = filePath.split(/[?#]/, 1)[0].split(/[\\/]/).pop() ?? ''
  const extension = /\.[^.]+$/.exec(baseName)?.[0].toLowerCase()
  const contentTypeByExtension: Record<string, EvidenceContentType> = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.mp4': 'video/mp4',
    '.pdf': 'application/pdf',
  }
  const contentType = extension ? contentTypeByExtension[extension] : undefined
  if (!extension || !contentType)
    throw new Error('不支持的证据文件类型，仅支持 jpg、jpeg、mp4、pdf')

  let fileName = baseName.replace(/[^\w.-]/g, '_')
  if (fileName.toLowerCase() === extension)
    fileName = `evidence${extension}`
  return { fileName, contentType }
}

/** 微信小程序专用：readFile 的 position/length 均为字节，未设置 encoding 时返回 ArrayBuffer。 */
export function createWeixinEvidenceFileReader(): EvidenceFileReader {
  if (typeof wx === 'undefined' || typeof wx.getFileSystemManager !== 'function') {
    throw new TypeError('证据分片上传目前仅支持微信小程序（需要 FileSystemManager.readFile）')
  }
  const fileSystem = wx.getFileSystemManager()
  return {
    read(filePath, position, length) {
      return new Promise<ArrayBuffer>((resolve, reject) => {
        fileSystem.readFile({
          filePath,
          position,
          length,
          success: (result) => {
            if (typeof result.data === 'string') {
              reject(new TypeError('微信 readFile 未返回 ArrayBuffer'))
              return
            }
            resolve(result.data)
          },
          fail: error => reject(new Error(error.errMsg || '微信 readFile 读取失败')),
        })
      })
    },
  }
}

function validateUploadOptions(options: EvidenceUploadOptions, chunkSize: number): number {
  if (!Number.isSafeInteger(options.projectId) || options.projectId <= 0)
    throw new Error('projectId 必须为正整数')
  if (!options.filePath)
    throw new Error('证据临时文件路径不能为空')
  if (!Number.isSafeInteger(options.fileSize) || options.fileSize <= 0)
    throw new Error('证据文件大小必须为正整数')
  if (!Number.isSafeInteger(chunkSize) || chunkSize <= 0)
    throw new Error('分片大小必须为正整数')
  return Math.ceil(options.fileSize / chunkSize)
}

async function readChunk(
  reader: EvidenceFileReader,
  filePath: string,
  position: number,
  length: number,
  control: UploadControl,
): Promise<ArrayBuffer> {
  control.throwIfCancelled()
  let data: ArrayBuffer
  try {
    data = await reader.read(filePath, position, length)
  }
  catch (error) {
    control.throwIfCancelled()
    const reason = error instanceof Error ? `：${error.message}` : ''
    throw new Error(`本地证据文件不可用或读取失败${reason}`)
  }
  control.throwIfCancelled()
  if (data.byteLength !== length)
    throw new Error(`本地证据文件大小已变化：期望读取 ${length} 字节，实际 ${data.byteLength} 字节`)
  return data
}

async function hashWholeFile(
  reader: EvidenceFileReader,
  options: EvidenceUploadOptions,
  chunkSize: number,
  control: UploadControl,
): Promise<string> {
  const hash = sha256.create()
  for (let position = 0; position < options.fileSize; position += chunkSize) {
    const length = Math.min(chunkSize, options.fileSize - position)
    hash.update(new Uint8Array(await readChunk(reader, options.filePath, position, length, control)))
  }
  return hash.hex()
}

function receivedChunkSet(session: EvidenceMultipartSession, totalChunks: number): Set<number> {
  return new Set(session.received_chunks.filter(index => Number.isInteger(index) && index >= 0 && index < totalChunks))
}

function assertMatchingSession(
  session: EvidenceMultipartSession,
  sessionId: string,
  chunkSize: number,
  totalChunks: number,
): void {
  if (session.session_id !== sessionId)
    throw new Error('服务端证据上传会话 ID 不匹配')
  if (session.chunk_size !== chunkSize || session.total_chunks !== totalChunks) {
    throw new Error('服务端证据分片参数与当前文件不匹配，不能换文件继续同一会话')
  }
}

function httpStatus(error: unknown): number | undefined {
  const status = (error as { statusCode?: unknown } | null)?.statusCode
  return typeof status === 'number' ? status : undefined
}

async function requestWithRetry<T>(
  control: UploadControl,
  maxRetries: number,
  retryDelayMs: number,
  factory: () => EvidenceRequest<T>,
): Promise<T> {
  let retry = 0
  while (true) {
    control.throwIfCancelled()
    try {
      return await control.send(factory())
    }
    catch (error) {
      control.throwIfCancelled()
      const status = httpStatus(error)
      const retryable = status === undefined || status >= 500
      if (!retryable || retry >= maxRetries)
        throw error
      retry += 1
      await control.sleep(retryDelayMs * 2 ** (retry - 1))
    }
  }
}

async function completeOnceWithRefresh(
  api: EvidenceMultipartClient,
  sessionId: string,
  control: UploadControl,
  maxRetries: number,
  retryDelayMs: number,
  applySession: (session: EvidenceMultipartSession) => void,
): Promise<void> {
  control.throwIfCancelled()
  try {
    applySession(await control.send(api.complete(sessionId)))
  }
  catch (error) {
    control.throwIfCancelled()
    const status = httpStatus(error)
    if (status !== undefined && status >= 400 && status < 500 && status !== 409)
      throw error
    applySession(await requestWithRetry(control, maxRetries, retryDelayMs, () => api.get(sessionId)))
  }
}

function toUploadResult(session: EvidenceMultipartSession): EvidenceUploadResult {
  return {
    sessionId: session.session_id,
    legalHoldStatus: session.legal_hold_status,
  }
}

async function executeEvidenceUpload(
  options: EvidenceUploadOptions,
  dependencies: EvidenceUploadDependencies,
  control: UploadControl,
): Promise<EvidenceUploadResult> {
  const chunkSize = dependencies.chunkSize ?? EVIDENCE_CHUNK_SIZE_BYTES
  const totalChunks = validateUploadOptions(options, chunkSize)
  const { fileName, contentType } = getEvidenceFileMetadata(options.filePath)
  const reader = dependencies.reader ?? createWeixinEvidenceFileReader()
  const storage = dependencies.storage ?? Storage
  const api = dependencies.api ?? EvidenceMultipartAPI
  const maxRetries = dependencies.maxRetries ?? DEFAULT_MAX_RETRIES
  const retryDelayMs = dependencies.retryDelayMs ?? DEFAULT_RETRY_DELAY_MS
  const pollIntervalMs = dependencies.pollIntervalMs ?? DEFAULT_POLL_INTERVAL_MS
  const pollTimeoutMs = dependencies.pollTimeoutMs ?? DEFAULT_POLL_TIMEOUT_MS
  const now = dependencies.now ?? Date.now

  const fileSha = await hashWholeFile(reader, options, chunkSize, control)
  const storageKey = getEvidenceSessionStorageKey(options.projectId, fileSha)
  const persisted = storage.get<PersistedEvidenceSession>(storageKey)
  let session: EvidenceMultipartSession

  if (persisted) {
    if (
      persisted.projectId !== options.projectId
      || persisted.fileSha !== fileSha
      || persisted.fileSize !== options.fileSize
      || persisted.contentType !== contentType
    ) {
      throw new Error('本地证据会话与当前文件不匹配，不能换文件继续同一会话')
    }

    session = await requestWithRetry(control, maxRetries, retryDelayMs, () => api.get(persisted.sessionId))
    if (session.status === 'aborted' || session.status === 'expired') {
      storage.remove(storageKey)
      session = await requestWithRetry(control, maxRetries, retryDelayMs, () => api.init({
        project_id: options.projectId,
        filename: fileName,
        file_size: options.fileSize,
        sha256: fileSha,
        content_type: contentType,
      }))
    }
    else if (persisted.filePath !== options.filePath || persisted.fileName !== fileName) {
      // 文件从临时目录迁入离线持久化沙箱路径后，projectId + fileSha + fileSize + contentType
      // 四项均严格一致时允许复用原会话续传，并同步更新本地记录的最新路径与文件名。
      storage.set(storageKey, {
        ...persisted,
        filePath: options.filePath,
        fileName,
      } satisfies PersistedEvidenceSession)
    }
  }
  else {
    session = await requestWithRetry(control, maxRetries, retryDelayMs, () => api.init({
      project_id: options.projectId,
      filename: fileName,
      file_size: options.fileSize,
      sha256: fileSha,
      content_type: contentType,
    }))
  }

  const sessionId = session.session_id
  assertMatchingSession(session, sessionId, chunkSize, totalChunks)
  storage.set(storageKey, {
    sessionId,
    projectId: options.projectId,
    fileSha,
    filePath: options.filePath,
    fileSize: options.fileSize,
    fileName,
    contentType,
  } satisfies PersistedEvidenceSession)

  let received = receivedChunkSet(session, totalChunks)
  const applySession = (next: EvidenceMultipartSession) => {
    assertMatchingSession(next, sessionId, chunkSize, totalChunks)
    session = next
    received = receivedChunkSet(next, totalChunks)
    options.onProgress?.({
      received: received.size,
      total: totalChunks,
      percent: Math.min(100, Math.floor(received.size / totalChunks * 100)),
    })
  }
  applySession(session)
  const currentSession = (): EvidenceMultipartSession => session

  if (session.status === 'done') {
    storage.remove(storageKey)
    return toUploadResult(session)
  }

  // failed 是后端允许重试的可恢复状态；缺片则补片，齐片则直接重试完成。
  for (let index = 0; index < totalChunks && (currentSession().status === 'uploading' || currentSession().status === 'failed'); index += 1) {
    if (received.has(index))
      continue

    const position = index * chunkSize
    const length = Math.min(chunkSize, options.fileSize - position)
    const chunk = await readChunk(reader, options.filePath, position, length, control)
    const chunkSha = sha256.create().update(new Uint8Array(chunk)).hex()
    let conflictRefreshes = 0

    while (!received.has(index)) {
      try {
        const uploaded = await requestWithRetry(
          control,
          maxRetries,
          retryDelayMs,
          () => api.uploadChunk(sessionId, index, chunk, chunkSha),
        )
        applySession(uploaded)
        if (!received.has(index))
          throw new Error(`服务端未确认分片 ${index}，停止上传以避免误报进度`)
      }
      catch (error) {
        if (httpStatus(error) !== 409)
          throw error
        conflictRefreshes += 1
        if (conflictRefreshes > maxRetries)
          throw error
        const refreshed = await requestWithRetry(control, maxRetries, retryDelayMs, () => api.get(sessionId))
        applySession(refreshed)
        if (refreshed.status !== 'uploading' && refreshed.status !== 'failed')
          break
      }
    }
  }

  if (currentSession().status === 'done') {
    storage.remove(storageKey)
    return toUploadResult(session)
  }
  if (!['uploading', 'failed', 'remote_uploading'].includes(currentSession().status)) {
    throw new Error(`证据上传会话进入 ${session.status}：${session.error_message || '请稍后恢复重试'}；会话已保留`)
  }

  if (currentSession().status === 'uploading' || currentSession().status === 'failed') {
    await completeOnceWithRefresh(api, sessionId, control, maxRetries, retryDelayMs, applySession)
  }

  if (currentSession().status !== 'done' && currentSession().status !== 'remote_uploading') {
    throw new Error(`证据合并失败或会话不可用（${session.status}）：${session.error_message || '请恢复重试'}；会话已保留`)
  }

  const startedPolling = now()
  const maxPolls = Math.max(1, Math.ceil(pollTimeoutMs / pollIntervalMs))
  for (let poll = 0; currentSession().status !== 'done' && poll < maxPolls; poll += 1) {
    control.throwIfCancelled()
    if (now() - startedPolling >= pollTimeoutMs)
      break
    await control.sleep(pollIntervalMs)
    control.throwIfCancelled()
    const polled = await requestWithRetry(control, maxRetries, retryDelayMs, () => api.get(sessionId))
    applySession(polled)
    if (polled.status !== 'done' && polled.status !== 'remote_uploading') {
      throw new Error(`证据远端合并未完成（${polled.status}）：${polled.error_message || '请恢复重试'}；会话已保留`)
    }
  }

  if (currentSession().status === 'remote_uploading') {
    // 轮询超时后主动触发一次服务端租约恢复；409/网络错误/超时先 GET 刷新，不能盲目重复调用。
    await completeOnceWithRefresh(api, sessionId, control, maxRetries, retryDelayMs, applySession)
  }
  if (currentSession().status === 'failed')
    throw new Error(`证据上传失败：${session.error_message || '服务端已标记 failed'}；会话已保留，可重试完成`)
  if (currentSession().status !== 'done')
    throw new Error(`证据远端仍在处理；会话 ${sessionId} 已保留，可稍后重试`)
  storage.remove(storageKey)
  return toUploadResult(session)
}

export function uploadEvidenceFile(
  options: EvidenceUploadOptions,
  dependencies: EvidenceUploadDependencies = {},
): EvidenceUploadTask {
  let cancelled = false
  let activeRequest: EvidenceRequest<unknown> | undefined
  const sleep = dependencies.sleep ?? ((milliseconds) => {
    return new Promise<void>((resolve) => {
      setTimeout(resolve, milliseconds)
    })
  })

  const control: UploadControl = {
    throwIfCancelled() {
      if (cancelled)
        throw new EvidenceUploadCancelledError()
    },
    async send<T>(request: EvidenceRequest<T>): Promise<T> {
      activeRequest = request
      try {
        return await request
      }
      finally {
        if (activeRequest === request)
          activeRequest = undefined
      }
    },
    sleep,
  }

  const promise = executeEvidenceUpload(options, dependencies, control)
  const cancel = async () => {
    cancelled = true
    await activeRequest?.abort?.()
  }
  return Object.assign(promise, { cancel, abort: cancel })
}
