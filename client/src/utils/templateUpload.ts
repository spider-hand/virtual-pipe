export const getTemplateFilesError = (files: File[]) => {
  if (!files.length) return 'filesRequired'
  if (files.length > 20) return 'tooManyFiles'
  if (new Set(files.map(({ name }) => name)).size !== files.length) return 'duplicateFiles'
  if (files.some(({ name }) => !/\.(csv|parquet)$/i.test(name))) return 'unsupportedFiles'
  if (
    files.some(
      ({ name }) =>
        !name.trim() ||
        [...name].length > 255 ||
        /[/\\]/.test(name) ||
        [...name].some(
          (character) => character.charCodeAt(0) < 32 || character.charCodeAt(0) === 127,
        ),
    )
  )
    return 'invalidFilenames'

  if (files.some(({ size }) => size > 20 * 1024 * 1024)) return 'fileTooLarge'
  if (files.reduce((total, { size }) => total + size, 0) > 100 * 1024 * 1024) return 'filesTooLarge'
}
