// Text tokens only: help content never becomes executable HTML.
export function helpTextParts(value = '') {
  return value.split(/(«[^»]+»|“[^”]+”|\*\*[^*]+\*\*)/g).filter(Boolean).map(text => {
    if (text.startsWith('«') || text.startsWith('“')) return { kind: 'action', text: text.slice(1, -1) }
    if (text.startsWith('**')) return { kind: 'strong', text: text.slice(2, -2) }
    return { kind: 'text', text }
  })
}
