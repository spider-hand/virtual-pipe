import { mount, RouterLinkStub } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref, shallowRef } from 'vue'

import RoadDataSetupPage from '@/pages/RoadDataSetupPage.vue'
import { createTestPlugins } from '@/__tests__/testSetup'
import type { RoadData, RoadDataRegionEnum } from '@/services'

const { useRoadDataQuery } = vi.hoisted(() => ({
  useRoadDataQuery: vi.fn<() => ReturnType<typeof createRoadDataQuery>>(),
}))

vi.mock('@/composables/useRoadDataQuery', () => ({ useRoadDataQuery }))

const coverage: RoadData = {
  regions: ['kanto', 'shikoku', 'tohoku'],
  cachedRegions: ['kanto', 'shikoku'],
  hasRoads: true,
  activeRegion: 'kanto',
  setup: null,
}

const createRoadDataQuery = () => ({
  roadData: shallowRef<RoadData>(coverage),
  isRoadDataError: ref(false),
  createRoadDataSetup: vi.fn<(region: RoadDataRegionEnum) => void>(),
  isRoadDataSetupPending: ref(false),
  roadDataSetupError: ref<string>(),
  isRoadDataSetupActive: ref(false),
  isRoadDataSetupBusy: ref(false),
})

let query: ReturnType<typeof createRoadDataQuery>

const wrappers: ReturnType<typeof mount>[] = []

const render = () => {
  const wrapper = mount(RoadDataSetupPage, {
    global: { plugins: createTestPlugins(), stubs: { RouterLink: RouterLinkStub } },
  })

  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  query = createRoadDataQuery()
  useRoadDataQuery.mockReturnValue(query)
})

afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()))

describe('RoadDataSetupPage', () => {
  it('should render the default state', () => {
    // Open setup without active road data.
    query.roadData.value = { ...coverage, hasRoads: false, activeRegion: null }
    const wrapper = render()

    // Verify that the page explains the empty state and requires a region before submission.
    expect(wrapper.text()).toContain('No road data is active.')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it.each([
    { region: 'kanto', label: 'Already active', disabled: true },
    { region: 'shikoku', label: 'Activate', disabled: false },
    { region: 'tohoku', label: 'Download and activate', disabled: false },
  ])('should show $label when selecting $region', async ({ region, label, disabled }) => {
    // Open setup with active, cached, and downloadable regions supplied by its query.
    const wrapper = render()

    // Select a region.
    await wrapper.get('select').setValue(region)

    // Verify that the page chooses the appropriate action and availability.
    const button = wrapper.get<HTMLButtonElement>('button[type="submit"]')
    expect(button.text()).toBe(label)
    expect(button.element.disabled).toBe(disabled)
  })

  it('should request setup for the selected region', async () => {
    // Open setup with road coverage available.
    const wrapper = render()

    // Choose Shikoku and submit setup.
    await wrapper.get('select').setValue('shikoku')
    await wrapper.get('form').trigger('submit')

    // Verify that the selected region is delegated to the query.
    expect(query.createRoadDataSetup).toHaveBeenCalledExactlyOnceWith('shikoku')
  })

  it('should prevent another setup submission while work is busy', async () => {
    // Select a region before setup becomes busy.
    const wrapper = render()
    await wrapper.get('select').setValue('shikoku')
    query.isRoadDataSetupBusy.value = true
    query.isRoadDataSetupPending.value = true
    await nextTick()

    // Attempt another setup submission.
    await wrapper.get('form').trigger('submit')

    // Verify that the page disables submission and explains the pending work.
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('.setup-status').text()).toBe('Starting road data setup…')
    expect(query.createRoadDataSetup).not.toHaveBeenCalled()
  })

  it('should update coverage and progress when the query reports import completion', async () => {
    // Open setup with an active import supplied by its query.
    query.roadData.value = {
      ...coverage,
      setup: { id: 1, region: 'shikoku', status: 'importing', failure: null },
    }
    query.isRoadDataSetupActive.value = true
    query.isRoadDataSetupBusy.value = true
    const wrapper = render()

    // Verify that the page distinguishes current coverage from the importing region.
    expect(wrapper.text()).toContain('Active region: Kanto')
    expect(wrapper.get('.setup-status').text()).toBe('Importing roads for Shikoku…')

    // Supply completed coverage from the query boundary.
    query.roadData.value = {
      ...coverage,
      activeRegion: 'shikoku',
      setup: { id: 1, region: 'shikoku', status: 'succeeded', failure: null },
    }
    query.isRoadDataSetupActive.value = false
    query.isRoadDataSetupBusy.value = false
    await nextTick()

    // Verify the updated coverage and completed progress display.
    expect(wrapper.text()).toContain('Active region: Shikoku')
    expect(wrapper.get('.setup-status').text()).toBe('')
    expect(wrapper.get('button[type="submit"]').text()).toBe('Already active')
  })

  it('should show the failed region and allow retrying it', async () => {
    // Open setup with an import failure supplied by the query.
    query.roadData.value = {
      ...coverage,
      setup: { id: 1, region: 'shikoku', status: 'failed', failure: 'import' },
    }
    const wrapper = render()

    // Verify the page's failure feedback and retry action.
    expect(wrapper.text()).toContain('Active region: Kanto')
    expect(wrapper.get('.setup-status').text()).toBe(
      'Could not import roads for Shikoku. Try again.',
    )
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()

    // Retry setup using the failed region restored by the page.
    await wrapper.get('form').trigger('submit')

    // Verify that retry targets the failed region.
    expect(query.createRoadDataSetup).toHaveBeenCalledExactlyOnceWith('shikoku')
  })
})
