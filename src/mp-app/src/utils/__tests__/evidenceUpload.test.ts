import type { EvidenceMultipartInitParams, EvidenceMultipartSession } from '@/api/module_evidence'
import type {
  EvidenceMultipartClient,
  EvidenceRequest,
  EvidenceSessionStorage,
  EvidenceUploadDependencies,
} from '@/utils/evidenceUpload'
import { createHash } from 'node:crypto'
import { describe, expect, it, vi } from 'vitest'
import {
  getEvidenceFileMetadata,
  getEvidenceSessionStorageKey,
  uploadEvidenceFile,
} from '@/utils/evidenceUpload'

function requestOf<T>(value: T): EvidenceRequest<T> {
  return Object.assign(Promise.resolve(value), { abort: vi.fn(() => Promise.resolve()) })
}

function digest(data: ArrayBuffer | Uint8Array): string {
  return createHash('sha256').update(data instanceof Uint8Array ? data : new Uint8Array(data)).digest('hex')
}

function sessionOf(overrides: Partial<EvidenceMultipartSession> = {}): EvidenceMultipartSession {
  return {
    session_id: 'session-1',
    status: 'uploading',
    chunk_size: 4,
    total_chunks: 3,
    received_chunks: [],
    expires_at: null,
    legal_hold_status: null,
    error_message: null,
    ...overrides,
  }
}

class FakeEvidenceApi implements EvidenceMultipartClient {
  session = sessionOf()
  initParams: EvidenceMultipartInitParams[] = []
  uploaded: Array<{ index: number, bytes: ArrayBuffer, sha256: string }> = []
  uploadFailures: unknown[] = []
  completeFailures: unknown[] = []

  init = vi.fn((params: EvidenceMultipartInitParams) => {
    this.initParams.push(params)
    this.session = sessionOf({
      session_id: `session-${this.initParams.length}`,
      chunk_size: 4,
      total_chunks: Math.ceil(params.file_size / 4),
    })
    return requestOf(this.session)
  })

  get = vi.fn((_sessionId: string) => requestOf(this.session))

  uploadChunk = vi.fn((_sessionId: string, index: number, bytes: ArrayBuffer, chunkSha256: string) => {
    const failure = this.uploadFailures.shift()
    if (failure)
      return Object.assign(Promise.reject(failure), { abort: vi.fn() })
    this.uploaded.push({ index, bytes, sha256: chunkSha256 })
    this.session = {
      ...this.session,
      received_chunks: [...new Set([...this.session.received_chunks, index])].sort(),
    }
    return requestOf(this.session)
  })

  complete = vi.fn((_sessionId: string) => {
    const failure = this.completeFailures.shift()
    if (failure)
      return Object.assign(Promise.reject(failure), { abort: vi.fn() })
    this.session = {
      ...this.session,
      status: 'done',
      legal_hold_status: 'none',
    }
    return requestOf(this.session)
  })
}

class MemoryStorage implements EvidenceSessionStorage {
  values = new Map<string, unknown>()

  get<T>(key: string): T | undefined {
    return this.values.get(key) as T | undefined
  }

  set(key: string, value: unknown): void {
    this.values.set(key, value)
  }

  remove(key: string): void {
    this.values.delete(key)
  }
}

function fixture() {
  const bytes = Uint8Array.from({ length: 10 }, (_, index) => index + 1)
  const reader = {
    read: vi.fn(async (_filePath: string, position: number, length: number) => {
      const chunk = bytes.slice(position, position + length)
      return chunk.buffer as ArrayBuffer
    }),
  }
  const api = new FakeEvidenceApi()
  const storage = new MemoryStorage()
  const sleep = vi.fn(() => Promise.resolve())
  const dependencies: EvidenceUploadDependencies = {
    api,
    reader,
    storage,
    sleep,
    chunkSize: 4,
    retryDelayMs: 1,
    pollIntervalMs: 1,
    pollTimeoutMs: 10,
  }
  return {
    bytes,
    api,
    reader,
    storage,
    sleep,
    dependencies,
    options: { projectId: 1, filePath: 'wxfile://tmp/photo.JPG', fileSize: bytes.length },
  }
}

function persistSession(
  storage: MemoryStorage,
  options: { projectId: number, filePath: string, fileSize: number },
  fileSha: string,
  filePath = options.filePath,
): string {
  const key = getEvidenceSessionStorageKey(options.projectId, fileSha)
  storage.set(key, {
    sessionId: 'saved-session',
    projectId: options.projectId,
    fileSha,
    filePath,
    fileSize: options.fileSize,
    fileName: 'photo.JPG',
    contentType: 'image/jpeg',
  })
  return key
}

describe('evidenceUpload', () => {
  it('streams whole-file SHA256 and uploads exact chunk boundaries and final chunk', async () => {
    const { bytes, api, reader, storage, dependencies, options } = fixture()
    const progress: Array<{ received: number, total: number, percent: number }> = []

    const result = await uploadEvidenceFile({
      ...options,
      onProgress: value => progress.push(value),
    }, dependencies)

    expect(api.initParams).toEqual([{
      project_id: 1,
      filename: 'photo.JPG',
      file_size: 10,
      sha256: digest(bytes),
      content_type: 'image/jpeg',
    }])
    expect(reader.read.mock.calls.map(([, , length]) => length)).toEqual([4, 4, 2, 4, 4, 2])
    expect(api.uploaded.map(chunk => chunk.index)).toEqual([0, 1, 2])
    expect(api.uploaded.map(chunk => chunk.bytes.byteLength)).toEqual([4, 4, 2])
    expect(api.uploaded.map(chunk => chunk.sha256)).toEqual([
      digest(bytes.slice(0, 4)),
      digest(bytes.slice(4, 8)),
      digest(bytes.slice(8, 10)),
    ])
    expect(progress.at(-1)).toEqual({ received: 3, total: 3, percent: 100 })
    expect(result).toEqual({
      sessionId: 'session-1',
      legalHoldStatus: 'none',
    })
    expect(storage.values.size).toBe(0)
  })

  it('hashes WeChat ArrayBuffer values whose constructor differs from the global constructor', async () => {
    const { bytes, api, reader, dependencies, options } = fixture()
    reader.read.mockImplementation(async (_filePath, position, length) => {
      const chunk = bytes.slice(position, position + length)
      Object.defineProperty(chunk.buffer, 'constructor', { value: class WeChatArrayBuffer {} })
      return chunk.buffer as ArrayBuffer
    })

    await uploadEvidenceFile(options, dependencies)

    expect(api.initParams[0].sha256).toBe(digest(bytes))
    expect(api.uploaded.map(chunk => chunk.sha256)).toEqual([
      digest(bytes.slice(0, 4)),
      digest(bytes.slice(4, 8)),
      digest(bytes.slice(8, 10)),
    ])
  })

  it('resumes from server received_chunks and skips already confirmed chunks', async () => {
    const { bytes, api, reader, storage, dependencies, options } = fixture()
    const fileSha = digest(bytes)
    persistSession(storage, options, fileSha)
    api.session = sessionOf({ session_id: 'saved-session', received_chunks: [0, 2] })

    await uploadEvidenceFile(options, dependencies)

    expect(api.init).not.toHaveBeenCalled()
    expect(api.get).toHaveBeenCalledWith('saved-session')
    expect(api.uploaded.map(chunk => chunk.index)).toEqual([1])
    expect(reader.read.mock.calls.map(([, position]) => position)).toEqual([0, 4, 8, 4])
  })

  it('rejects a different contentType instead of continuing the persisted session', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    const key = persistSession(storage, options, digest(bytes), 'wxfile://tmp/replacement.JPG')
    const saved = storage.get<Record<string, unknown>>(key)!
    storage.set(key, { ...saved, contentType: 'video/mp4' })

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('不能换文件继续同一会话')
    expect(api.get).not.toHaveBeenCalled()
    expect(api.init).not.toHaveBeenCalled()
    expect(storage.values.has(key)).toBe(true)
  })

  it('clears an expired server session and initializes a fresh one', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    persistSession(storage, options, digest(bytes))
    api.session = sessionOf({ session_id: 'saved-session', status: 'expired' })
    api.get.mockImplementationOnce(() => requestOf(api.session))

    await uploadEvidenceFile(options, dependencies)

    expect(api.init).toHaveBeenCalledTimes(1)
    expect(api.complete).toHaveBeenCalledWith('session-1')
  })

  it('reports an unavailable local file before creating a server session', async () => {
    const { api, reader, dependencies, options } = fixture()
    reader.read.mockRejectedValue(new Error('ENOENT'))

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('本地证据文件不可用或读取失败')
    expect(api.init).not.toHaveBeenCalled()
  })

  it('retries network errors and 5xx with exponential backoff', async () => {
    const { api, sleep, dependencies, options } = fixture()
    api.uploadFailures = [
      new Error('offline'),
      Object.assign(new Error('server unavailable'), { statusCode: 503 }),
    ]

    await uploadEvidenceFile(options, dependencies)

    expect(api.uploadChunk).toHaveBeenCalledTimes(5)
    expect(api.uploaded[0].index).toBe(0)
    expect(sleep).toHaveBeenCalledWith(1)
    expect(sleep).toHaveBeenCalledWith(2)
  })

  it('uses the architecture default 1s, 2s, and 4s retry backoff', async () => {
    const { api, sleep, dependencies, options } = fixture()
    delete dependencies.retryDelayMs
    api.uploadFailures = [new Error('offline-1'), new Error('offline-2'), new Error('offline-3')]

    await uploadEvidenceFile(options, dependencies)

    expect(sleep.mock.calls).toEqual([[1_000], [2_000], [4_000]])
  })

  it('does not blindly retry a 4xx response', async () => {
    const { api, sleep, storage, dependencies, options } = fixture()
    api.uploadFailures = [Object.assign(new Error('bad request'), { statusCode: 400 })]

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('bad request')
    expect(api.uploadChunk).toHaveBeenCalledTimes(1)
    expect(sleep).not.toHaveBeenCalled()
    expect(storage.values.size).toBe(1)
  })

  it('refreshes server state after a chunk conflict before deciding to resend', async () => {
    const { api, dependencies, options } = fixture()
    api.uploadFailures = [Object.assign(new Error('conflict'), { statusCode: 409 })]

    await uploadEvidenceFile(options, dependencies)

    expect(api.get).toHaveBeenCalledTimes(1)
    expect(api.uploadChunk).toHaveBeenCalledTimes(4)
    expect(api.uploaded.map(chunk => chunk.index)).toEqual([0, 1, 2])
  })

  it('cancels the active request, rejects as cancelled, and preserves the session', async () => {
    const { api, storage, dependencies, options } = fixture()
    let rejectPending: (reason?: unknown) => void = () => {}
    const pending = new Promise<EvidenceMultipartSession>((_resolve, reject) => {
      rejectPending = reject
    })
    const abort = vi.fn(() => {
      rejectPending(new Error('request aborted'))
      return Promise.resolve()
    })
    api.uploadChunk.mockImplementationOnce(() => Object.assign(pending, { abort }))
    const task = uploadEvidenceFile(options, dependencies)
    await vi.waitFor(() => expect(api.uploadChunk).toHaveBeenCalledTimes(1))

    const rejection = expect(task).rejects.toMatchObject({ name: 'AbortError' })
    await task.cancel()
    await rejection

    expect(abort).toHaveBeenCalledTimes(1)
    expect(api.complete).not.toHaveBeenCalled()
    expect(storage.values.size).toBe(1)
  })

  it('polls remote_uploading until done, returns session and legal hold status, and clears storage', async () => {
    const { api, storage, dependencies, options } = fixture()
    api.complete.mockImplementationOnce(() => {
      api.session = { ...api.session, status: 'remote_uploading' }
      return requestOf(api.session)
    })
    api.get
      .mockImplementationOnce(() => requestOf({ ...api.session, status: 'remote_uploading' }))
      .mockImplementationOnce(() => requestOf({
        ...api.session,
        status: 'done',
        legal_hold_status: 'active',
      }))

    const result = await uploadEvidenceFile(options, dependencies)

    expect(api.get).toHaveBeenCalledTimes(2)
    expect(result).toEqual({
      sessionId: 'session-1',
      legalHoldStatus: 'active',
    })
    expect(storage.values.size).toBe(0)
  })

  it('refreshes with GET after initial complete times out, then polls remote_uploading to done', async () => {
    const { api, storage, dependencies, options } = fixture()
    api.completeFailures = [new Error('request timeout')]
    api.get
      .mockImplementationOnce(() => requestOf({ ...api.session, status: 'remote_uploading' }))
      .mockImplementationOnce(() => requestOf({
        ...api.session,
        status: 'done',
        legal_hold_status: 'none',
      }))

    const result = await uploadEvidenceFile(options, dependencies)

    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.get).toHaveBeenCalledTimes(2)
    expect(api.get).toHaveBeenNthCalledWith(1, 'session-1')
    expect(result).toEqual({
      sessionId: 'session-1',
      legalHoldStatus: 'none',
    })
    expect(storage.values.size).toBe(0)
  })

  it('refreshes with GET after a 409 complete conflict, then polls remote_uploading to done', async () => {
    const { api, storage, dependencies, options } = fixture()
    api.completeFailures = [Object.assign(new Error('complete conflict'), { statusCode: 409 })]
    api.get
      .mockImplementationOnce(() => requestOf({ ...api.session, status: 'remote_uploading' }))
      .mockImplementationOnce(() => requestOf({
        ...api.session,
        status: 'done',
        legal_hold_status: 'active',
      }))

    const result = await uploadEvidenceFile(options, dependencies)

    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.get).toHaveBeenCalledTimes(2)
    expect(result).toEqual({
      sessionId: 'session-1',
      legalHoldStatus: 'active',
    })
    expect(storage.values.size).toBe(0)
  })

  it('keeps the session and throws a recoverable error when GET reports failed after complete times out', async () => {
    const { api, storage, dependencies, options } = fixture()
    api.completeFailures = [new Error('request timeout')]
    api.get.mockImplementationOnce(() => requestOf({
      ...api.session,
      status: 'failed',
      error_message: 'upstream ROS failed',
    }))

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('upstream ROS failed')
    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.get).toHaveBeenCalledTimes(1)
    expect(storage.values.size).toBe(1)
  })

  it('fails directly without GET or replay when complete returns a non-409 4xx', async () => {
    const { api, storage, dependencies, options } = fixture()
    api.completeFailures = [Object.assign(new Error('bad complete'), { statusCode: 400 })]

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('bad complete')
    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.get).not.toHaveBeenCalled()
    expect(storage.values.size).toBe(1)
  })

  it('resumes a failed remote session by retrying complete without reuploading chunks', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    persistSession(storage, options, digest(bytes))
    api.session = sessionOf({
      session_id: 'saved-session',
      status: 'failed',
      received_chunks: [0, 1, 2],
      error_message: 'temporary ROS failure',
    })

    await uploadEvidenceFile(options, dependencies)

    expect(api.uploadChunk).not.toHaveBeenCalled()
    expect(api.complete).toHaveBeenCalledWith('saved-session')
  })

  it('triggers lease recovery once after remote_uploading polling times out', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    persistSession(storage, options, digest(bytes))
    api.session = sessionOf({ session_id: 'saved-session', status: 'remote_uploading', received_chunks: [0, 1, 2] })

    const result = await uploadEvidenceFile(options, { ...dependencies, pollTimeoutMs: 0 })

    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.uploadChunk).not.toHaveBeenCalled()
    expect(result.sessionId).toBe('saved-session')
  })

  it('treats a 409 recovery response as still processing without retry loops', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    persistSession(storage, options, digest(bytes))
    api.session = sessionOf({ session_id: 'saved-session', status: 'remote_uploading', received_chunks: [0, 1, 2] })
    api.complete = vi.fn(() => Object.assign(Promise.reject(Object.assign(new Error('conflict'), { statusCode: 409 })), { abort: vi.fn() }))

    await expect(uploadEvidenceFile(options, { ...dependencies, pollTimeoutMs: 0 })).rejects.toThrow('远端仍在处理')

    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.get).toHaveBeenCalledTimes(2)
    expect(api.uploadChunk).not.toHaveBeenCalled()
    expect(storage.get(getEvidenceSessionStorageKey(options.projectId, digest(bytes)))).toBeDefined()
  })

  it('refreshes with GET when lease recovery complete times out instead of replaying complete', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    persistSession(storage, options, digest(bytes))
    api.session = sessionOf({ session_id: 'saved-session', status: 'remote_uploading', received_chunks: [0, 1, 2] })
    api.complete = vi.fn(() => Object.assign(Promise.reject(new Error('request timeout')), { abort: vi.fn() }))

    await expect(uploadEvidenceFile(options, { ...dependencies, pollTimeoutMs: 0 })).rejects.toThrow('远端仍在处理')

    expect(api.complete).toHaveBeenCalledTimes(1)
    expect(api.get).toHaveBeenCalledTimes(2)
    expect(api.get).toHaveBeenLastCalledWith('saved-session')
    expect(api.uploadChunk).not.toHaveBeenCalled()
    expect(storage.get(getEvidenceSessionStorageKey(options.projectId, digest(bytes)))).toBeDefined()
  })

  it('keeps recoverable state when remote completion fails', async () => {
    const { api, storage, dependencies, options } = fixture()
    api.complete.mockImplementationOnce(() => requestOf({
      ...api.session,
      status: 'failed',
      error_message: 'ROS multipart failed',
    }))

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('ROS multipart failed')
    expect(storage.values.size).toBe(1)
  })

  it('resumes seamlessly when file moves from temp dir into offline sandbox with identical identity', async () => {
    const { bytes, api, storage, dependencies, options } = fixture()
    const fileSha = digest(bytes)
    const oldTempPath = 'wxfile://tmp/photo.JPG'
    const sandboxPath = 'wxfile://usr/offline/photo-saved.JPG'
    persistSession(storage, { ...options, filePath: oldTempPath }, fileSha, oldTempPath)
    api.session = sessionOf({
      session_id: 'saved-session',
      status: 'uploading',
      received_chunks: [0],
    })

    const result = await uploadEvidenceFile({ ...options, filePath: sandboxPath }, dependencies)

    expect(result.sessionId).toBe('saved-session')
    expect(api.init).not.toHaveBeenCalled()
    expect(api.get).toHaveBeenCalledWith('saved-session')
    expect(api.uploaded.map(u => u.index)).toEqual([1, 2])
  })

  it('rejects resume when fileSize differs even if storageKey collides', async () => {
    const { bytes, storage, dependencies, options } = fixture()
    const fileSha = digest(bytes)
    persistSession(storage, { ...options, fileSize: bytes.length + 1 }, fileSha)

    await expect(uploadEvidenceFile(options, dependencies)).rejects.toThrow('本地证据会话与当前文件不匹配')
  })

  it('derives safe names and supported MIME types, rejecting other extensions', () => {
    expect(getEvidenceFileMetadata('wxfile://tmp/a b.jpeg')).toEqual({
      fileName: 'a_b.jpeg',
      contentType: 'image/jpeg',
    })
    expect(getEvidenceFileMetadata('wxfile://tmp/video.mp4').contentType).toBe('video/mp4')
    expect(getEvidenceFileMetadata('wxfile://tmp/document.pdf').contentType).toBe('application/pdf')
    expect(() => getEvidenceFileMetadata('wxfile://tmp/notes.txt')).toThrow('不支持的证据文件类型')
  })
})
