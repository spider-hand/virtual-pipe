import { VueQueryPlugin } from '@tanstack/vue-query'
import { expect, it, vi } from 'vitest'
import { createApp, effectScope } from 'vue'

import { usePipeSetsQuery } from '@/composables/usePipeSetsQuery'
import { createQueryClient } from '@/queryClient'

it('should retain saved pipe sets when refreshing fails', async () => {
  const request = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      Response.json([{ id: 'saved', name: 'Saved', bounds: null, attribute_definitions: null }]),
    )
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
  vi.stubGlobal('fetch', request)
  const scope = effectScope()
  const app = createApp({}).use(VueQueryPlugin, { queryClient: createQueryClient() })
  const query = app.runWithContext(() => scope.run(() => usePipeSetsQuery())!)

  try {
    expect(request).not.toHaveBeenCalled()
    await query.loadPipeSets()
    expect(query.pipeSets.value[0]?.id).toBe('saved')
    expect(await query.loadPipeSets()).toBeUndefined()
    expect(query.pipeSets.value[0]?.id).toBe('saved')
    expect(query.isPipeSetsError.value).toBe(true)
  } finally {
    scope.stop()
    vi.unstubAllGlobals()
  }
})
