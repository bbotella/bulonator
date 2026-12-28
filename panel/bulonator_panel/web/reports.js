import {exportsFor} from "./followup.js"
import {esc, icon, kindIcon, date, day, button, size, fold, empty} from "./ui.js"

const labels = {
  cola:"En cola", trabajando:"Investigando", cancelando:"Cancelando", cancelado:"Cancelado",
  sesion:"Falta la sesión", permisos:"Revisar permisos", confirmacion:"En pausa", cuota:"Cuota agotada",
  coincidencia:"Posible coincidencia", contexto:"Falta contexto", revision:"Sin veredicto", error:"Error de ejecución",
  interrumpido:"Interrumpido", listo:"Comprobado",
  FALSO:"Es un bulo", VERDADERO:"Es verdad", CONTEXTO:"Necesita contexto", ALERTA:"Hay motivos para dudar",
  "NO VERIFICABLE":"No se puede comprobar", "SIN VEREDICTO":"Sin veredicto"
}
const tones = {
  coincidencia:"info", trabajando:"info", listo:"good", error:"bad", contexto:"warn", cuota:"warn", revision:"warn",
  sesion:"warn", permisos:"warn", FALSO:"bad", VERDADERO:"good", ALERTA:"warn", CONTEXTO:"info",
  "SIN VEREDICTO":"warn", "NO VERIFICABLE":"info"
}
export const pending = state => ["cola","trabajando","cancelando"].includes(state)
export const paused = state => ["sesion","permisos","cuota","confirmacion"].includes(state)
export const resultLabel = job => labels[job.verdict || job.state] || ""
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

function proof(ev) {
  const host = new URL(ev.url).hostname.replace(/^www\./,"")
  return `<article class="proof">
    <a class="source" href="${esc(ev.enlace)}" target="_blank" rel="noopener noreferrer nofollow">
      <span class="grow"><b>${ev.n ? "["+esc(ev.n)+"] " : ""}${esc(host)}${ev.primaria ? " · Fuente primaria" : ""}</b><small>${esc(ev.ubicacion || "Abrir fuente original")}</small></span>${icon("open")}
    </a>
    <blockquote>«${esc(ev.cita)}»</blockquote>
    ${ev.demuestra ? `<p><b>Qué demuestra</b> ${esc(clean(ev.demuestra))}</p>` : ""}
    ${ev.limite ? `<p><b>Qué no demuestra</b> ${esc(clean(ev.limite))}</p>` : ""}
    <small>Fuente reabierta el ${esc(new Date(ev.fecha).toLocaleDateString("es-ES"))}</small>
  </article>`
}

function claimView(job) {
  const items = [...job.report.afirmaciones,...job.report.multimedia]
  if (!items.length) return ""
  const cards = items.map((item,i) => {
    const matches = (item.pruebas || item.evidencias || []).map(id=>job.evidence?.[id]).filter(ev=>ev?.url)
    const more = matches.length - 1
    const details = matches.length ? proof(matches[0]) + (more > 0 ?
      `<details class="other-proofs" id="more-${i}"><summary>${more===1 ? "Ver otra prueba" : "Ver "+more+" pruebas más"}</summary>
        ${matches.slice(1).map(proof).join("")}</details>` : "") :
      `<p class="small">No consta una cita pública reproducible para esta afirmación. Consulta el informe completo y sus límites.</p>`
    return `<details class="card fold claim" id="claim-${i}"><summary><span>
      <small>${esc(labels[item.valoracion] || item.valoracion || item.veredicto || item.calificacion || "Sin calificación")}</small>
      ${esc(clean(item.texto || item.descripcion))}<span class="trace">${icon("search")}¿Dónde está la prueba?</span>
      </span></summary><div>${details}</div></details>`
  })
  const previews = (job.previews || []).map(id=>{
    const alt = id==="web" ? "Captura de la página recibida" :
      (job.extracts?.find(m=>m.id===id)?.tipo==="Vídeo" ? "Fotograma" : "Imagen recibida") + " · " + id
    return `<figure><img loading="lazy" src="/panel/casos/${job.id}/vista/${esc(id)}?attempt=${job.viewing}" alt="${esc(alt)}">
      <figcaption class="small">${esc(alt)}</figcaption></figure>`
  })
  const original = previews.length ? fold("visual","Ver captura original",
    `<p class="small gap">Solo tú ves estas vistas previas durante siete días. Muestran lo recibido y pueden estar incompletas.</p>
    <div class="originals">${previews.join("")}</div>`) : ""
  return `<h2 class="section-title">Afirmaciones y pruebas</h2>${cards.join("")}${original}`
}

function previous(job) {
  const prior = job.input.previous
  if (!prior) return ""
  const parent = job.thread?.parent
  return `<aside class="card previous">
    <div class="row between wrap"><b>Informe anterior</b>${badge(prior.calificacion)}</div>
    <p>${esc(clean(prior.titular))}</p>
    ${parent ? `<a href="#caso/${parent.id}/${parent.attempt}">Ver el informe original</a>` :
    `<small>El caso original ya no está disponible.</small>`}
    <details id="prior"><summary>Ver el resumen y la réplica</summary>
      <p>${esc(clean(prior.resumen))}</p>${textLine("Respuesta recibida",job.input.text)}
      ${textLine("Nuevo enlace",job.input.url)}</details>
  </aside>`
}

function conclusion(grade, headline, text, meta="") {
  const symbol = ({FALSO:"x",VERDADERO:"check",CONTEXTO:"bulb",ALERTA:"search"})[grade] || "search"
  return `<section class="card conclusion">
    <div class="row heading-result">
      <span class="symbol ${tones[grade] || "warn"}">${icon(symbol)}</span>
      <h1>${esc(labels[grade] || "Sin veredicto")}</h1>
    </div>
    <p class="lead">${esc(headline)}</p>
    ${text}${meta}
  </section>`
}

const formats = {familiar:"Familiar", directa:"Directa", detallada:"Detallada"}

export function replyChoices(r) {
  if (!r?.compartible || r.solo_informe || !r.respuesta) return []
  if (!r.respuestas?.familiar || !r.respuestas?.directa) return [["detallada",r.respuesta]]
  return Object.keys(formats).map(key=>[key,key==="detallada" ? r.respuesta : r.respuestas[key]])
}

function pendingReply(job) {
  return `<section class="card reply-pending">
    <h2 class="row">${icon("shield")}El informe está comprobado</h2>
    <p>Falta revisar la respuesta para WhatsApp. De momento solo tú puedes leer el informe.</p>
    ${job.can_resume ? `<div class="actions row">${button("resolve","Resolver lo pendiente","retry","primary")}</div>` : ""}
    </section>`
}

const findings = {
  context:"La imagen coincide con lo que se cuenta",
  misleading:"Se ha usado fuera de contexto", date:"Corresponde a otra fecha",
  edited:"Hay una modificación comprobada", clip:"El recorte cambia el sentido",
  ai:"Hay pruebas de que se generó con IA", possible_ai:"Hay indicios de IA sin confirmar",
  unknown:"No se ha podido confirmar el origen"
}
function seconds(t) {
  if (!Number.isFinite(t)) return ""
  return Math.floor(t/60)+":"+String(Math.floor(t%60)).padStart(2,"0")
}

function visualReview(job) {
  return (job?.inspection || []).map((media,i)=>{
    const ev = media.proofs?.map(key=>job.evidence?.[key]).find(p=>p?.url)
    const pictures = media.pair?.map(({code,time},side)=>{
      const label = (side===0 ? "Lo que recibiste" : "Versión localizada") + (seconds(time) ? " · ≈ "+seconds(time) : "")
      return `<figure><img loading="lazy" src="/panel/casos/${esc(job.id)}/vista/${esc(code)}?attempt=${job.viewing}" alt="${label}"><figcaption>${label}</figcaption></figure>`
    }).join("")
    const pair = pictures ? `<div class="comparison">${pictures}</div>
      <p class="small">${media.identical ? "Los dos archivos son idénticos." :
        media.frames>1 ? "Se han localizado "+esc(media.frames)+" pares de fotogramas parecidos en el mismo orden." :
        "Estas imágenes permiten comparar las dos versiones."}
      ${media.duration?.every(Number.isFinite) ? "Duración de los vídeos, "+seconds(media.duration[0])+" y "+seconds(media.duration[1])+"." : ""}
      El parecido por sí solo no confirma la fecha ni la procedencia. Vistas privadas durante siete días.</p>` : ""
    const cues = [
      media.scenes?.length ? "Cambios de plano cerca de "+media.scenes.map(seconds).join(", ")+". Un cambio de plano también puede ser una transición normal." : "",
      media.markers ? "El archivo menciona herramientas de IA. Esa pista en los metadatos no demuestra que la imagen se haya generado con IA." : "",
      media.manifest ? "Hay una posible credencial de procedencia en el archivo. Su firma no se ha validado aquí." : ""
    ].filter(Boolean).map(s=>`<p class="small">${esc(s)}</p>`).join("")
    const label = media.finding==="context" && media.kind==="Vídeo" ? "El vídeo coincide con lo que se cuenta" :
      findings[media.finding] || media.label
    return `<details class="card fold inspection" id="visual-${i}">
      <summary><span><small>${esc(media.kind)} · ${pictures ? "Comparar las versiones" : "Qué se ha comprobado"}</small>${esc(label)}</span></summary>
      <div>${media.explanation ? `<p>${esc(clean(media.explanation))}</p>` : ""}
      ${pair}${ev ? proof(ev) : ""}${cues}</div></details>`
  }).join("")
}

function report(r, old=false, job=null) {
  const summary = clean(r.resumen).trim()
  const headline = clean(r.titular).trim()
  // Solo enlazar referencias a fuentes que se reabrieron al comprobar el informe.
  const cited = esc(summary).replace(/\[(\d+)\]/g, (ref,n) => {
    const source = r.fuentes.find(s => String(s.n) === n)
    if (!source || !/^https?:\/\//i.test(source.url)) return ref
    return `<a class="citation" href="${esc(source.url)}" target="_blank" rel="noopener noreferrer nofollow"
      aria-label="Abrir fuente ${n} en ${esc(new URL(source.url).hostname)}">${ref}</a>`
  })
  // No cortar una frase ni descartar una salvedad de un informe antiguo.
  const reason = !summary || headline===summary ? "" : summary.length <= 350 ?
    `<p>${cited}</p>` :
    `<details class="explanation" id="reason"><summary>¿Por qué?</summary><p>${cited}</p></details>`
  const limits = r.limitaciones?.length ? `<details class="explanation" id="limits">
    <summary>Qué queda por comprobar</summary><ul>
    ${r.limitaciones.map(t => `<li>${esc(clean(t))}</li>`).join("")}</ul></details>` : ""
  const meta = `<div class="row meta"><span>Confianza ${esc(r.confianza.toLowerCase())}</span>
    <span>Verificado con IA el ${esc(r.fecha.split("-").reverse().join("/"))}</span></div>`
  const claims = r.afirmaciones.map(a => textLine(labels[a.valoracion] || a.valoracion || "Sin calificación",clean(a.texto)))
    .concat(r.multimedia.map(m => textLine(m.veredicto,clean(m.descripcion)))).join("")
  const choices = replyChoices(r)
  const switcher = choices.length > 1 ? `<div class="reply-switch" role="group" aria-label="Estilo de respuesta">
    ${choices.map(([tone],i)=>`<button type="button" aria-pressed="${i===0}" data-action="tone" data-tone="${tone}">${formats[tone]}</button>`).join("")}</div>` : ""
  const reply = r.solo_informe && job && !old ? pendingReply(job) :
    choices.length && !old ? `<section class="card answer">
    <h2>${icon("chat")}Respuesta para WhatsApp</h2>
    ${switcher}<div id="reply" class="literal" aria-live="polite">${esc(choices[0][1])}</div>
    <div class="actions row">${button("copy","Copiar respuesta","copy","primary")}
    ${navigator.share ? button("send","Enviar por…","share") : ""}</div>
    ${job ? exportsFor(job) : ""}</section>` :
    (old ? `<p class="small space">Esta es una versión anterior. Vuelve al caso actual para ver el último resultado.</p>` : "")
  const proofList = (job ? claimView(job) : claims) + sources(r.fuentes)
  const decisive = job?.report?.afirmaciones?.flatMap(a=>a.pruebas || []).map(k=>job.evidence?.[k]).find(e=>e?.url)
  const origin = decisive ? `<details class="decisive" id="decisive"><summary>Ver la prueba en ${esc(new URL(decisive.url).hostname.replace(/^www\./,""))}</summary>${proof(decisive)}</details>` : ""
  return `${conclusion(r.calificacion,headline,reason+limits,meta+origin)}${visualReview(job)}${reply}
    ${job && !old && !r.solo_informe ? `<div class="row actions conversation">${button("followup","Me han contestado","chat","secondary")}</div>` : ""}
    ${proofList ? fold("evidence","Ver pruebas y fuentes",proofList) : ""}
    ${fold("full","Leer el informe completo",`<div class="prose">${r.informe}</div>`)}`
}

export function sharedReport(r) {
  return `<div class="content">${back("compartidos","Compartidos")}${report(r)}</div>`
}

const reviewReasons = new Map([
  ["deadline","El informe no explicaba bien qué días entraban en el plazo. Ese dato puede cambiar la respuesta."],
  ["date","Hay que corregir una fecha del informe antes de sacar una conclusión."],
  ["figure","Hay que revisar una cifra del informe. Puede cambiar la conclusión."],
  ["source","Falta comprobar que una fuente respalda lo que dice el informe."],
  ["quote","Hay que comprobar una cita del informe con el texto original."],
  ["scope","El informe no dejaba claro en qué casos se cumple lo que afirma el mensaje."],
  ["correction","La revisión detectó imprecisiones en el informe. Por eso no hay una respuesta para reenviar."],
  ["rejected","El informe no superó la revisión final. Es mejor no reenviar la noticia hasta comprobarla."]
])

function incomplete(job, old) {
  const reason = reviewReasons.get(job.review_reason) ||
    "La comprobación no se completó. No hay un informe fiable para compartir."
  const expired = job.media_expired && job.input.files.length
  const action = old ? "" : expired ?
    `<p>Para volver a comprobarlo, adjunta los archivos de nuevo.</p>` :
    job.can_resume ? `<div class="actions row">${button("resolve","Resolver lo pendiente","retry","primary")}
      ${button("retry","Empezar de cero","retry","subtle")}</div>` :
    `<div class="actions row">${button("retry","Volver a comprobar","retry","primary")}</div>`
  return conclusion("revision","No hemos podido confirmar si es un bulo.",`<p>${reason}</p>${action}`)
}

const matchReason = {link:"Mismo enlace", message:"Mismo mensaje", file:"Mismo archivo",
  visual:"Imagen parecida", topic:"Texto parecido"}
function matches(job,old) {
  const links = (job.matches || []).map(hit=>`<a class="match" href="#caso/${esc(hit.id)}/${hit.attempt}">
    <span class="row meta">${esc(matchReason[hit.reason] || "Caso anterior")} · ${date(hit.date)}</span>
    <strong>${esc(clean(hit.title))}</strong>
    <span class="row wrap">${badge(hit.verdict)}<span class="small">Veredicto anterior</span></span>
    <span class="small">${hit.caution === "changed" ? "Hay diferencias. La fecha, la leyenda o el contenido pueden cambiar la conclusión. Conviene verificarlo de nuevo." :
      hit.caution === "time" ? "Puede haber quedado desactualizado. Comprueba la fecha antes de reenviarlo." :
      "Revisa si la afirmación y la fecha siguen siendo las mismas."}</span>
    <span class="row open-match">Abrir el informe anterior ${icon("next")}</span></a>`).join("")
  return `<section class="card recall"><div class="eyebrow">En tu bandeja</div>
    <h1 class="title">${links ? "¿Es lo mismo que ya comprobaste?" : "El informe anterior ya no está disponible"}</h1>
    <p>Esta entrada sigue sin verificar. La búsqueda en tu bandeja no ha gastado cuota de Claude.</p>
    ${links}
    ${old || (job.media_expired && job.input.files.length) ? "" :
      `<div class="row actions">${button("verify-new",links ? "Verificar igualmente" : "Verificar","search","primary")}</div>`}
    </section>`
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
  return fold("material","Ver lo que enviaste",textLine("Mensaje",data.text)+textLine("Enlace",data.url)+
    textLine("Contexto y pregunta",data.context)+files+extracts+
    `<p class="small">Recibido el ${date(job.created)}. ${files ? job.media_expired ? "Adjuntos caducados." :
    "Archivos hasta el "+day(job.created+7*86400)+"." : ""} Caso hasta el ${day(job.expires)}.</p>`)
}

function history(job) {
  if (job.history.length < 2) return ""
  return fold("history","Intentos anteriores",job.history.map(h =>
    `<div class="history row between"><div><b>Intento ${h.number} · ${esc(labels[h.state] || h.state)}</b>${h.resumed_from ? `<small>Retomado desde el intento ${h.resumed_from}</small>` : ""}
    <small>${date(h.started)}${h.ended ? " · "+Math.ceil((h.ended-h.started)/60)+" min" : ""}</small>
    <small>${esc(h.version)}</small></div>
    ${h.number !== job.viewing ? `<a href="#caso/${job.id}/${h.number}">Ver</a>` : "Actual"}</div>`
  ).join(""))
}

function technical(job) {
  const notes = job.audit ? `<details id="audit" class="notes"><summary>Notas del revisor</summary>
    <p class="small">Cada ronda es una revisión del borrador. «CAMBIOS» pide corregirlo, «VETO» lo rechaza y «PALANTE» lo aprueba. Estas decisiones solo se refieren al borrador.</p>
    <div class="prose">${job.audit}</div></details>` : ""
  const logs = job.proofs?.length ? `<details id="proofs" class="notes"><summary>Registro de consultas (${job.proofs.length})</summary>
    ${job.proofs.map(row => `<div class="input-line"><b>${esc(new URL(row.url).hostname)}</b>
      <small>${esc(new Date(row.fecha).toLocaleString("es-ES"))} · ${Object.keys(row.coincidencias).length} evidencias</small>
      <a target="_blank" rel="noreferrer noopener" href="${esc(row.url)}">${esc(row.url)}</a>
      <small>SHA-256 · ${esc(row.sha256)}</small></div>`).join("")}</details>` : ""
  return notes || logs ? fold("technical","Detalles técnicos",notes+logs) : ""
}

export function jobView(job, settings) {
  const old = job.viewing !== job.attempt || job.historical
  const state = old ? job.history.find(h=>h.number===job.viewing)?.state : job.state
  const unfinished = state === "revision"
  let body = ""
  if (old) body += `<div class="notebox warn">Intento ${job.viewing}. <a href="#caso/${job.id}">Volver al caso actual</a></div>`
  body += state === "coincidencia" ? matches(job,old) : unfinished ? incomplete(job,old) :
    job.report && state === "listo" ? report(job.report,old,job) :
    old ? empty("time","Sin veredicto","Este intento terminó sin un informe.") : status(job,settings)
  const prior = !old && state !== "listo" && job.history.find(h=>h.state === "listo")
  if (prior) body += `<div class="notebox"><a href="#caso/${esc(job.id)}/${prior.number}">Leer el último informe aprobado</a></div>`
  body += previous(job)
  if (job.thread?.replies?.length) {
    body += `<h2 class="section-title">Respuestas a este informe</h2>${listing(job.thread.replies)}`
  }
  const canShare = job.state === "listo" && job.report && !job.report.solo_informe && settings.guest && !old
  if (canShare && job.shared) {
    body += `<p class="small space">La cuenta invitada puede ver este informe.
      <a href="#informe/${esc(job.shared)}">Ver la copia compartida</a></p>`
  }
  body += original(job) + history(job)
  if (!pending(state)) body += technical(job)
  if (!pending(job.state) && !old) {
    const repeat = !unfinished && state !== "coincidencia" && !paused(job.state) && !(job.media_expired && job.input.files.length)
    body += `<div class="row actions">
      ${repeat ? button("retry",job.state === "contexto" ? "Aportar contexto" : "Nuevo intento","retry",job.state === "contexto" ? "primary" : "secondary") : ""}
      ${button("another","Cambiar archivos","attach")}
      ${button("delete","Borrar","trash","subtle danger")}</div>`
  }
  const sharing = canShare ?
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
