import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { defineComponent, ref } from 'vue'

import { template } from '@/__tests__/fixtures/templates'
import { createTestPlugins } from '@/__tests__/testSetup'
import PipeSidebar from '@/components/PipeSidebar.vue'

describe('PipeSidebar', () => {
  it('should show templates by default and preserve the upload draft across tabs and reopening', async () => {
    // Open pipe tools without any saved templates.
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(Response.json([])))

    const wrapper = mount(
      defineComponent({
        components: { PipeSidebar },
        setup: () => ({ open: ref(true) }),
        template: '<PipeSidebar v-model:open="open" />',
      }),
      { global: { plugins: createTestPlugins() } },
    )

    try {
      const templateTab = wrapper.get('[role="tab"][id$="-templates"]')
      const input = wrapper.get('[id$="-panel-templates"] input:not([type])')

      // Verify that the templates tab is selected initially.
      expect(templateTab.attributes('aria-selected')).toBe('true')

      // Enter an upload draft, visit another tab, then close and reopen pipe tools.
      await input.setValue('Sample template')
      await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
      await templateTab.trigger('click')
      await wrapper.get('button[aria-label="Close pipe tools"]').trigger('click')
      await wrapper.get('button[aria-label="Open pipe tools"]').trigger('click')

      // Verify that the upload draft is visible and its name is preserved.
      expect(input.isVisible()).toBe(true)
      expect(input.element.value).toBe('Sample template')
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })

  it('should move focus across all tabs and wrap at both ends', async () => {
    // Open pipe tools without any saved templates.
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(Response.json([])))

    const wrapper = mount(PipeSidebar, {
      props: { open: true },
      global: { plugins: createTestPlugins() },
      attachTo: document.body,
    })

    try {
      // Verify that the sidebar offers three tabs.
      const tabs = wrapper.findAll<HTMLButtonElement>('[role="tab"]')

      expect(tabs).toHaveLength(3)

      // Navigate between tabs with arrow keys, Home, and End, including both wraparound boundaries.
      const [templates, generate, exports] = tabs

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
        // Move to the tab requested by the keyboard shortcut.
        await from.trigger('keydown', { key })

        // Verify that the destination tab is selected and receives focus.
        expect(to.attributes('aria-selected')).toBe('true')
        expect(document.activeElement).toBe(to.element)
      }
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })

  it('should keep the selected template across tabs and sidebar reopening', async () => {
    // Open pipe tools with a saved template available for generation.
    const request = vi
      .fn<typeof fetch>()
      .mockImplementation(async (url) =>
        Response.json(String(url).includes('templates') ? [template] : []),
      )
    vi.stubGlobal('fetch', request)

    const wrapper = mount(
      defineComponent({
        components: { PipeSidebar },
        setup: () => ({ open: ref(true) }),
        template: '<PipeSidebar v-model:open="open" />',
      }),
      { global: { plugins: createTestPlugins() } },
    )

    try {
      const generate = wrapper.get('[role="tab"][id$="-generate"]')
      const panel = wrapper.get('[role="tabpanel"][id$="-generate"]')

      // Visit the generation tab and wait for its templates to load.
      await generate.trigger('click')
      await flushPromises()

      // Choose a template, visit another tab, then return and reopen pipe tools.
      await panel.get('select').setValue(template.id)
      await wrapper.get('[role="tab"][id$="-templates"]').trigger('click')
      await generate.trigger('click')
      await flushPromises()
      await wrapper.get('button[aria-label="Close pipe tools"]').trigger('click')
      await wrapper.get('button[aria-label="Open pipe tools"]').trigger('click')
      await flushPromises()

      // Verify that the selected template is preserved in the visible generation panel.
      expect(panel.get('select').element.value).toBe(template.id)
      expect(panel.isVisible()).toBe(true)
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })
})
