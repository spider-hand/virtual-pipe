import { mount, RouterLinkStub } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { ref, shallowRef } from 'vue'

import RoadDataStatus from '@/components/RoadDataStatus.vue'
import { createTestPlugins } from '@/__tests__/testSetup'
import type { RoadData } from '@/services'

const roadData = shallowRef<RoadData>()

vi.mock('@/composables/useRoadDataQuery', () => ({
  useRoadDataQuery: () => ({ roadData, isRoadDataError: ref(false) }),
}))

describe('RoadDataStatus', () => {
  it.each([
    { activeRegion: 'shikoku', hasRoads: true, label: 'Shikoku' },
    { activeRegion: null, hasRoads: true, label: 'Unknown' },
    { activeRegion: null, hasRoads: false, label: 'No road data' },
  ] as const)('should show $label for the current coverage', ({ label, ...coverage }) => {
    // Open the coverage indicator with data supplied by its query.
    roadData.value = { ...coverage, regions: ['shikoku'], cachedRegions: [], setup: null }
    const wrapper = mount(RoadDataStatus, {
      global: { plugins: createTestPlugins(), stubs: { RouterLink: RouterLinkStub } },
    })

    // Verify that the indicator describes the available road data.
    expect(wrapper.get('[role="status"]').text()).toBe(label)
    wrapper.unmount()
  })
})
