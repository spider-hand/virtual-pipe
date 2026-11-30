import { enableAutoUnmount, flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import RoadDataSetupPage from '@/pages/RoadDataSetupPage.vue'
import { createTestPlugins } from '@/__tests__/testSetup'

const coverage = {
  regions: ['kanto', 'shikoku', 'tohoku'],
  cached_regions: ['kanto', 'shikoku'],
  has_roads: true,
  active_region: 'kanto',
}

const job = { id: 1, region: 'shikoku', failure: null }

const mountPage = () =>
  mount(RoadDataSetupPage, {
    global: { plugins: createTestPlugins(), stubs: { RouterLink: RouterLinkStub } },
  })

enableAutoUnmount(afterEach)

describe('RoadDataSetupPage', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('should render the default state', async () => {
    // Open road data setup with no active road data.
    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValue(
          Response.json({ ...coverage, has_roads: false, active_region: null, setup: null }),
        ),
    )

    const wrapper = mountPage()
    await flushPromises()

    // Verify that the empty state has no region selected and setup is unavailable.
    expect(wrapper.text()).toContain('No road data is active.')
    expect(wrapper.get('select').element.value).toBe('')
    expect(wrapper.get('button[type="submit"]').element).toHaveProperty('disabled', true)
  })

  it.each([
    { region: 'kanto', label: 'Already active', disabled: true },
    { region: 'shikoku', label: 'Activate', disabled: false },
    { region: 'tohoku', label: 'Download and activate', disabled: false },
  ])('should show $label when selecting $region', async ({ region, label, disabled }) => {
    // Open road data setup with active, cached, and downloadable regions.
    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValue(Response.json({ ...coverage, setup: null })),
    )

    const wrapper = mountPage()
    await flushPromises()

    // Select the region whose activation state is being checked.
    await wrapper.get('select').setValue(region)

    // Verify that the action label and availability match the selected region.
    const button = wrapper.get('button[type="submit"]')
    expect(button.text()).toBe(label)
    expect(button.element).toHaveProperty('disabled', disabled)
  })

  it('should refresh the active region after a setup conflict', async () => {
    // Open setup while another request is about to activate Shikoku.
    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValueOnce(Response.json({ ...coverage, setup: null }))
        .mockResolvedValueOnce(new Response(null, { status: 409 }))
        .mockResolvedValueOnce(
          Response.json({ ...coverage, active_region: 'shikoku', setup: null }),
        ),
    )

    const wrapper = mountPage()
    await flushPromises()

    // Select Shikoku and submit its setup request.
    await wrapper.get('select').setValue('shikoku')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that Shikoku is now the active region.
    expect(wrapper.text()).toContain('Active region: Shikoku')
    expect(wrapper.get('button[type="submit"]').text()).toBe('Already active')
    expect(wrapper.text()).not.toContain('already in progress')
  })

  it('should start setup for the selected region and prevent another submission', async () => {
    // Prepare coverage for starting setup in the selected region.
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(Response.json({ ...coverage, setup: null }))
      .mockResolvedValueOnce(Response.json({ ...job, status: 'queued' }, { status: 202 }))

    vi.stubGlobal('fetch', fetch)

    const wrapper = mountPage()
    await flushPromises()

    // Select Shikoku and submit its setup request.
    await wrapper.get('select').setValue('shikoku')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    // Verify that setup uses the selected region and progress prevents another submission.
    const submission = fetch.mock.calls.find(([, init]) => init?.method === 'POST')!

    expect(JSON.parse(submission[1]!.body as string)).toEqual({ region: 'shikoku' })
    expect(wrapper.text()).toContain('Waiting to prepare roads for Shikoku')
    expect(wrapper.get('button[type="submit"]').element).toHaveProperty('disabled', true)
  })

  it('should resume progress on entry and update coverage when import finishes', async () => {
    // Prepare an ongoing import that will finish on the next progress update.
    vi.useFakeTimers()

    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValueOnce(
          Response.json({ ...coverage, setup: { ...job, status: 'importing' } }),
        )
        .mockResolvedValueOnce(
          Response.json({
            ...coverage,
            active_region: 'shikoku',
            setup: { ...job, status: 'succeeded' },
          }),
        ),
    )

    const wrapper = mountPage()
    await vi.advanceTimersByTimeAsync(0)

    // Verify that Kanto remains active while Shikoku is importing.
    expect(wrapper.text()).toContain('Active region: Kanto')
    expect(wrapper.text()).toContain('Importing roads for Shikoku')

    // Wait for the ongoing import to finish.
    await vi.advanceTimersByTimeAsync(2_001)

    // Verify that Shikoku is now the active region.
    expect(wrapper.text()).toContain('Active region: Shikoku')
    expect(wrapper.text()).not.toContain('Importing roads for Shikoku')
  })

  it('should show the failed region and allow a retry', async () => {
    // Open road data setup after importing Shikoku has failed.
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockResolvedValue(
        Response.json({
          ...coverage,
          setup: { ...job, status: 'failed', failure: 'import' },
        }),
      ),
    )

    const wrapper = mountPage()
    await flushPromises()

    // Verify that the failure names Shikoku, preserves Kanto as active, and allows retrying Shikoku.
    expect(wrapper.text()).toContain('Active region: Kanto')
    expect(wrapper.text()).toContain('Could not import roads for Shikoku. Try again.')
    expect(wrapper.get('select').element.value).toBe('shikoku')
    expect(wrapper.get('button[type="submit"]').element).toHaveProperty('disabled', false)
  })
})
