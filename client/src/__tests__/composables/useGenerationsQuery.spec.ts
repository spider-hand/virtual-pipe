import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope } from 'vue'

import { useGenerationsQuery } from '@/composables/useGenerationsQuery'
import { createQueryClient } from '@/queryClient'

const id = '7fc19571-3276-49e3-9ef0-4ccb7cd1d599'

const input = { name: '生成データ', templateId: 'template', districtId: '01101' }

const accepted = () => Response.json({ id, status: 'queued' })

describe('dataset generation', () => {
  let scope: ReturnType<typeof effectScope>

  let request: ReturnType<typeof vi.fn<typeof fetch>>

  let query: ReturnType<typeof useGenerationsQuery>

  beforeEach(() => {
    vi.useFakeTimers()
    request = vi.fn<typeof fetch>().mockResolvedValueOnce(accepted())
    vi.stubGlobal('fetch', request)
    scope = effectScope()

    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })
    query = app.runWithContext(() => scope.run(() => useGenerationsQuery())!)
  })

  afterEach(() => {
    scope.stop()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it.each([
    [
      { name: '生成データ', templateId: 'template', districtId: '01101' },
      { name: '生成データ', template_id: 'template', district_id: '01101' },
    ],
    [
      { name: '生成データ', templateId: 'template', prefectureId: '01' },
      { name: '生成データ', template_id: 'template', prefecture_id: '01' },
    ],
  ])('should submit the selected template and area: %j', async (input, payload) => {
    await query.createGeneration(input)

    expect(request).toHaveBeenCalledTimes(1)
    expect(request).toHaveBeenCalledWith(
      '/api/generations/',
      expect.objectContaining({ method: 'POST' }),
    )
    expect(JSON.parse(request.mock.calls[0]![1]!.body as string)).toEqual(payload)
    expect(query.generationStatus.value).toBe('queued')
  })

  it('should poll every ten seconds until generation succeeds and prevent duplicate submissions', async () => {
    request
      .mockResolvedValueOnce(Response.json({ id, status: 'queued' }))
      .mockResolvedValueOnce(Response.json({ id, status: 'generating' }))
      .mockResolvedValueOnce(Response.json({ id, status: 'succeeded' }))
    const submitting = query.createGeneration(input)
    await query.createGeneration(input)
    await submitting
    await query.createGeneration(input)
    expect(request).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(9_999)
    expect(request).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(query.generationStatus.value).toBe('queued')
    for (const status of ['generating', 'succeeded']) {
      await vi.advanceTimersByTimeAsync(10_000)
      expect(query.generationStatus.value).toBe(status)
    }
    expect(request).toHaveBeenLastCalledWith(
      `/api/generations/${id}/`,
      expect.objectContaining({ method: 'GET', cache: 'no-store' }),
    )
    expect(query.isGenerationBusy.value).toBe(false)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(request).toHaveBeenCalledTimes(4)
  })

  it('should recover from a temporary status error without allowing another submission', async () => {
    request
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json({ id, status: 'generating' }))
    await query.createGeneration(input)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(query.generationStatus.value).toBe('statusUnavailable')
    expect(query.isGenerationBusy.value).toBe(true)
    await query.createGeneration(input)
    expect(request).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(query.generationStatus.value).toBe('generating')
  })

  it.each([
    ['failed', () => Response.json({ id, status: 'failed', failure_reason: 'Queue unavailable' })],
    ['notFound', () => new Response(null, { status: 404 })],
    ['succeeded', () => Response.json({ id, status: 'succeeded' })],
  ])(
    'should stop polling and allow a new generation when the previous one is %s',
    async (status, response) => {
      request.mockResolvedValueOnce(response())
      await query.createGeneration(input)
      await vi.advanceTimersByTimeAsync(30_000)
      expect(query.generationStatus.value).toBe(status)
      expect(query.isGenerationBusy.value).toBe(false)
      expect(query.generationFailureReason.value).toBe(
        status === 'failed' ? 'Queue unavailable' : '',
      )
      expect(request).toHaveBeenCalledTimes(2)
      request.mockResolvedValueOnce(accepted())
      await query.createGeneration(input)
      expect(query.generationStatus.value).toBe('queued')
    },
  )

  it('should allow resubmission after a failed creation without polling', async () => {
    request.mockReset().mockResolvedValueOnce(new Response(null, { status: 503 }))
    await query.createGeneration(input)
    expect(query.generationStatus.value).toBe('submitFailed')
    expect(query.isGenerationBusy.value).toBe(false)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(request).toHaveBeenCalledTimes(1)
    request.mockResolvedValueOnce(accepted())
    await query.createGeneration(input)
    expect(query.generationStatus.value).toBe('queued')
  })

  it.each(['creation', 'status'])(
    'should abort an active %s request and stop polling when disposed',
    async (stage) => {
      if (stage === 'creation') request.mockReset()
      request.mockImplementationOnce(() => new Promise(() => {}))
      void query.createGeneration(input)
      await flushPromises()
      if (stage === 'status') await vi.advanceTimersByTimeAsync(10_000)
      const count = request.mock.calls.length
      const signal = request.mock.calls[count - 1]![1]!.signal
      scope.stop()
      expect(signal?.aborted).toBe(true)
      await vi.advanceTimersByTimeAsync(30_000)
      expect(request).toHaveBeenCalledTimes(count)
    },
  )
})
