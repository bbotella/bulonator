export const $ = sel => document.querySelector(sel)
export const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c])
export const date = seconds => new Intl.DateTimeFormat("es-ES",
  {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"}).format(seconds * 1000)
export const day = seconds => new Intl.DateTimeFormat("es-ES",
  {day:"numeric", month:"long"}).format(seconds * 1000)
export const size = n => n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"
export const validId = id => /^[0-9a-f]{32}$/.test(id)

const paths = {
  search:'<circle cx="10.4" cy="10.4" r="7.5"/><path d="m16 16 5 5m-14-11 2.4 2.5 4-4.4"/>',
  inbox:'<path d="M3 13 6 4h12l3 9v7H3zM3 13h5l1 3h6l1-3h5"/>',
  chat:'<path d="M5 17a8 8 0 0 1-2-5.5C3 6.8 7 3 12 3s9 3.8 9 8.5S17 20 12 20a9 9 0 0 1-3.5-.7L3 21zM8 10h8m-8 4h5"/>',
  gear:'<circle cx="12" cy="12" r="3.3"/><path d="m10 3 .6-1h2.8l1.2 2.5 2 .8 2.6-.7 1.8 2.6-1.6 2.4.4 2.3L22 14l-1.4 3.1-3-.2-1.4 1.5-.3 2.9-3.5.7-1.7-2.4-2.2-.6-2.4 1.2L3.8 18l1-2.8-.7-2L2 12V8.6l2.9-.9L6.2 6 6 3.4l2.7-1z"/>',
  shield:'<path d="m12 2 8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5zM8.6 11.6l2.2 2.3 4.8-4.9"/>',
  paste:'<rect x="8" y="3" width="8" height="4" rx="1"/><path d="M8 5H5v16h14V5h-3M8 12h8m-8 4h5"/>',
  link:'<path d="M9 15l6-6m-4-2 2-2a4.2 4.2 0 1 1 6 6l-2 2m-4 4-2 2a4.2 4.2 0 1 1-6-6l2-2"/>',
  attach:'<path d="m19 11-8.3 8.3a5.5 5.5 0 0 1-7.8-7.8l9.3-9.2a3.9 3.9 0 0 1 5.5 5.5l-9.1 9.1a2.1 2.1 0 0 1-3-3L14 5.5"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',x:'<path d="m6 6 12 12M6 18 18 6"/>',
  next:'<path d="m9 6 6 6-6 6"/>',back:'<path d="m15 6-6 6 6 6"/>',
  copy:'<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 5V3H4v13h1"/>',
  share:'<path d="M12 16V3m-4 4 4-4 4 4M7 10H4v11h16V10h-3"/>',
  people:'<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-7.5 14-7.5 14 0M16 5c4 0 4 6 0 6m2 4c2.5 0 4 2 4 4.5"/>',
  open:'<path d="M14 4h6v6m0-6L10 14m0-10H4v16h16v-6"/>',
  doc:'<path d="M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h5"/>',
  photo:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m3 17 6-6 7 9m-3-4 4-4 4 4"/><circle cx="15" cy="9" r="1.3"/>',
  audio:'<path d="M4 10v4m4-8v12m4-15v18m4-14v10m4-8v6"/>',
  movie:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/>',
  time:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  bulb:'<path d="M9 17c0-3-4-4-4-8a7 7 0 0 1 14 0c0 4-4 5-4 8zM10 21h4"/>',
  crop:'<path d="M6 2v16h16M2 6h16v16"/>',
  retry:'<path d="M4 10a8 8 0 1 1 2 8M4 4v6h6"/>',
  trash:'<path d="M4 6h16M9 6V3h6v3m-9 0 1 15h10l1-15m-8 4v7m4-7v7"/>',
  check:'<path d="m4 12 5 5L20 6"/>',send:'<path d="M3 4l18 8-18 8 3-8zm3 8h14"/>'
}
export const icon = key => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[key] || paths.doc}</svg>`
export const kindIcon = kind => icon(({Imagen:"photo", Vídeo:"movie", Audio:"audio", Texto:"chat", Enlace:"link"})[kind] || "doc")
export const button = (action, label, symbol="", cls="secondary") =>
  `<button type="button" class="${esc(cls)}" data-action="${esc(action)}">${symbol ? icon(symbol) : ""}${esc(label)}</button>`
export const empty = (key, title, lead) => `<div class="card quiet"><div class="symbol lg">${icon(key)}</div>
  <h3>${esc(title)}</h3><p>${esc(lead)}</p></div>`
export const fold = (id, title, html) => `<details id="${esc(id)}" class="card fold"><summary>${esc(title)}</summary><div>${html}</div></details>`

let timer
export function toast(message, error=false) {
  const box = $("#toast")
  box.textContent = message
  box.className = error ? "error" : ""
  box.hidden = false
  clearTimeout(timer)
  timer = setTimeout(() => {box.hidden = true}, error ? 6400 : 3600)
}
export async function api(endpoint, data) {
  const options = {headers:{"X-Bulonator":"1"}, credentials:"same-origin", cache:"no-store", redirect:"manual"}
  if (data !== undefined) {
    options.method = "POST"
    if (data instanceof FormData) options.body = data
    else {
      options.headers["Content-Type"] = "application/json"
      options.body = JSON.stringify(data)
    }
  }
  let response
  try { response = await fetch("/panel/" + endpoint, options) }
  catch { throw Error("No se pudo contactar con el panel. Comprueba la conexión e inténtalo otra vez.") }
  if (response.type === "opaqueredirect" || response.status === 401 && endpoint !== "vincular") {
    throw Error("La sesión ha caducado. Recarga la página para volver a entrar.")
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) throw Error(body?.error || (response.status === 413 ?
      "El conjunto de archivos supera los 80 MB." : "No se pudo completar la operación. Revisa los datos e inténtalo de nuevo."))
  return body
}

export function modal(title, content, accept, fn, danger=false, setup) {
  const dialog = $("#dialog")
  $("#modal-title").textContent = title
  $("#modal-body").innerHTML = content
  $("#modal-actions").innerHTML = button("close", "Cancelar") +
    button("confirm", accept, "", danger ? "primary danger" : "primary")
  const close = () => dialog.close()
  $("#close").onclick = close
  $("#modal-actions button").onclick = close
  const confirm = $('#modal-actions button[data-action="confirm"]')
  confirm.onclick = async () => {
    confirm.disabled = true
    try {
      if (await fn() !== false) close()
    } catch (e) {
      $("#modal-body .modal-error")?.remove()
      const notice = document.createElement("p")
      notice.className = "modal-error danger space"
      notice.setAttribute("role","alert")
      notice.textContent = e.message
      $("#modal-body").append(notice)
    } finally {confirm.disabled = false}
  }
  dialog.showModal()
  setup?.(confirm)
}
export function question(title, explanation, accept, fn, danger=false) {
  modal(title, `<p>${esc(explanation)}</p>`, accept, fn, danger)
}

export async function copy(value) {
  try {
    await navigator.clipboard.writeText(value)
    toast("Respuesta copiada")
  } catch {
    const text = $("#reply")
    if (!text) return
    const range = document.createRange()
    range.selectNodeContents(text)
    window.getSelection().removeAllRanges()
    window.getSelection().addRange(range)
    toast("Texto seleccionado. Utiliza Copiar en el menú del dispositivo.")
  }
}
