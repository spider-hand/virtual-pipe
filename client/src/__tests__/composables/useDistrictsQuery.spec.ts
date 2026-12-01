import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope } from 'vue'

import { useDistrictsQuery } from '@/composables/useDistrictsQuery'
import { createQueryClient } from '@/queryClient'

const district = {
  code: '14104',
  label: '横浜市中区',
  label_en: 'Yokohama',
  bounds: [139.5, 35.4, 139.7, 35.5],
}

let scope: ReturnType<typeof effectScope>

let query: ReturnType<typeof useDistrictsQuery>

let request: ReturnType<typeof vi.fn<typeof fetch>>

beforeEach(() => {
  vi.useFakeTimers()
  request = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', request)
  scope = effectScope()
  const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })

  query = app.runWithContext(() => scope.run(() => useDistrictsQuery())!)
})

afterEach(() => {
  scope.stop()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('district suggestions', () => {
  it('should wait for a pause in typing before retrieving suggestions', async () => {
    // Prepare matching district data at the API boundary.
    request.mockResolvedValue(Response.json([district]))

    // Enter a search term and wait less than the debounce interval.
    query.searchDistricts('横浜市')
    await vi.advanceTimersByTimeAsync(199)

    // Verify that the pending search has not contacted the API yet.
    expect(request).not.toHaveBeenCalled()
    expect(query.isDistrictsSearching.value).toBe(true)

    // Finish the debounce interval.
    await vi.advanceTimersByTimeAsync(1)
    await flushPromises()

    // Verify that the query exposes the matching district after one search request.
    expect(request).toHaveBeenCalledOnce()
    expect(query.districts.value[0]?.code).toBe(district.code)
    expect(query.isDistrictsSearching.value).toBe(false)
  })

  it('should preserve newer suggestions when an earlier request finishes last', async () => {
    // Hold the first search pending and make the newer search return another district.
    let resolve!: (response: Response) => void
    request
      .mockImplementationOnce(
        () =>
          new Promise((accept) => {
            resolve = accept
          }),
      )
      .mockResolvedValueOnce(Response.json([{ ...district, code: '13206', label: '府中市' }]))

    // Search for Yokohama, then Fuchu before the first request completes.
    query.searchDistricts('横浜市')
    await vi.advanceTimersByTimeAsync(200)
    query.searchDistricts('府中市')
    await vi.advanceTimersByTimeAsync(200)
    resolve(Response.json([district]))
    await flushPromises()

    // Verify that only the latest search results are exposed.
    expect(query.districts.value.map(({ label }) => label)).toEqual(['府中市'])
  })
})
