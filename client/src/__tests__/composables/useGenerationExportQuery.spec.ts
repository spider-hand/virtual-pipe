import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope } from 'vue'

import { useGenerationExportQuery } from '@/composables/useGenerationExportQuery'
import { createQueryClient } from '@/queryClient'

const generationId = '7fc19571-3276-49e3-9ef0-4ccb7cd1d599'

describe('generation export', () => {
  let scope: ReturnType<typeof effectScope>

  let query: ReturnType<typeof useGenerationExportQuery>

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

    query = app.runWithContext(() => scope.run(() => useGenerationExportQuery())!)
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
