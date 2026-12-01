import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, ref } from 'vue'

import { createTestPlugins } from '@/__tests__/testSetup'
import PipeSidebar from '@/components/PipeSidebar.vue'
import GenerationForm from '@/components/GenerationForm.vue'
import GenerationExportForm from '@/components/GenerationExportForm.vue'

const result = {
  generationId: 'first',
  name: 'First',
  area: { code: '13101', label: '千代田区', bounds: [139.7, 35.6, 139.8, 35.7] },
  files: ['pipes.csv'],
}

const wrappers: ReturnType<typeof mount>[] = []

const render = () => {
  const wrapper = mount(
    defineComponent({
      components: { PipeSidebar },
      setup: () => ({ open: ref(true), result }),
      template: '<PipeSidebar v-model:open="open" :generation-result="result" />',
    }),
    {
      global: {
        plugins: createTestPlugins(),
        stubs: { TemplateUploadForm: true, GenerationForm: true, GenerationExportForm: true },
      },
      attachTo: document.body,
    },
  )

  wrappers.push(wrapper)
  return wrapper
}

afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()))

describe('PipeSidebar', () => {
  it('should render the default state', () => {
    // Open pipe tools with their form contents stubbed.
    const wrapper = render()

    // Verify that templates are selected and other tools are inactive.
    expect(wrapper.get('[role="tab"][aria-selected="true"]').text()).toBe('Template')
    expect(wrapper.get('[role="tabpanel"][id$="-templates"]').isVisible()).toBe(true)
    expect(wrapper.get('[role="tabpanel"][id$="-generate"]').isVisible()).toBe(false)
    expect(wrapper.get('[role="tabpanel"][id$="-export"]').isVisible()).toBe(false)
  })

  it('should keep the selected tab when pipe tools are closed and reopened', async () => {
    // Open pipe tools on the template tab.
    const wrapper = render()

    // Select generation tools, then close and reopen the sidebar.
    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
    await wrapper.get('button[aria-label="Close pipe tools"]').trigger('click')

    // Verify that the sidebar is hidden after closing.
    expect(wrapper.get('aside').isVisible()).toBe(false)

    // Reopen pipe tools.
    await wrapper.get('button[aria-label="Open pipe tools"]').trigger('click')

    // Verify that the selected tab is restored and its tools are active.
    expect(wrapper.get('[role="tab"][aria-selected="true"]').text()).toBe('Generate data')
    expect(wrapper.get('[role="tabpanel"][id$="-generate"]').isVisible()).toBe(true)
  })

  it('should move focus across all tabs and wrap at both ends', async () => {
    // Open pipe tools with their three tabs available.
    const wrapper = render()
    const [templates, generate, exports] = wrapper.findAll<HTMLButtonElement>('[role="tab"]')

    const steps = [
      [templates!, 'ArrowLeft', exports!],
      [exports!, 'ArrowRight', templates!],
      [templates!, 'End', exports!],
      [exports!, 'ArrowLeft', generate!],
      [generate!, 'ArrowLeft', templates!],
      [templates!, 'ArrowRight', generate!],
      [generate!, 'Home', templates!],
    ] as const

    for (const [from, key, to] of steps) {
      // Navigate to the tab requested by the keyboard shortcut.
      await from.trigger('keydown', { key })

      // Verify that the destination tab is selected and receives focus.
      expect(to.attributes('aria-selected')).toBe('true')
      expect(document.activeElement).toBe(to.element)
    }
  })

  it('should emit areaChange for the saved draft on generation and the selected dataset on export', async () => {
    // Open pipe tools with a selected dataset.
    const wrapper = render()
    const draftArea = { code: '14', label: '神奈川県', bounds: [139, 35, 140, 36] }

    // Receive an area choice from inactive generation tools.
    wrapper.getComponent(GenerationForm).vm.$emit('areaChange', draftArea)

    // Verify that areaChange is not emitted by inactive generation tools.
    expect(wrapper.getComponent(PipeSidebar).emitted('areaChange')).toBeUndefined()

    // Visit generation, export, then generation again.
    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
    await wrapper.get('[role="tab"][id$="-export"]').trigger('click')
    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')

    // Verify that areaChange preserves the draft and selects the appropriate boundary mode.
    expect(wrapper.getComponent(PipeSidebar).emitted('areaChange')).toEqual([
      [draftArea, true],
      [result.area, false],
      [draftArea, true],
    ])
  })

  it('should emit areaChange when the active generation area changes', async () => {
    // Open generation tools.
    const wrapper = render()
    await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')

    // Receive an area selection and then a cleared selection.
    wrapper.getComponent(GenerationForm).vm.$emit('areaChange', result.area)
    wrapper.getComponent(GenerationForm).vm.$emit('areaChange', null)

    // Verify that both choices are forwarded as areaChange with boundary display enabled.
    expect(wrapper.getComponent(PipeSidebar).emitted('areaChange')?.slice(-2)).toEqual([
      [result.area, true],
      [null, true],
    ])
  })

  it('should emit generationComplete and export with the received payloads', async () => {
    // Open the sidebar.
    const wrapper = render()
    const sidebar = wrapper.getComponent(PipeSidebar)

    // Receive events from the generation and export forms.
    wrapper.getComponent(GenerationForm).vm.$emit('generationComplete', result)
    wrapper.getComponent(GenerationExportForm).vm.$emit('export')

    // Verify the sidebar public event payloads.
    expect(sidebar.emitted('generationComplete')).toEqual([[result]])
    expect(sidebar.emitted('export')).toEqual([[]])
  })
})
