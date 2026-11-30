import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope } from 'vue'

import { useRoadDataQuery } from '@/composables/useRoadDataQuery'
import { createQueryClient } from '@/queryClient'

const coverage = {
  regions: ['kanto', 'shikoku'],
  cached_regions: ['kanto'],
  has_roads: true,
  active_region: 'kanto',
  setup: null,
}

const setup = { id: 1, region: 'shikoku', failure: null }

describe('road data setup', () => {
  let scope: ReturnType<typeof effectScope>

  let request: ReturnType<typeof vi.fn<typeof fetch>>

  let query: ReturnType<typeof useRoadDataQuery>

  beforeEach(() => {
    request = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', request)
    scope = effectScope()
  })

  afterEach(() => {
    scope.stop()
    vi.unstubAllGlobals()
  })

  const loadRoadData = async () => {
    const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })

    query = app.runWithContext(() => scope.run(() => useRoadDataQuery())!)
    await flushPromises()
  }

  it.each(['queued', 'downloading', 'importing'])(
    'should report setup as busy while roads are %s',
    async (status) => {
      // Load road data with an ongoing setup.
      request.mockResolvedValue(Response.json({ ...coverage, setup: { ...setup, status } }))
      await loadRoadData()

      // Verify that ongoing setup is busy even without a local submission.
      expect(query.isRoadDataSetupPending.value).toBe(false)
      expect(query.isRoadDataSetupBusy.value).toBe(true)
    },
  )

  it('should report setup as busy until submission finishes successfully', async () => {
    // Load road data without an ongoing setup and hold the submission response.
    let resolve!: (response: Response) => void

    request.mockResolvedValueOnce(Response.json(coverage)).mockImplementationOnce(
      () =>
        new Promise((accept) => {
          resolve = accept
        }),
    )
    await loadRoadData()
    expect(query.isRoadDataSetupBusy.value).toBe(false)

    // Submit setup and wait while the server accepts it.
    query.createRoadDataSetup('shikoku')
    await flushPromises()

    // Verify that submission alone makes setup busy.
    expect(query.isRoadDataSetupPending.value).toBe(true)
    expect(query.isRoadDataSetupActive.value).toBe(false)
    expect(query.isRoadDataSetupBusy.value).toBe(true)

    // Finish setup successfully.
    resolve(Response.json({ ...setup, status: 'succeeded' }))
    await flushPromises()

    // Verify that completed setup is no longer busy.
    expect(query.isRoadDataSetupPending.value).toBe(false)
    expect(query.isRoadDataSetupBusy.value).toBe(false)
  })

  it('should report failed setup as no longer busy', async () => {
    // Load road data after setup has failed.
    request.mockResolvedValue(
      Response.json({ ...coverage, setup: { ...setup, status: 'failed', failure: 'import' } }),
    )
    await loadRoadData()

    // Verify that a failed setup does not keep the resource busy.
    expect(query.isRoadDataSetupBusy.value).toBe(false)
  })
})
