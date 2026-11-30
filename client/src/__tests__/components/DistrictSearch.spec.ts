import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import DistrictSearch from '@/components/DistrictSearch.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const district = {
  code: '14104',
  label: '神奈川県 横浜市 中区',
  labelEn: 'Kanagawa Yokohamashi, Nakaku',
  bounds: [139.5, 35.4, 139.7, 35.5],
}

const districtResponse = {
  code: district.code,
  label: district.label,
  label_en: district.labelEn,
  bounds: district.bounds,
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('DistrictSearch', () => {
  it('should render the default state', () => {
    // Open district search without entering a query.
    const wrapper = mount(DistrictSearch, { global: { plugins: createTestPlugins() } })

    // Verify that the suggestion list starts closed.
    expect(wrapper.get('[role="combobox"]').attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[role="option"]').exists()).toBe(false)

    wrapper.unmount()
  })

  it.each(['keyboard', 'pointer'])(
    'should select a district by %s after IME input',
    async (method) => {
      // Open district search with a matching district available.
      vi.useFakeTimers()

      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValue(Response.json([districtResponse]))
      vi.stubGlobal('fetch', fetch)

      const wrapper = mount(DistrictSearch, { global: { plugins: createTestPlugins() } })

      const input = wrapper.get('input')

      // Focus the search field and compose a district name with the IME.
      await input.trigger('focus')
      await input.trigger('compositionstart')
      await input.setValue('横浜市')
      await vi.advanceTimersByTimeAsync(200)

      // Verify that suggestions stay hidden while the IME text is being composed.
      expect(wrapper.find('[role="option"]').exists()).toBe(false)

      // Commit the composed text and wait for matching suggestions.
      await input.trigger('compositionend')
      await vi.advanceTimersByTimeAsync(200)
      await flushPromises()

      // Verify that the matching district is offered.
      expect(wrapper.get('[role="option"]').text()).toBe(district.label)

      // Choose the suggestion using the keyboard or pointer.
      if (method === 'keyboard') {
        await input.trigger('keydown', { key: 'ArrowDown' })
        await input.trigger('keydown', { key: 'Enter' })
      } else {
        await wrapper.get('[role="option"]').trigger('click')
      }

      // Verify that select is emitted with the district and the chosen label closes the list.
      expect(wrapper.emitted('select')).toEqual([[district]])
      expect(input.element.value).toBe(district.label)
      expect(input.attributes('aria-expanded')).toBe('false')

      wrapper.unmount()
    },
  )

  it('should keep the latest suggestions when an earlier search finishes last', async () => {
    // Prepare a slow first search and a faster, newer search.
    vi.useFakeTimers()

    let completeFirstRequest!: (response: Response) => void

    const firstRequest = new Promise<Response>((resolve) => {
      completeFirstRequest = resolve
    })

    const latestDistrict = {
      code: '13206',
      label: '東京都 府中市',
      label_en: 'Tokyo Fuchushi',
      bounds: [139.42, 35.64, 139.53, 35.7],
    }

    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockReturnValueOnce(firstRequest)
      .mockResolvedValueOnce(Response.json([latestDistrict]))
    vi.stubGlobal('fetch', fetch)

    // Open district search without entering a query.
    const wrapper = mount(DistrictSearch, { global: { plugins: createTestPlugins() } })

    const input = wrapper.get('input')

    // Search for Yokohama, then change the query to Fuchu before the first response arrives.
    await input.trigger('focus')
    await input.setValue('横浜')
    await vi.advanceTimersByTimeAsync(200)
    await input.setValue('府中市')
    await vi.advanceTimersByTimeAsync(200)

    // Verify that suggestions match the most recent query.
    expect(wrapper.get('[role="option"]').text()).toBe(latestDistrict.label)

    // Let the earlier Yokohama response arrive after the Fuchu results.
    completeFirstRequest(Response.json([districtResponse]))
    await flushPromises()

    // Verify that the earlier response does not replace the visible Fuchu suggestion.
    expect(wrapper.findAll('[role="option"]').map((option) => option.text())).toEqual([
      latestDistrict.label,
    ])

    wrapper.unmount()
  })
})
