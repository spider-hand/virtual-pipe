import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope, ref } from 'vue'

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
    expect(query.isGenerationError.value).toBe(false)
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
    expect(query.isGenerationError.value).toBe(false)
    for (const status of ['generating', 'succeeded']) {
      await vi.advanceTimersByTimeAsync(10_000)
      expect(query.generationStatus.value).toBe(status)
      expect(query.isGenerationError.value).toBe(false)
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
    expect(query.isGenerationError.value).toBe(true)
    expect(query.isGenerationBusy.value).toBe(true)
    await query.createGeneration(input)
    expect(request).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(query.generationStatus.value).toBe('generating')
    expect(query.isGenerationError.value).toBe(false)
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
      expect(query.isGenerationError.value).toBe(status !== 'succeeded')
      expect(query.isGenerationBusy.value).toBe(false)
      expect(query.generationFailureReason.value).toBe(
        status === 'failed' ? 'Queue unavailable' : '',
      )
      expect(request).toHaveBeenCalledTimes(2)
      request.mockResolvedValueOnce(accepted())
      await query.createGeneration(input)
      expect(query.generationStatus.value).toBe('queued')
      expect(query.isGenerationError.value).toBe(false)
    },
  )

  it('should allow resubmission after a failed creation without polling', async () => {
    request.mockReset().mockResolvedValueOnce(new Response(null, { status: 503 }))
    await query.createGeneration(input)
    expect(query.generationStatus.value).toBe('submitFailed')
    expect(query.isGenerationError.value).toBe(true)
    expect(query.isGenerationBusy.value).toBe(false)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(request).toHaveBeenCalledTimes(1)
    request.mockResolvedValueOnce(accepted())
    await query.createGeneration(input)
    expect(query.generationStatus.value).toBe('queued')
    expect(query.isGenerationError.value).toBe(false)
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

const generationId = '7fc19571-3276-49e3-9ef0-4ccb7cd1d599'

describe('generation export', () => {
  let scope: ReturnType<typeof effectScope>

  let query: ReturnType<typeof useGenerationsQuery>

  let request: ReturnType<typeof vi.fn<typeof fetch>>

  const createObjectURL = vi.fn<() => string>(() => 'blob:export')
  const revokeObjectURL = vi.fn<(url: string) => void>()

  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal(
      'URL',
      class extends URL {
        static createObjectURL = createObjectURL
        static revokeObjectURL = revokeObjectURL
      },
    )
    request = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', request)
    scope = effectScope()

    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })

    query = app.runWithContext(() => scope.run(() => useGenerationsQuery())!)
  })

  afterEach(() => {
    scope.stop()
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    vi.clearAllMocks()
  })

  it('should download the requested generation once and release the download URL', async () => {
    let resolve!: (response: Response) => void

    request.mockImplementation(
      () =>
        new Promise((accept) => {
          resolve = accept
        }),
    )

    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
      expect(this.download).toBe('生成データ.zip')
      expect(this.href).toBe('blob:export')
      expect(this.isConnected).toBe(true)
    })

    const exporting = query.exportGeneration(generationId, '生成データ')

    await flushPromises()
    expect(query.isGenerationExportPending.value).toBe(true)
    await query.exportGeneration('another-generation', 'Other')
    expect(request).toHaveBeenCalledTimes(1)
    resolve(new Response(new Blob(['zip content'], { type: 'application/zip' })))
    await exporting
    expect(request).toHaveBeenCalledWith(
      `/api/generations/${generationId}/export/`,
      expect.objectContaining({ method: 'GET', cache: 'no-store' }),
    )
    expect(click).toHaveBeenCalledOnce()
    expect(document.querySelector('a[download]')).toBeNull()
    expect(query.isGenerationExportPending.value).toBe(false)
    expect(revokeObjectURL).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1000)
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:export')
  })

  it.each([404, 409, 422, 500])(
    'should expose an export error and allow retry after HTTP %i',
    async (status) => {
      request.mockResolvedValueOnce(
        Response.json({ detail: 'Cannot export roads.csv: shape.' }, { status }),
      )
      request.mockResolvedValueOnce(new Response(new Blob(['zip'])))
      vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

      await query.exportGeneration(generationId, '生成データ')

      expect(query.isGenerationExportError.value).toBe(true)
      expect(query.generationExportError.value?.message).toBe('Cannot export roads.csv: shape.')
      expect(createObjectURL).not.toHaveBeenCalled()
      await query.exportGeneration(generationId, '生成データ')
      expect(query.isGenerationExportError.value).toBe(false)
      expect(request).toHaveBeenCalledTimes(2)
      await vi.advanceTimersByTimeAsync(1000)
    },
  )

  it('should abort the request when the view closes without starting a download', async () => {
    let resolve!: (response: Response) => void

    request.mockImplementation(
      () =>
        new Promise((accept) => {
          resolve = accept
        }),
    )

    const exporting = query.exportGeneration(generationId, '生成データ')

    await flushPromises()
    scope.stop()
    expect((request.mock.calls[0]![1]!.signal as AbortSignal).aborted).toBe(true)
    resolve(new Response(new Blob(['zip'])))
    await exporting
    expect(createObjectURL).not.toHaveBeenCalled()
  })
})

describe('generation list', () => {
  let scope: ReturnType<typeof effectScope>

  afterEach(() => {
    scope.stop()
    vi.unstubAllGlobals()
  })

  it('should expose a failed dataset list and replace it after retry succeeds', async () => {
    // Prepare a failed list request followed by an available dataset.
    const datasets = [
      {
        id,
        name: 'Dataset',
        created_at: '2026-11-30T12:00:00Z',
        district_id: '13101',
        prefecture_id: '',
        area: null,
        files: ['pipes.csv'],
      },
    ]
    const request = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json(datasets))
    vi.stubGlobal('fetch', request)
    scope = effectScope()
    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })
    const query = app.runWithContext(() => scope.run(() => useGenerationsQuery({ active: true }))!)

    // Allow the initial list request to fail.
    await flushPromises()

    // Verify that the list failure is exposed without an available dataset.
    expect(query.isGenerationsError.value).toBe(true)
    expect(query.generations.value).toEqual([])

    // Retry the dataset list request.
    await query.loadGenerations()
    await flushPromises()

    // Verify that the recovered list is available and its error is cleared.
    expect(query.isGenerationsError.value).toBe(false)
    expect(query.generations.value.map(({ id, name }) => ({ id, name }))).toEqual([
      { id, name: 'Dataset' },
    ])
  })
})

describe('generation preview', () => {
  let scope: ReturnType<typeof effectScope>

  let query: ReturnType<typeof useGenerationsQuery>

  const generationId = ref('')

  const active = ref(false)

  let request: ReturnType<typeof vi.fn<typeof fetch>>

  const sample = (value: string) => ({
    files: [
      { filename: 'pipes.csv', columns: [{ name: 'id', value_type: 'string' }], rows: [[value]] },
      {
        filename: 'details.csv',
        columns: [{ name: 'note', value_type: 'string' }],
        rows: [[null], ['']],
      },
    ],
  })

  beforeEach(() => {
    generationId.value = ''
    active.value = false
    request = vi.fn<typeof fetch>().mockResolvedValue(Response.json(sample('001')))
    vi.stubGlobal('fetch', request)
    scope = effectScope()
    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })
    query = app.runWithContext(() =>
      scope.run(() => useGenerationsQuery({ preview: { generationId, active } }))!,
    )
  })

  afterEach(() => {
    scope.stop()
    vi.unstubAllGlobals()
  })

  it('should fetch every output sample only when its dataset preview becomes active', async () => {
    // Select a dataset while preview tools are inactive.
    generationId.value = id
    await flushPromises()

    // Verify that inactive tools do not request preview or list data.
    expect(request).not.toHaveBeenCalled()

    // Activate the selected dataset preview.
    active.value = true
    await flushPromises()

    // Verify that one preview request returns all files, typed columns, null, and empty text without loading the list.
    expect(request).toHaveBeenCalledExactlyOnceWith(
      `/api/generations/${id}/preview/`,
      expect.objectContaining({ method: 'GET', cache: 'no-store' }),
    )
    expect(query.generationPreview.value).toEqual({
      files: [
        { filename: 'pipes.csv', columns: [{ name: 'id', valueType: 'string' }], rows: [['001']] },
        {
          filename: 'details.csv',
          columns: [{ name: 'note', valueType: 'string' }],
          rows: [[null], ['']],
        },
      ],
    })
  })

  it('should avoid requesting a preview when no dataset is selected', async () => {
    // Activate preview tools without selecting a dataset.
    active.value = true
    await flushPromises()

    // Verify that no request is sent for a missing dataset ID.
    expect(request).not.toHaveBeenCalled()
    expect(query.generationPreview.value).toBeUndefined()
  })

  it('should reuse completed samples when revisiting datasets or reopening preview tools', async () => {
    // Load the first dataset sample.
    request.mockImplementation(async (url) =>
      Response.json(sample(String(url).includes('/second/') ? 'Second' : 'First')),
    )
    generationId.value = 'first'
    active.value = true
    await flushPromises()

    // Visit another dataset and return to the first one after reopening preview tools.
    generationId.value = 'second'
    await flushPromises()
    generationId.value = 'first'
    active.value = false
    await flushPromises()
    active.value = true
    await flushPromises()

    // Verify that each dataset was requested only once and the first sample was restored.
    expect(request).toHaveBeenCalledTimes(2)
    expect(query.generationPreview.value?.files[0]?.rows).toEqual([['First']])
  })

  it('should keep an earlier response from replacing the selected dataset sample', async () => {
    // Hold the first dataset request pending while another dataset sample is available.
    let resolve!: (response: Response) => void
    request.mockImplementation(async (url) =>
      String(url).includes('/first/')
        ? new Promise((accept) => {
            resolve = accept
          })
        : Response.json(sample('Second')),
    )
    generationId.value = 'first'
    active.value = true
    await flushPromises()

    // Select another dataset and then complete the older response.
    generationId.value = 'second'
    await flushPromises()
    resolve(Response.json(sample('First')))
    await flushPromises()

    // Verify that the selected dataset sample is retained.
    expect(query.generationPreview.value?.files[0]?.rows).toEqual([['Second']])
  })

  it.each([404, 422, 503])(
    'should expose preview failure and allow retry after HTTP %i',
    async (status) => {
      // Request a dataset sample that initially fails.
      request
        .mockResolvedValueOnce(new Response(null, { status }))
        .mockResolvedValueOnce(Response.json(sample('Recovered')))
      generationId.value = id
      active.value = true
      await flushPromises()

      // Verify that the preview error is exposed without sample data.
      expect(query.isGenerationPreviewError.value).toBe(true)
      expect(query.generationPreview.value).toBeUndefined()

      // Retry retrieving the sample.
      await query.loadGenerationPreview()
      await flushPromises()

      // Verify that the successful sample replaces the error state.
      expect(query.isGenerationPreviewError.value).toBe(false)
      expect(query.generationPreview.value?.files[0]?.rows).toEqual([['Recovered']])
    },
  )

  it('should abort a pending sample request when its consumer is disposed', async () => {
    // Start a dataset sample request that remains pending.
    request.mockImplementation(() => new Promise(() => {}))
    generationId.value = id
    active.value = true
    await flushPromises()
    const signal = request.mock.calls[0]![1]!.signal

    // Dispose the preview consumer.
    scope.stop()

    // Verify that the unused request is cancelled.
    expect(signal?.aborted).toBe(true)
  })
})
