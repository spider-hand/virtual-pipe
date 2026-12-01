import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

import DistrictSearch from '@/components/DistrictSearch.vue'
import AreaSearch from '@/components/AreaSearch.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const district = {
  code: '14104',
  label: '神奈川県 横浜市 中区',
  bounds: [139.5, 35.4, 139.7, 35.5],
}

vi.mock('@/composables/useDistrictsQuery', () => ({
  useDistrictsQuery: () => ({
    districts: ref([]),
    isDistrictsSearching: ref(false),
    isDistrictsError: ref(false),
    searchDistricts: () => {},
    clearDistrictSearch: () => {},
  }),
}))

const wrappers: ReturnType<typeof mount>[] = []

const render = () => {
  const wrapper = mount(DistrictSearch, {
    global: { plugins: createTestPlugins(), stubs: { AreaSearch: true } },
  })

  wrappers.push(wrapper)
  return wrapper
}

afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()))

describe('DistrictSearch', () => {
  it('should emit select with the chosen district', () => {
    // Open district search with its area control stubbed.
    const wrapper = render()

    // Receive a district selection from the area control.
    wrapper.getComponent(AreaSearch).vm.$emit('select', district)

    // Verify the public select payload.
    expect(wrapper.emitted('select')).toEqual([[district]])
  })

  it('should emit clearSelection when the area control clears its selection', () => {
    // Open district search with its area control stubbed.
    const wrapper = render()

    // Receive a cleared selection from the area control.
    wrapper.getComponent(AreaSearch).vm.$emit('clearSelection')

    // Verify the public clearSelection event.
    expect(wrapper.emitted('clearSelection')).toEqual([[]])
  })
})
