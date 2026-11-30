import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope } from 'vue'

import { template } from '@/__tests__/fixtures/templates'
import { useTemplatesQuery } from '@/composables/useTemplatesQuery'
import { createQueryClient } from '@/queryClient'

const id = '7fc19571-3276-49e3-9ef0-4ccb7cd1d599'

const files = [new File(['a'], 'a.csv'), new File(['b'], 'b.parquet')]

const accepted = () =>
  Response.json({
    id,
    name: 'Demo',
    status: 'uploading',
    file_count: 2,
    expires_in: 3600,
    uploads: [
      { filename: 'b.parquet', url: 'https://storage.test/b' },
      { filename: 'a.csv', url: 'https://storage.test/a' },
    ],
  })

describe('template uploads', () => {
  let scope: ReturnType<typeof effectScope>

  let request: ReturnType<typeof vi.fn<typeof fetch>>

  let query: ReturnType<typeof useTemplatesQuery>

  beforeEach(() => {
    vi.useFakeTimers()
    request = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(accepted())
      .mockResolvedValueOnce(new Response())
      .mockResolvedValueOnce(new Response())
    vi.stubGlobal('fetch', request)
    scope = effectScope()

    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })
    query = app.runWithContext(() => scope.run(() => useTemplatesQuery())!)
  })

  afterEach(() => {
    scope.stop()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('should upload each file to its matching URL and poll until analysis completes', async () => {
    request
      .mockResolvedValueOnce(Response.json({ id, status: 'queued' }))
      .mockResolvedValueOnce(Response.json({ id, status: 'analyzing' }))
      .mockResolvedValueOnce(Response.json({ id, status: 'succeeded' }))
    const submitting = query.createTemplate({ name: ' Demo ', files })
    await query.createTemplate({ name: 'Duplicate', files })
    await submitting

    expect(JSON.parse(request.mock.calls[0]![1]!.body as string)).toEqual({
      name: 'Demo',
      filenames: ['a.csv', 'b.parquet'],
    })
    expect(request).toHaveBeenNthCalledWith(
      2,
      'https://storage.test/a',
      expect.objectContaining({ method: 'PUT', body: files[0], credentials: 'omit' }),
    )
    expect(request).toHaveBeenNthCalledWith(
      3,
      'https://storage.test/b',
      expect.objectContaining({ method: 'PUT', body: files[1] }),
    )
    for (const status of ['queued', 'analyzing', 'succeeded']) {
      await vi.advanceTimersByTimeAsync(10_000)
      expect(query.templateStatus.value).toBe(status)
      expect(query.isTemplateError.value).toBe(false)
    }
    expect(query.isTemplateBusy.value).toBe(false)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(request).toHaveBeenCalledTimes(6)
  })

  it('should recover from a temporary status error', async () => {
    request
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json({ id, status: 'queued' }))
    await query.createTemplate({ name: 'Demo', files })
    await vi.advanceTimersByTimeAsync(10_000)
    expect(query.templateStatus.value).toBe('statusUnavailable')
    expect(query.isTemplateError.value).toBe(true)
    expect(query.isTemplateBusy.value).toBe(true)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(query.templateStatus.value).toBe('queued')
    expect(query.isTemplateError.value).toBe(false)
  })

  it.each([
    ['failed', () => Response.json({ id, status: 'failed', failure_reason: 'Invalid column' })],
    ['notFound', () => new Response(null, { status: 404 })],
  ])('should stop polling when analysis is %s', async (status, response) => {
    request.mockResolvedValueOnce(response())
    await query.createTemplate({ name: 'Demo', files })
    await vi.advanceTimersByTimeAsync(30_000)
    expect(query.templateStatus.value).toBe(status)
    expect(query.isTemplateError.value).toBe(true)
    expect(query.isTemplateBusy.value).toBe(false)
    expect(request).toHaveBeenCalledTimes(4)
    expect(query.templateFailureReason.value).toBe(status === 'failed' ? 'Invalid column' : '')
  })

  it.each(['create', 'upload'])(
    'should allow resubmission after a %s failure without polling',
    async (stage) => {
      request
        .mockReset()
        .mockResolvedValueOnce(
          stage === 'create' ? new Response(null, { status: 503 }) : accepted(),
        )
      if (stage === 'upload') request.mockResolvedValueOnce(new Response(null, { status: 403 }))
      await query.createTemplate({ name: 'Demo', files })
      expect(query.templateStatus.value).toBe(stage === 'create' ? 'submitFailed' : 'uploadFailed')
      expect(query.isTemplateError.value).toBe(true)
      expect(query.isTemplateBusy.value).toBe(false)
      const count = request.mock.calls.length
      await vi.advanceTimersByTimeAsync(30_000)
      expect(request).toHaveBeenCalledTimes(count)
      request
        .mockResolvedValueOnce(accepted())
        .mockResolvedValueOnce(new Response())
        .mockResolvedValueOnce(new Response())
      await query.createTemplate({ name: 'Demo', files })
      expect(query.templateStatus.value).toBe('uploading')
      expect(query.isTemplateError.value).toBe(false)
    },
  )

  it('should abort an active status request when disposed', async () => {
    request.mockImplementationOnce(() => new Promise(() => {}))
    await query.createTemplate({ name: 'Demo', files })
    await vi.advanceTimersByTimeAsync(10_000)

    const signal = request.mock.calls[3]![1]!.signal

    scope.stop()
    expect(signal?.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(request).toHaveBeenCalledTimes(4)
  })

  it('should abort an active upload and stop polling when disposed', async () => {
    request
      .mockReset()
      .mockResolvedValueOnce(accepted())
      .mockImplementationOnce(() => new Promise(() => {}))
    void query.createTemplate({ name: 'Demo', files })
    await flushPromises()
    const signal = request.mock.calls[1]![1]!.signal
    scope.stop()
    expect(signal?.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(request).toHaveBeenCalledTimes(2)
  })
  it('should refresh the ready template list only after analysis succeeds', async () => {
    scope.stop()
    scope = effectScope()
    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })
    const list = app.runWithContext(() => scope.run(() => useTemplatesQuery(true))!)
    const upload = app.runWithContext(() => scope.run(() => useTemplatesQuery())!)
    let ready = false
    let status = 'analyzing'
    request.mockReset().mockImplementation(async (url, init) => {
      if (init?.method === 'PUT') return new Response()
      if (init?.method === 'POST') return accepted()
      if (String(url).includes('?status=succeeded')) return Response.json(ready ? [template] : [])

      return Response.json({ id, status })
    })
    await flushPromises()
    expect(list.templates.value).toEqual([])
    await upload.createTemplate({ name: 'Demo', files })
    await vi.advanceTimersByTimeAsync(10_000)
    expect(list.templates.value).toEqual([])
    expect(
      request.mock.calls.filter(([url]) => String(url).includes('?status=succeeded')),
    ).toHaveLength(1)
    ready = true
    status = 'succeeded'
    await vi.advanceTimersByTimeAsync(10_000)
    expect(list.templates.value[0]?.name).toBe(template.name)
    expect(
      request.mock.calls.filter(([url]) => String(url).includes('?status=succeeded')),
    ).toHaveLength(2)
  })
})
