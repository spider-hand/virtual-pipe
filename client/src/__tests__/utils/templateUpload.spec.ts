import { describe, expect, it } from 'vitest'

import { getTemplateFilesError } from '@/utils/templateUpload'

const file = (name: string, size = 1) => ({ name, size }) as File

const mib = 1024 * 1024

describe('sample file validation', () => {
  it.each([
    [file('pipes.csv'), file('valves.PARQUET')],
    Array.from({ length: 20 }, (_, i) => file(`${i}.csv`)),
    Array.from({ length: 5 }, (_, i) => file(`${i}.csv`, 20 * mib)),
    [file(`${'a'.repeat(251)}.csv`)],
  ])('should accept supported files within the limits (%j)', (...files) => {
    expect(getTemplateFilesError(files)).toBeUndefined()
  })

  it('should require at least one file', () => {
    expect(getTemplateFilesError([])).toBe('filesRequired')
  })

  it.each([
    [[file('pipes.csv'), file('pipes.csv')], 'duplicateFiles'],
    [[file('pipes.json')], 'unsupportedFiles'],
    [[file('../pipes.csv')], 'invalidFilenames'],
    [[file('path\\pipes.csv')], 'invalidFilenames'],
    [[file('pipe\n.csv')], 'invalidFilenames'],
    [[file(`${'a'.repeat(252)}.csv`)], 'invalidFilenames'],
    [[file('pipes.csv', 20 * mib + 1)], 'fileTooLarge'],
    [Array.from({ length: 6 }, (_, i) => file(`${i}.csv`, 20 * mib)), 'filesTooLarge'],
    [Array.from({ length: 21 }, (_, i) => file(`${i}.csv`)), 'tooManyFiles'],
  ])('should reject invalid samples (%j)', (files, error) => {
    expect(getTemplateFilesError(files)).toBe(error)
  })
})
