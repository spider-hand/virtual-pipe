import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { defineComponent, ref } from 'vue'

import { template } from '@/__tests__/fixtures/templates'
import { createTestPlugins } from '@/__tests__/testSetup'
import PipeSidebar from '@/components/PipeSidebar.vue'

describe('PipeSidebar', () => {
  it('should show templates by default and preserve the upload draft across tabs and reopening', async () => {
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

      expect(templateTab.attributes('aria-selected')).toBe('true')
      await input.setValue('Sample template')
      await wrapper.get('[role="tab"][id$="-generate"]').trigger('click')
      await templateTab.trigger('click')
      await wrapper.get('button[aria-label="Close pipe tools"]').trigger('click')
      await wrapper.get('button[aria-label="Open pipe tools"]').trigger('click')
      expect(input.isVisible()).toBe(true)
      expect(input.element.value).toBe('Sample template')
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })

  it('should move focus across all three tabs and wrap at both ends', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockResolvedValue(Response.json([])))

    const wrapper = mount(PipeSidebar, {
      props: { open: true },
      global: { plugins: createTestPlugins() },
      attachTo: document.body,
    })

    try {
      const tabs = wrapper.findAll<HTMLButtonElement>('[role="tab"]')

      expect(tabs).toHaveLength(3)

      const [templates, generate, exportTab] = tabs

      const steps = [
        [templates!, 'ArrowLeft', exportTab!],
        [exportTab!, 'ArrowRight', templates!],
        [templates!, 'End', exportTab!],
        [exportTab!, 'ArrowLeft', generate!],
        [generate!, 'ArrowRight', exportTab!],
        [exportTab!, 'Home', templates!],
      ] as const

      for (const [from, key, to] of steps) {
        await from.trigger('keydown', { key })
        expect(to.attributes('aria-selected')).toBe('true')
        expect(document.activeElement).toBe(to.element)
      }
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })
  it('should keep the selected template across tabs and sidebar reopening', async () => {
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
      await generate.trigger('click')
      await flushPromises()
      await panel.get('select').setValue(template.id)
      await wrapper.get('[role="tab"][id$="-export"]').trigger('click')
      await generate.trigger('click')
      await flushPromises()
      await wrapper.get('button[aria-label="Close pipe tools"]').trigger('click')
      await wrapper.get('button[aria-label="Open pipe tools"]').trigger('click')
      await flushPromises()
      expect(panel.get('select').element.value).toBe(template.id)
      expect(panel.isVisible()).toBe(true)
      expect(
        request.mock.calls.every(
          ([url, init]) => !String(url).includes('attribute-sets') && init?.method === 'GET',
        ),
      ).toBe(true)
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
    }
  })
})
