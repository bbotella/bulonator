import {$, api, esc, icon, modal, size, toast} from "./ui.js"

const form = $("#new"), files = $("#files"), message = $("#message"), url = $("#url")
const items = []
let requestId = "", guest = false, busy = false
function updated() { requestId = "" }
function limit(newFiles, skip) {
  const all = [...items.filter(i => i !== skip).map(i => i.file), ...newFiles]
  if (all.length > 4 || all.reduce((n, file) => n + file.size, 0) > 80 * 1024 * 1024)
    throw Error("Puedes adjuntar hasta cuatro archivos y 80 MB en total.")
}
function remove(i) {
  const [item] = items.splice(i, 1)
  if (item.src) URL.revokeObjectURL(item.src)
  updated()
  renderFiles()
}
function renderFiles() {
  $("#attachments").innerHTML = items.map(({file, src}, i) => `<div class="row attachment">
    ${src ? `<img alt="Vista previa" src="${esc(src)}">` : icon("attach")}
    <span class="grow"><b>${esc(file.name)}</b><small>${size(file.size)}</small></span>
    ${src ? `<button type="button" class="square crop" data-i="${i}" aria-label="Recortar imagen ${i+1}" title="Recortar imagen">${icon("crop")}</button>` : ""}
    <button type="button" class="square remove" data-i="${i}" aria-label="Quitar archivo ${i+1}">${icon("x")}</button>
  </div>`).join("")
  $("#attach").hidden = items.length >= 4
}
function append(newFiles) {
  if (busy) return
  try { limit(newFiles) } catch (e) { toast(e.message, true); return }
  for (const file of newFiles) {
    const preview = /^image\/(png|jpeg|webp|gif|heic|avif|heif)$/.test(file.type)
    items.push({file, src:preview ? URL.createObjectURL(file) : ""})
  }
  updated()
  renderFiles()
}

async function crop(item) {
  const img = new Image()
  img.src = item.src
  try { await img.decode() } catch { toast("Este navegador no puede recortar la imagen. Puedes adjuntarla igualmente.", true); return }
  const scale = Math.min(1, 1500/Math.max(img.width,img.height))
  const w = Math.round(img.width*scale), h = Math.round(img.height*scale)
  let box, start
  modal("Recortar imagen", `<p>Arrastra sobre la imagen para elegir qué se enviará. Puedes volver a dibujar el recorte.</p>
    <canvas id="crop" width="${w}" height="${h}" aria-label="Selecciona una zona arrastrando sobre la imagen"></canvas>
    <button class="subtle" id="reset-crop">Restablecer</button>`,
    "Usar recorte", async () => {
      if (!box || box.width < 8 || box.height < 8) throw Error("Selecciona una parte de la imagen.")
      const canvas = document.createElement("canvas")
      canvas.width = Math.round(box.width / scale)
      canvas.height = Math.round(box.height / scale)
      const ctx = canvas.getContext("2d")
      ctx.fillStyle = "white"
      ctx.fillRect(0,0,canvas.width,canvas.height)
      ctx.drawImage(img, box.x/scale, box.y/scale, canvas.width, canvas.height, 0,0,canvas.width,canvas.height)
      const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", .95))
      if (!blob) throw Error("No se pudo recortar la imagen.")
      const file = new File([blob],"Recorte.jpg",{type:"image/jpeg"})
      limit([file],item)
      URL.revokeObjectURL(item.src)
      item.file = file
      item.src = URL.createObjectURL(file)
      updated()
      renderFiles()
    }, false, () => {
      const canvas = $("#crop"), ctx = canvas.getContext("2d")
      function draw() {
        ctx.clearRect(0,0,w,h)
        ctx.drawImage(img,0,0,w,h)
        if (!box) return
        const {x,y,width,height} = box
        ctx.fillStyle = "rgba(10,30,30,.6)"
        ctx.fillRect(0,0,w,h)
        ctx.clearRect(x,y,width,height)
        ctx.drawImage(img,x/scale,y/scale,width/scale,height/scale,x,y,width,height)
        ctx.lineWidth = Math.max(2,w/190)
        ctx.strokeStyle = "#bdf7da"
        ctx.strokeRect(x,y,width,height)
      }
      function coords(e) {
        const rect = canvas.getBoundingClientRect()
        const ratio = Math.min(rect.width/w, rect.height/h)
        const x = (e.clientX-rect.left-(rect.width-w*ratio)/2)/ratio
        const y = (e.clientY-rect.top-(rect.height-h*ratio)/2)/ratio
        return [Math.max(0,Math.min(x,w)),Math.max(0,Math.min(y,h))]
      }
      canvas.onpointerdown = e => {canvas.setPointerCapture(e.pointerId); start = coords(e)}
      canvas.onpointermove = e => {
        if (!start) return
        const [x,y] = coords(e)
        box = {x:Math.min(start[0],x), y:Math.min(start[1],y), width:Math.abs(start[0]-x), height:Math.abs(start[1]-y)}
        draw()
      }
      canvas.onlostpointercapture = () => {start = null}
      $("#reset-crop").onclick = () => {box = null; draw()}
      draw()
    })
}

function showUrl(show) {
  $("#urlbox").hidden = !show
  $("#addurl").setAttribute("aria-expanded", String(show))
  $("#addurl").innerHTML = icon("link") + (show ? "Quitar enlace" : "Añadir enlace")
  if (!show) url.value = ""
}
function extract() {
  if (url.value || !$("#urlbox").hidden) return
  const text = message.value.trim()
  const matches = text.match(/https?:\/\/[^\s<>"«»]+/ig)
  if (matches?.length !== 1) return
  const address = matches[0].replace(/[.,;:!?»]+$/, "")
  try {new URL(address)} catch {return}
  url.value = address
  showUrl(true)
  message.value = text.replace(matches[0],"").trim()
}
$("#addurl").onclick = () => {
  const show = $("#urlbox").hidden
  showUrl(show)
  if (show) url.focus()
  updated()
}
$("#attachments").onclick = e => {
  const b = e.target.closest("button")
  if (!b || busy) return
  if (b.classList.contains("crop")) crop(items[b.dataset.i])
  else remove(Number(b.dataset.i))
}
$("#attach").onclick = () => files.click()
files.onchange = () => { append([...files.files]); files.value = "" }
form.oninput = updated
form.ondragover = e => {e.preventDefault(); form.classList.add("drag")}
form.ondragleave = () => form.classList.remove("drag")
form.ondrop = e => {
  form.classList.remove("drag")
  if (!e.dataTransfer.files.length) return
  e.preventDefault()
  append([...e.dataTransfer.files])
}
form.onpaste = event => {
  if (event.clipboardData.files.length) {
    event.preventDefault()
    append([...event.clipboardData.files])
  } else if (event.target === message) setTimeout(extract, 0)
}
$("#paste").onclick = async () => {
  try {
    let text
    if (navigator.clipboard.read) {
      const data = await navigator.clipboard.read()
      for (const entry of data) {
        const type = entry.types.find(t => ["image/png","image/jpeg"].includes(t))
        if (type) {
          const blob = await entry.getType(type)
          append([new File([blob],"Captura." + type.slice(6),{type})])
          return
        }
        if (entry.types.includes("text/plain")) text = await (await entry.getType("text/plain")).text()
      }
    } else text = await navigator.clipboard.readText()
    if (!text) throw Error()
    const value = [message.value, text].filter(Boolean).join("\n")
    if (value.length > 20000) return toast("El texto supera los 20 000 caracteres.",true)
    message.value = value
    updated()
    extract()
  } catch {
    message.focus()
    toast("Pega el texto en el campo o utiliza Adjuntar archivos.")
  }
}

export function compose(status) {
  guest = status.role === "guest"
  $("#eyebrow").textContent = guest ? "Propuesta privada" : "Nueva verificación"
  $("#question").textContent = guest ? "¿Qué quieres proponer?" : "¿Qué te han enviado?"
  $("#privacy").textContent = guest
    ? "Solo tú y el propietario podréis leer la propuesta. Se borrará a los siete días y no iniciará ninguna verificación."
    : "Claude recibirá el contenido necesario para verificarlo. Recorta nombres, teléfonos y fotos privadas antes de enviarlo."
  if (!busy) $("#submit").innerHTML = guest ? icon("send")+"Enviar propuesta" :
    icon("search") + (status.pause || status.online === false ? "Guardar en la cola" : "Verificar")
  $("#formhint").textContent = guest ? "Podrás retirarla desde Propuestas." :
    status.pause || status.online === false ? "La investigación esperará hasta que se reanude la cola." : "Primero buscaremos coincidencias en tu bandeja sin gastar cuota."
}

export function prefill(input) {
  if (items.length || message.value || url.value || $("#context").value) {
    toast("Tienes un borrador abierto. Revísalo antes de crear otro.", true)
    return false
  }
  message.value = input.text
  $("#context").value = input.context
  showUrl(Boolean(input.url))
  url.value = input.url || ""
  updated()
  return true
}

form.onsubmit = async e => {
  e.preventDefault()
  if (busy) return
  extract()
  if (!message.value.trim() && !url.value && !items.length) {
    toast("Añade un mensaje, un enlace o un archivo.", true)
    message.focus()
    return
  }
  busy = true
  const payload = new FormData()
  requestId ||= crypto.randomUUID()
  payload.set("request",requestId)
  payload.set("text",message.value)
  payload.set("url",url.value)
  payload.set("context",$("#context").value)
  for (const {file} of items) payload.append("file",file,"adjunto")
  const submit = $("#submit")
  const previous = submit.innerHTML
  for (const field of form.elements) field.disabled = true
  submit.textContent = "Guardando…"
  try {
    const result = await api(guest ? "propuestas" : "casos",payload)
    form.reset()
    showUrl(false)
    while (items.length) remove(0)
    updated()
    if (guest) toast("Propuesta enviada")
    location.hash = guest ? "propuestas" : "caso/" + result.id
  } catch (err) {
    toast(err.message,true)
  } finally {
    busy = false
    for (const field of form.elements) field.disabled = false
    submit.innerHTML = previous
  }
}
