export const getGenerationNameError = (input: string) => {
  const name = input.trim()

  if (!name) return 'nameRequired'
  if (Array.from(name).length > 100 || new TextEncoder().encode(name).length > 240) {
    return 'nameTooLong'
  }
  if (
    /[<>:"/\\|?*\p{Cc}]/u.test(name) ||
    name.endsWith('.') ||
    /^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$/iu.test(name.split('.')[0]!.trimEnd())
  ) {
    return 'nameInvalid'
  }
}
