import {$, esc, api, icon, button, modal, question, toast, copy, validId} from "./ui.js"
import {compose, prefill} from "./compose.js"
import {followup, previewCard} from "./followup.js"
import {jobView, listing, sharedReport, proposalView, pending, resultLabel, replyChoices} from "./reports.js"

let user, job, report, list = [], page = "", timer, generation = 0, signature = "", actionBusy = false
const main = $("#page"), home = $("#home")
document.querySelectorAll("i[data-icon]").forEach(el => {el.outerHTML = icon(el.dataset.icon)})
const owner = () => user.role === "owner"
const privateMac = () => user.via === "mac"
const guest = () => user.role === "guest"
const tones = {familiar:"Familiar", directa:"Directa", detallada:"Detallada"}
function chooseReply(tone) {
  const choice = replyChoices(report).find(([key])=>key===tone)
  if (!choice || !$("#reply")) return
  for (const control of main.querySelectorAll("[data-tone]"))
    control.setAttribute("aria-pressed", String(control.dataset.tone===tone))
  $("#reply").textContent = choice[1]
}
const nav = (id, label, name, count=0) => {
  const active = page === id || (id === "bandeja" && page === "caso") ||
    (id === "compartidos" && page === "informe") || (id === "inicio" && page === "pegar")
  return `<a href="#${id}" class="${active ? "active" : ""}" ${active ? 'aria-current="page"' : ""}>
    ${icon(name)}${label}${count ? `<span class="count">${count}</span>` : ""}</a>`
}
const setting = (title, value, control="") =>
  `<div class="setting"><div><h3>${esc(title)}</h3><p>${esc(value)}</p></div>${control}</div>`
const heading = (title, action="") => `<div class="heading row between"><h1>${esc(title)}</h1>${action}</div>`
const start = label => `<a class="button primary" href="#inicio">${icon("plus")}${esc(label)}</a>`
function pairScreen() {
  $("#nav").innerHTML = $("#account").innerHTML = ""
  $("#alert").hidden = home.hidden = true
  main.hidden = false
  main.innerHTML = `<div class="card slim">
    <div class="symbol lg">${icon("shield")}</div><h1>Vincular dispositivo</h1>
    <p>En el Mac, abre Bulonator en 127.0.0.1, entra en Ajustes y elige «Generar código».</p>
    <form class="space" id="pair"><label for="paircode">Código de ocho dígitos</label>
      <input id="paircode" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{8}" maxlength="8" placeholder="00000000">
      <button class="primary wide space">Vincular</button></form>
    <p class="small space">Solo para dispositivos personales. El acceso dura 30 días y se puede revocar desde el Mac.</p>
  </div>`
  $("#pair").onsubmit = async e => {
    e.preventDefault()
    const btn = $("#pair button")
    btn.disabled = true
    try {
      await api("vincular",{code:$("#paircode").value})
      refresh(true)
    } catch (e) {toast(e.message,true)}
    finally {btn.disabled = false}
  }
}

function header(proposals) {
  const available = !!user.guest || guest()
  $("#nav").innerHTML = nav("inicio",owner() ? "Verificar" : "Proponer",owner() ? "search" : "plus") +
    (owner() ? nav("bandeja","Bandeja","inbox") : "") +
    (available ? nav("propuestas","Propuestas","chat",owner() ? proposals.filter(p => !p.seen).length : 0) +
      nav("compartidos","Compartidos","people") : "")
  $("#account").innerHTML = `<span class="privacyTag">${icon("shield")}${owner() ? "Privado" : "Invitado"}</span>
    <a class="button square" href="#ajustes" title="Ajustes" aria-label="Ajustes">${icon("gear")}</a>`
  const notification = $("#alert")
  notification.hidden = !user.pause && user.online !== false
  if (user.pause) {
    const confirmation = user.pause === "confirmacion"
    const action = confirmation ? (privateMac() ? button("enable","Confirmar en el Mac","","secondary") :
       "<p>Confírmalo desde la dirección local del Mac.</p>") : button("resume","Reanudar la cola","retry","secondary")
    notification.innerHTML = `<b>Verificaciones en pausa</b><div>${esc(user.notice)}</div>${action}`
  } else if (user.online === false) {
    notification.innerHTML = "<b>El Mac está desconectado</b>Los casos nuevos quedarán en cola hasta que vuelva a conectarse. Puedes consultar los informes y recibir propuestas."
  }
}

function settings() {
  const logout = user.via === "cloud" ?
    '<a class="button secondary" href="/cdn-cgi/access/logout">Cerrar sesión</a>' :
    user.via === "home" ? button("logout","Desvincular","x") : ""
  const mode = ({cloud:"Cloudflare Access",home:"Red privada · Dispositivo vinculado",mac:"Sesión local del Mac"})[user.via]
  if (guest()) return `<div class="content">${heading("Ajustes")}<div class="card">
    <h2>Acceso de invitado</h2>${setting("Sesión",mode,logout)}
    ${setting("Propuestas","Puedes enviar material al propietario para que lo lea. Ninguna propuesta inicia una investigación. Se elimina a los siete días.")}
    ${setting("Informes","Puedes consultar los informes que el propietario comparta contigo mientras tengas acceso.")}
    </div></div>`
  const usage = '<a class="button secondary" rel="noopener noreferrer" target="_blank" href="https://claude.ai/settings/usage">Consultar uso</a>'
  const billing = privateMac() ? (user.confirmed ? button("disable","Pausar") : button("enable","Confirmar")) : ""
  const devices = privateMac() && user.home ? `<div class="card">
    <h2>Dispositivos vinculados</h2>
    <p class="space">Abre <a target="_blank" rel="noreferrer" href="${esc(user.home)}">${esc(user.home)}</a> desde la red privada. Introduce el código que generes aquí.</p>
    <div id="pair-result" role="status"></div>
    <div class="actions row">${button("code","Generar código","plus","primary")}${button("revoke","Revocar dispositivos","","secondary danger")}</div>
    <p class="small space">El código sirve una vez durante cinco minutos. Las sesiones de Cloudflare se gestionan por separado.</p>
    </div>` : ""
  const shortcut = user.shortcut ? `<a class="button secondary" href="/atajo.shortcut">${icon("share")}Instalar atajo</a>` : ""
  return `<div class="content">${heading("Ajustes")}<div class="card">
    <h2>Tu acceso</h2>${setting("Propietario",mode,logout)}
    ${user.cloud ? setting("Acceso desde Internet",user.cloud+" · Solo tu cuenta puede iniciar verificaciones. La cuenta invitada puede enviarte propuestas privadas y ver los informes que compartas.") : ""}
    ${setting("Desde el iPhone","Abre el panel en Safari y elige Compartir → Añadir a pantalla de inicio. Puedes pegar un mensaje o adjuntar una captura." + (user.shortcut ? " El atajo copia el texto, enlace o imagen en el dispositivo y abre el panel. Pulsa Pegar y revisa el contenido antes de enviarlo." : ""),shortcut)}
    </div>${devices}
    <div class="card"><h2>Investigación</h2>
    ${setting("Claude Code · "+user.plan,(user.online ? user.engine : "Mac desconectado")+" · Cada investigación usa tu cuota de Claude.",usage)}
    ${setting("Modelo de verificación", user.model === "claude-opus-5-6" ? "Opus 5.6 para investigar, corregir y revisar." : user.model || "Según la sesión")}
    ${setting("Créditos de uso",user.confirmed ? "Has confirmado que están desactivados. El panel no puede comprobar si cambias ese ajuste en Claude." :
      "Falta tu confirmación en el Mac. La cola está detenida.",billing)}
    ${setting("Procesamiento local",user.online === false ? "Pendiente de conexión con el Mac" : (user.audio ? "Modelo de voz disponible" : "Falta el modelo de voz")+" · "+
      (user.browser ? "Navegador instalado" : "Falta Chromium"))}</div>
    <div class="card"><h2>Privacidad</h2>
    ${setting("Coincidencias","Buscamos mensajes, enlaces y archivos parecidos entre tus informes aprobados. Si encontramos uno, tú decides si quieres investigar de nuevo. Esta búsqueda es local.")}
    ${setting("Qué sale del Mac","Claude recibe el texto, las imágenes y las transcripciones necesarias. La investigación puede realizar búsquedas y abrir fuentes públicas. No tiene acceso a tus chats.")}
    ${setting("Conservación","Las propuestas, los adjuntos y los derivados multimedia duran siete días. Los textos, informes y pruebas se conservan treinta días. Puedes borrarlos antes.")}
    ${setting("Al compartir","Se muestra el informe revisado con sus fuentes y las respuestas disponibles. Las comparaciones de imágenes quedan en privado. Comprueba los datos antes de dar acceso. Retirarlo no borra copias que alguien ya haya hecho.")}
    </div></div>`
}

function showList() {
  const term = $("#find").value.toLocaleLowerCase("es").trim()
  const filter = $("#filter").value
  const rows = list.filter(j => [j.title,j.kind,j.verdict,resultLabel(j)].join(" ").toLocaleLowerCase("es").includes(term) &&
    (!filter || filter === "done" && j.state === "listo" || filter === "active" && pending(j.state) ||
    filter === "other" && j.state !== "listo" && !pending(j.state)))
  $("#rows").innerHTML = !rows.length && list.length ?
    '<div class="card quiet">No hay resultados con esos filtros.</div>' : listing(rows)
}

function openList() {
  main.innerHTML = `<div class="content">${heading("Bandeja",start("Nueva verificación"))}
    <div class="row filters"><input type="search" id="find" placeholder="Buscar en tu bandeja" aria-label="Buscar en tu bandeja">
      <select id="filter" aria-label="Estado"><option value="">Todos</option><option value="active">En curso</option>
      <option value="done">Verificados</option><option value="other">Otros</option></select></div>
      <div id="rows"></div></div>`
  $("#find").oninput = $("#filter").onchange = showList
  showList()
}

function newScreen() {
  compose(user)
  $("#recent").innerHTML = `<div class="row between"><h2>${guest() ? "Compartidos contigo" : "Recientes"}</h2>
    <a class="button linkbtn" href="#${guest() ? "compartidos" : "bandeja"}">Ver todos ${icon("next")}</a></div>
    ${listing(list.slice(0,4),guest())}
    <div class="tip">${icon(guest() ? "shield" : "bulb")}<span>
    ${guest() ? "<b>Una bandeja privada</b>El propietario lee tus propuestas y elige qué informes comparte contigo." :
    "<b>La leyenda también cuenta</b>Un vídeo real puede circular con una fecha falsa. Incluye la frase que lo acompañaba para comprobar la afirmación concreta."}
    </span></div>`
}

async function refresh(navigate=false) {
  clearTimeout(timer)
  const run = ++generation
  let [target,id,num] = location.hash.slice(1).split("/")
  target ||= "inicio"
  if (navigate) {
    window.scrollTo(0,0)
    if ($("#dialog").open) $("#dialog").close()
    signature = ""
  }
  try {
    const status = await api("estado")
    if (run !== generation) return
    if (user && user.role !== status.role && user.role !== "pairing") return location.reload()
    user = status
    if (user.role === "pairing") return pairScreen()
    if (!["inicio","pegar","bandeja","ajustes","propuestas","caso","compartidos","informe"].includes(target) ||
        (guest() && ["bandeja","caso"].includes(target))) target = "inicio"
    if (["caso","informe"].includes(target) && !validId(id)) target="inicio"
    const isHome = ["inicio","pegar"].includes(target)
    const endpoint = isHome ? (guest() ? "compartidos" : "casos") :
      target === "bandeja" ? "casos" :
      target === "caso" ? "casos/" + id + (/^\d{1,5}$/.test(num) ? "?attempt=" + num : "") :
      target === "informe" ? "compartidos/" + id :
      target === "compartidos" ? "compartidos" : ""
    const [data,proposals] = await Promise.all([endpoint ? api(endpoint) : null,
      (user.guest || target === "propuestas") ? api("propuestas") : []])
    if (run !== generation) return
    const tone = !navigate && main.querySelector('[data-tone][aria-pressed="true"]')?.dataset.tone
    page = target
    header(proposals)
    main.hidden = isHome
    home.hidden = !isHome
    job = page === "caso" ? data : null
    report = page === "informe" ? data : job?.report
    list = Array.isArray(data) ? data : []
    if (isHome) {
      newScreen()
      if (page === "pegar" && navigate) {
        $("#message").focus()
        toast("Pulsa Pegar y revisa el contenido antes de enviarlo.")
      }
    } else if (page === "bandeja") {
      if (navigate || !$("#find")) openList()
      else showList()
    } else if (page === "propuestas") {
      main.innerHTML = `<div class="content">${heading("Propuestas",guest() ? start("Nueva propuesta") : "")}
        <p class="muted gap">${owner() ? "Las propuestas privadas se quedan en esta bandeja. No se envían a Claude." :
          "Solo el propietario y tú podéis ver estas propuestas."}</p>${proposalView(proposals,owner())}</div>`
    } else if (page === "compartidos") {
      main.innerHTML = `<div class="content">${heading(guest() ? "Compartidos contigo" : "Compartidos")}
      ${listing(list,true)}</div>`
    } else if (page === "informe") main.innerHTML = sharedReport(report)
    else if (page === "ajustes") main.innerHTML = settings()
    else if (page === "caso") {
      const current = [job.id,job.viewing,job.historical,job.state,job.phase,job.detail,job.shared,job.review_reason,job.audit?.length,
        job.extracts?.length,user.pause,user.online,job.report?.titular,JSON.stringify(job.thread),job.previews,
        job.can_resume,JSON.stringify(job.matches),job.inspection?.map(m=>m.pair?.length)].join(":")
      if (signature !== current) {
        const open = navigate ? [] : [...main.querySelectorAll("details[open]")].map(d=>d.id).filter(Boolean)
        main.innerHTML = jobView(job,user)
        for (const key of open) if (document.getElementById(key)) document.getElementById(key).open=true
        signature=current
      }
    }
    if (tone) chooseReply(tone)
    const active = list.some(j => pending(j.state)) || job && pending(job.state)
    if (page !== "ajustes" && !$("#dialog").open && !document.hidden)
      timer=setTimeout(()=>refresh(),active ? 3500 : 30000)
  } catch (e) {
    if (run !== generation) return
    if (navigate || guest()) {
      home.hidden = true
      main.hidden = false
      main.innerHTML = `<div class="card slim"><h2>No se pudo abrir la página</h2><p class="space">${esc(e.message)}</p>
      <div class="actions row">${button("reload","Recargar","retry")}<a class="button secondary" href="#inicio">Inicio</a></div></div>`
    } else {
      toast(e.message,true)
      timer=setTimeout(()=>refresh(),16000)
    }
  }
}

async function act(action, el) {
  const path = job ? "casos/" + job.id + "/" : null
  const post = async (endpoint, data={}, message) => {
    await api(endpoint,data)
    if (message) toast(message)
    if (path && [path+"resolver",path+"repetir"].includes(endpoint) && location.hash !== "#caso/"+job.id) {
      location.hash="caso/"+job.id
      return
    }
    await refresh()
  }
  switch (action) {
    case "poster": if (job?.report) previewCard(job); break
    case "followup": if (job?.report) followup(job,user.plan); break
    case "reload": location.reload(); break
    case "tone": chooseReply(el.dataset.tone); break
    case "copy": if ($("#reply")) await copy($("#reply").textContent); break
    case "send":
      if ($("#reply")) await navigator.share({text:$("#reply").textContent})
      break
    case "code": {
      const result = await api("codigo",{})
      $("#pair-result").innerHTML = `<div class="aside"><span class="code">${esc(result.code)}</span>Caduca a las ${new Date(Date.now()+300000).toLocaleTimeString("es-ES",{hour:"2-digit",minute:"2-digit"})}</div>`
      break
    }
    case "revoke":
      question("Revocar dispositivos","Se cerrarán todas las sesiones vinculadas por código, incluido cualquier código pendiente.",
        "Revocar",()=>post("revocar",{},"Dispositivos desvinculados"),true)
      break
    case "logout":
      question("Desvincular este dispositivo","Para volver a entrar por la red privada necesitarás otro código del Mac.",
        "Desvincular",async()=>{await api("salir",{});location.reload()},true)
      break
    case "enable":
      modal("Usar la suscripción de Claude",`<p>Abre <a href="https://claude.ai/settings/usage" target="_blank" rel="noopener noreferrer">Configuración → Uso</a>.
        Desactiva los créditos de uso adicionales, incluso aunque tengas desactivada la recarga automática.
        El panel no puede comprobar ese ajuste.</p>
        <label class="line"><input type="checkbox" id="check">He comprobado que están desactivados y quiero iniciar los casos en cola.</label>`,
        "Activar la cola",()=>post("creditos",{disabled:true},"Cola activada"),false,btn=>{
          btn.disabled=true
          $("#check").onchange = e=>{btn.disabled=!e.target.checked}
        })
      break
    case "disable":
      question("Pausar verificaciones","Se cancelará la investigación en curso. Los casos en cola esperarán a que vuelvas a confirmar el ajuste de créditos.",
        "Pausar",()=>post("creditos",{disabled:false}),true)
      break
    case "resume": await post("reanudar",{},"Cola reanudada"); break
    case "cancel":
      question("Cancelar esta verificación","Se detendrá el trabajo. Podrás volver a iniciarlo desde el historial.",
        "Cancelar caso",()=>post(path+"cancelar"),true)
      break
    case "delete":
      question("Borrar el caso","Se eliminarán los adjuntos, las pruebas, el informe y el acceso compartido. Las respuestas son casos independientes y conservarán su extracto. Esta acción es permanente.",
        "Borrar",async()=>{await api(path+"borrar",{});location.hash="bandeja";toast("Caso eliminado")},true)
      break
    case "publish":
      modal("Compartir informe",`<p>La cuenta invitada podrá ver el informe, sus fuentes y la respuesta en Compartidos. Revisa si aparecen datos privados. Los archivos originales, tu historial y las notas internas seguirán siendo privados.</p>
        <details class="space"><summary>Revisar el informe que va a ver</summary><div class="prose">${report.informe}</div></details>
        ${replyChoices(report).map(([key,text])=>`<details class="space"><summary>Respuesta · ${tones[key]}</summary>
          <p class="aside literal">${esc(text)}</p></details>`).join("")}`,
        "Compartir",()=>post(path+"compartir",{attempt:job.attempt},"Informe compartido en el panel"))
      break
    case "unshare":
      question("Retirar acceso","El informe ya no aparecerá en Compartidos. Las copias anteriores seguirán existiendo.",
        "Retirar",()=>post(path+"retirar",{},"Acceso retirado"),true)
      break
    case "resolve":
      question("Resolver lo pendiente",
        "Se retomarán el borrador y las notas de revisión. Se comprobarán otra vez las fuentes. Conservarás este intento y se usará cuota de tu plan.",
        "Continuar",()=>post(path+"resolver",{attempt:job.attempt},"Investigación retomada"))
      break
    case "verify-new":
      question("Comprobar este caso",
        "Se hará una verificación independiente con tu cuota de Claude. El informe anterior seguirá intacto.",
        "Verificar",()=>post(path+"repetir",{},"En cola"))
      break
    case "retry":
      modal("Nuevo intento",`<p>Se conservará el intento anterior. Volver a investigar consume cuota de tu plan.
        ${job.shared ? "El informe se retirará de Compartidos." : ""}</p>
        ${job.state === "contexto" && !job.input.text ? `<label for="original">Texto del mensaje o transcripción</label>
        <textarea maxlength="20000" rows="5" id="original" placeholder="Si faltaba el contenido, pégalo aquí tal y como lo recibiste."></textarea>
        <p class="small">Oculta los nombres y los datos privados. Claude recibirá el texto al volver a verificar.</p>` : ""}
        <label for="extra">Contexto, pregunta o corrección</label>
        <textarea maxlength="3000" rows="6" id="extra">${esc(job.input.context)}</textarea>`,
        "Volver a verificar",async()=>{
          await api(path+"repetir",{context:$("#extra").value, original:$("#original")?.value})
          if (location.hash !== "#caso/"+job.id) location.hash="caso/"+job.id
          else refresh()
        })
      break
    case "another":
      if (prefill(job.input)) {
        location.hash="inicio"
        toast("Se ha copiado el texto. Añade los archivos del nuevo caso.")
      }
      break
    case "read":
    case "remove": {
      const sid = el.closest("[data-proposal]").dataset.proposal
      if (action === "read") await post("propuestas/"+sid+"/leer")
      else question("Borrar propuesta","La propuesta y sus archivos se eliminarán para ambos.",
         "Borrar",()=>post("propuestas/"+sid+"/borrar",{},"Propuesta borrada"),true)
      break
    }
  }
}

document.addEventListener("click", async event => {
  const el = event.target.closest("[data-action]")
  if (!el || el.closest("dialog") || actionBusy) return
  actionBusy = true
  try { await act(el.dataset.action,el) }
  catch (e) {if (e.name !== "AbortError") toast(e.message,true)}
  finally {actionBusy=false}
})
$("#dialog").addEventListener("close",()=> {
  $("#modal-body").replaceChildren()
  if (page !== "ajustes") refresh()
})
window.addEventListener("hashchange",()=>refresh(true))
window.addEventListener("pageshow",e=>{if(e.persisted) refresh(true)})
document.addEventListener("visibilitychange",()=>{
  if (document.hidden) clearTimeout(timer)
  else if (!$("#dialog").open && user?.role !== "pairing") refresh()
})
refresh(true)
