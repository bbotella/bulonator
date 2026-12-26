import {esc, icon, kindIcon, date, day, button, size, fold, empty} from "./ui.js"

const labels = {
  cola:"En cola", trabajando:"Investigando", cancelando:"Cancelando", cancelado:"Cancelado",
  sesion:"Falta la sesión", permisos:"Revisar permisos", confirmacion:"En pausa", cuota:"Cuota agotada",
  contexto:"Falta contexto", revision:"Requiere revisión", error:"Error de ejecución",
  interrumpido:"Interrumpido", listo:"Verificado"
}
const tones = {
  trabajando:"info", listo:"good", error:"bad", contexto:"warn", cuota:"warn", revision:"warn",
  sesion:"warn", permisos:"warn", FALSO:"bad", VERDADERO:"good", ALERTA:"warn", CONTEXTO:"info"
}
export const pending = state => ["cola","trabajando","cancelando"].includes(state)
export const paused = state => ["sesion","permisos","cuota","confirmacion"].includes(state)
const badge = value => `<span class="badge ${tones[value] || ""}">${esc(labels[value] || value)}</span>`
const textLine = (title, text) => text ? `<div class="input-line"><small>${esc(title)}</small><div class="literal">${esc(text)}</div></div>` : ""
const back = (hash, text) => `<a class="back" href="#${hash}">${icon("back")}${esc(text)}</a>`
const clean = value => String(value || "").replaceAll("**","").replace(/[\x60_]/g,"")
const title = job => job.title === job.kind ? ({Imagen:"Imagen adjunta", Vídeo:"Vídeo adjunto",
  Audio:"Nota de voz", Documento:"Documento adjunto"})[job.kind] || job.title : job.title

export function listing(jobs, shared=false) {
  if (!jobs.length) return shared ?
    empty("people", "Sin informes compartidos", "Los informes elegidos por el propietario aparecerán aquí.") :
    empty("inbox","Tu bandeja está vacía","Aquí verás cómo avanzan tus verificaciones y podrás recuperar los informes.")
  return `<div class="card list">${jobs.map(j =>
    `<a class="item" href="#${shared ? "informe" : "caso"}/${esc(j.id)}">
      <span class="symbol">${kindIcon(j.kind)}</span>
      <span class="grow"><strong>${esc(clean(title(j)))}</strong>
        <span class="row meta">${badge(j.verdict || j.state)}<span>${date(j.created)}</span></span>
      </span>${icon("next")}</a>`).join("")}</div>`
}

function sources(items) {
  if (!items.length) return ""
  const rows = items.map(item => {
    const site = new URL(item.url).hostname.replace(/^www\./,"")
    const label = clean(item.referencia.split(item.url)[0]).trim().replace(/[:.·,–—\s<]+$/,"")
    return `<a class="source" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer nofollow">
      <span class="num">[${esc(item.n)}]</span><span class="grow"><b>${esc(label || site)}</b>
      <small>${esc(site)}${item.tipo ? " · " + esc(item.tipo) : ""}</small></span>${icon("open")}</a>`
  })
  return `<h2 class="section-title">Fuentes consultadas</h2><div class="card sources">${rows.slice(0,3).join("")}</div>
    ${rows.length > 3 ? fold("remaining","Ver las otras "+(rows.length-3)+" fuentes",rows.slice(3).join("")) : ""}`
}

function report(r, old=false) {
  const limits = r.limitaciones?.length ? `<div class="aside"><b>Lo que queda por comprobar</b><ul>
    ${r.limitaciones.map(t => `<li>${esc(clean(t))}</li>`).join("")}</ul></div>` : ""
  const claims = r.afirmaciones.map(a => textLine(a.id + " · " + (a.valoracion || "Sin calificación"),clean(a.texto)))
    .concat(r.multimedia.map(m => textLine(m.id + " · " + m.veredicto,clean(m.descripcion)))).join("")
  const reply = r.compartible && !old ? `<section class="card answer">
    <h2>${icon("chat")}Respuesta para WhatsApp</h2>
    <div id="reply" class="literal">${esc(r.respuesta)}</div>
    <div class="actions row">${button("copy","Copiar respuesta","copy","primary")}
    ${navigator.share ? button("send","Enviar por…","share") : ""}</div></section>` :
    `<div class="card quiet">${old ? "Estás viendo una versión anterior. Vuelve al último intento para copiar la respuesta." :
    "No hay una conclusión verificable que reenviar. Revisa las limitaciones o añade contexto."}</div>`
  return `<section class="card report">
    <div class="row meta">${badge(r.calificacion)}<span>Confianza ${esc(r.confianza.toLowerCase())}</span>
    <span>${esc(r.fecha.split("-").reverse().join("/"))}</span></div>
    <h1 class="title">${esc(clean(r.titular))}</h1>
    ${r.compartible && !old ? button("reply","Ir a la respuesta","chat","subtle gap") : ""}
    <p>${esc(clean(r.resumen))}</p>${limits}
    <div class="row small space">${icon("shield")}Verificación con IA · ${r.rondas === 1 ? "Una ronda de auditoría" : r.rondas + " rondas de auditoría"}</div>
  </section>${reply}
  ${sources(r.fuentes)}
  ${claims ? fold("claims","Por afirmación",claims) : ""}
  ${fold("full","Informe completo",`<div class="prose">${r.informe}</div>`)}`
}

export function sharedReport(r) {
  return `<div class="content">${back("compartidos","Compartidos")}${report(r)}</div>`
}

function status(job, settings) {
  const active = pending(job.state)
  const title = job.state === "trabajando" ? job.phase : labels[job.state]
  let description = job.detail
  if (active) description = job.state === "cancelando" ? "Deteniendo los procesos de este caso." :
    job.state === "cola" && settings.pause ? settings.notice :
    settings.online === false ? "El caso está guardado. La cola se reanudará al conectarse el Mac." :
    "Puedes cerrar el panel. El Mac seguirá trabajando y guardará el resultado aquí."
  if (job.state === "cancelado") description = "Puedes iniciar otro intento cuando quieras."
  const controls = active || paused(job.state) ? (job.state !== "cancelando" ? button("cancel","Cancelar caso","x") : "") : ""
  return `<section class="card">
    <div class="row stage">${active ? '<span class="pulse"></span>' : icon("inbox")}<b>${esc(title)}</b></div>
    <h1 class="title">${esc(job.state === "contexto" ? description : clean(job.title))}</h1>
    ${job.state === "contexto" ? "" : `<p>${esc(description)}</p>`}
    ${controls ? `<div class="row actions">${controls}</div>` : ""}
  </section>`
}

function original(job) {
  const data = job.input
  const files = data.files.map((file,i) =>
     `<span class="row input-line">${kindIcon(file.kind)}Adjunto ${i+1} · ${esc(file.kind)} · ${size(file.size)}</span>`).join("")
  const extracts = (job.extracts || []).map(m =>
     textLine(m.id + " · Transcripción automática, puede contener errores",m.transcripcion_automatica) +
     textLine(m.id + " · Limitación",m.limitacion)).join("")
  return fold("material","Material recibido",textLine("Mensaje",data.text)+textLine("Enlace",data.url)+
    textLine("Contexto y pregunta",data.context)+files+extracts+
    `<p class="small">Recibido el ${date(job.created)}. ${files ? job.media_expired ? "Adjuntos caducados." :
    "Archivos hasta el "+day(job.created+7*86400)+"." : ""} Caso hasta el ${day(job.expires)}.</p>`)
}

function history(job) {
  if (!job.history.length) return ""
  return fold("history","Historial de intentos",job.history.map(h =>
    `<div class="history row between"><div><b>Intento ${h.number} · ${esc(labels[h.state] || h.state)}</b>
    <small>${date(h.started)}${h.ended ? " · "+Math.ceil((h.ended-h.started)/60)+" min" : ""}</small>
    <small>${esc(h.version)}</small></div>
    ${h.number !== job.viewing ? `<a href="#caso/${job.id}/${h.number}">Ver</a>` : "Actual"}</div>`
  ).join(""))
}

export function jobView(job, settings) {
  const old = job.viewing !== job.attempt
  let body = ""
  if (old) body += `<div class="notebox warn">Intento ${job.viewing}. <a href="#caso/${job.id}">Volver al caso actual</a></div>`
  body += job.report && (old || job.state === "listo") ? report(job.report,old) :
    old ? empty("time","Sin informe entregable","Este intento no produjo un informe aprobado.") : status(job,settings)
  if (job.state === "listo" && settings.guest && !old) {
    body += `<div class="card"><h3>${job.shared ? "Compartido en el panel" : "Solo tú puedes ver este caso"}</h3>
      <p class="small space">${job.shared ? "La cuenta invitada puede consultar este informe." :
       "Tú decides si das acceso al informe desde el panel."}</p>
      <div class="actions row">${job.shared ? `<a class="button secondary" href="#informe/${job.shared}">Ver informe compartido</a>` +
       button("unshare","Retirar acceso","x","secondary danger") : button("publish","Compartir","people")}</div></div>`
  }
  if (job.audit) body += fold("audit","Auditoría editorial",`<div class="prose">${job.audit}</div>`)
  if (job.proofs?.length) body += fold("proofs","Registro de reaperturas ("+job.proofs.length+")",
      job.proofs.map(row => `<div class="input-line"><b>${esc(new URL(row.url).hostname)}</b>
       <small>${esc(new Date(row.fecha).toLocaleString("es-ES"))} · ${Object.keys(row.coincidencias).length} evidencias</small>
       <a target="_blank" rel="noreferrer noopener" href="${esc(row.url)}">${esc(row.url)}</a>
       <small>SHA-256 · ${esc(row.sha256)}</small></div>`).join(""))
  body += original(job) + history(job)
  if (!pending(job.state) && !old) {
    const repeat = !paused(job.state) && !(job.media_expired && job.input.files.length)
    body += `<div class="row actions">
      ${repeat ? button("retry",job.state === "contexto" ? "Aportar contexto" : "Nuevo intento","retry",job.state === "contexto" ? "primary" : "secondary") : ""}
      ${button("another","Cambiar archivos","attach")}
      ${button("delete","Borrar","trash","subtle danger")}</div>`
  }
  const sharing = job.state === "listo" && settings.guest && !old ?
    (job.shared ? button("unshare","Retirar acceso","people","subtle") : button("publish","Compartir","people","subtle")) : ""
  return `<div class="content"><div class="row between gap">${back("bandeja","Bandeja")}${sharing}</div>${body}</div>`
}

export function proposalView(rows, owner) {
  if (!rows.length) return empty("chat","Sin propuestas",owner ?
    "Las propuestas privadas aparecerán aquí. No se envían a Claude." : "Tus propuestas privadas aparecerán aquí durante siete días.")
  return rows.map(p => {
    const data = p.input
    return `<article class="card" data-proposal="${esc(p.id)}">
      <div class="row gap wrap"><span class="symbol">${kindIcon(data.kind)}</span>
      <span class="grow"><b>${esc(data.kind)}</b><small class="block">${date(p.created)} · Se borra el ${day(p.expires)}</small></span>
      <span class="badge ${p.seen ? "" : "info"}">${p.seen ? "Leída" : "Pendiente"}</span></div>
      ${textLine("Mensaje",data.text)}${textLine("Enlace",data.url)}${textLine("Pregunta",data.context)}
      ${data.files.map((f,i)=>`<a href="/panel/propuestas/${p.id}/adjunto/${i+1}" class="button secondary" download>
      ${icon("attach")}Descargar ${esc(f.kind.toLowerCase())} · ${size(f.size)}</a>`).join("")}
      <div class="row actions">${owner && !p.seen ? button("read","Marcar como leída","check") : ""}
      ${button("remove","Borrar propuesta","trash","subtle danger")}</div></article>`
  }).join("")
}
