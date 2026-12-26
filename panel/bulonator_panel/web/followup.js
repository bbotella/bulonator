import {$, api, button, esc, icon, modal} from "./ui.js"

const resource = (job,name) => `/panel/casos/${job.id}/exportar/${name}?attempt=${job.viewing}`

export function exportsFor(job) {
  return `<div class="row actions exports">
    ${button("poster","Crear imagen","photo")}
    <a class="button secondary" href="${resource(job,"informe.pdf")}" download="bulonator-informe.pdf">${icon("doc")}Descargar PDF</a>
  </div>`
}

export function previewCard(job) {
  const title = "Imagen para compartir"
  const waiting = `<p id="card-status" role="status">Preparando la imagen…</p>`
  let file, link
  const stop = new AbortController()
  modal(title, waiting, "Enviar imagen…", async () => {
    try { await navigator.share({files:[file]}) }
    catch (error) {
      if (error.name !== "AbortError") throw Error("No se pudo enviar. Puedes guardar el PNG y adjuntarlo en WhatsApp.")
    }
    return false
  }, false, async confirm => {
    const body = $("#modal-body")
    const close = $('#modal-actions button[data-action="close"]')
    close.textContent = "Volver"
    confirm.hidden = true
    $("#dialog").addEventListener("close", () => {
      stop.abort()
      if (link) URL.revokeObjectURL(link)
    }, {once:true})
    try {
      const result = await fetch(resource(job,"tarjeta.png"),{cache:"no-store",redirect:"error",signal:stop.signal})
      if (!result.ok || result.headers.get("content-type") !== "image/png") {
        const problem = await result.json().catch(()=>null)
        throw Error(problem?.error || "No se pudo abrir la imagen. Revisa la sesión y vuelve a intentarlo.")
      }
      const blob = await result.blob()
      if (stop.signal.aborted) return
      link = URL.createObjectURL(blob)
      body.innerHTML = `<img class="poster" src="${link}" alt="${esc(job.report.calificacion + '. ' + job.report.titular)}">
        <p class="small space">Revisa la imagen antes de enviarla. Solo incluye una fuente pública y el caso sigue siendo privado.</p>`
      const download = document.createElement("a")
      download.textContent = "Guardar PNG"
      download.href = link
      download.download = "bulonator.png"
      download.className = "button primary"
      confirm.before(download)
      // Crear el archivo antes del toque mantiene la activación del usuario en el menú de iOS.
      if (window.File && navigator.share && navigator.canShare) {
        file = new File([blob],download.download,{type:blob.type})
        if (navigator.canShare({files:[file]})) {
          confirm.hidden = false
          download.className = "button secondary"
        }
      }
    } catch (error) {
      if (stop.signal.aborted) return
      const message = $("#card-status")
      if (message) {
        message.className = "danger"
        message.textContent = error.message
      }
    }
  })
}

export function followup(job, plan) {
  let request
  const endpoint = `casos/${job.id}/responder?attempt=${job.viewing}`
  modal("Me han contestado",`<div class="previous"><small>Sobre el informe anterior</small>
    <strong>${esc(job.report.titular)}</strong></div>
    <label for="objection">¿Qué te han respondido?</label>
    <textarea id="objection" rows="4" maxlength="20000" placeholder="Pega la respuesta tal como la recibiste…"></textarea>
    <label for="objection-link">Enlace <small>Opcional</small></label>
    <input id="objection-link" type="url" autocomplete="off" placeholder="https://…">
    <label for="objection-files">Adjuntar pruebas <small>Hasta 4 archivos y 80 MB</small></label>
    <input id="objection-files" type="file" accept="image/*,video/*,audio/*,application/pdf,.opus,.ogg,.m4a,.heic,.webm,.mov" multiple>
    <p class="small space">Se abrirá un nuevo caso privado con un extracto del anterior y sus fuentes.
    Tendrá su propia auditoría y consumirá cuota de Claude ${esc(plan)}. Borra nombres y teléfonos antes de enviar.</p>`,
    "Comprobar respuesta",async () => {
      const payload = new FormData()
      const text = $("#objection").value.trim()
      const url = $("#objection-link").value.trim()
      const files = [...$("#objection-files").files]
      if (!text && !url && !files.length) throw Error("Pega la respuesta o añade una captura, un enlace u otro archivo.")
      if (files.length > 4 || files.reduce((total, f) => total + f.size, 0) > 80 * 1024 * 1024)
        throw Error("Adjunta como máximo cuatro archivos y 80 MB en total.")
      request ||= crypto.randomUUID()
      payload.set("request",request)
      payload.set("text",text)
      payload.set("url",url)
      for (const file of files) payload.append("file",file,"adjunto")
      const fields = [...document.querySelectorAll("#modal-body input, #modal-body textarea")]
      fields.forEach(el=>{el.disabled=true})
      try {
        const next = await api(endpoint,payload)
        location.hash = "caso/" + next.id
      } finally { fields.forEach(el=>{el.disabled=false}) }
    }, false, () => {
      for (const field of document.querySelectorAll("#modal-body input, #modal-body textarea"))
        field.oninput = () => { request = "" }
      $("#objection").focus()
    })
}
