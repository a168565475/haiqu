const quantityInput = 'input:is([inputmode="numeric"], [inputmode="decimal"]):enabled:not([readonly])'

export function focusNextQuantity(event: KeyboardEvent, selector?: string) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const { target, currentTarget } = event
  if (!(target instanceof HTMLInputElement) || !(currentTarget instanceof HTMLElement) || !target.matches(quantityInput)) return
  const fields = Array.from(currentTarget.querySelectorAll<HTMLInputElement>(quantityInput))
    .filter(field => (!selector || field.matches(selector)) && !field.closest('[hidden], [inert]') && field.checkVisibility?.() !== false)
  const index = fields.indexOf(target)
  if (index < 0) return
  const next = fields[index + 1]
  if (next || event.key === 'Enter') event.preventDefault()
  next?.focus()
  next?.select()
}
