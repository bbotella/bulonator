import assert from "node:assert/strict"
import test from "node:test"
import {jobView, listing, resultLabel, sharedReport, replyChoices} from "../bulonator_panel/web/reports.js"

const labels = new Map([
  ["FALSO", "Es un bulo"], ["VERDADERO", "Es verdad"],
  ["CONTEXTO", "Necesita contexto"], ["ALERTA", "Hay motivos para dudar"],
  ["NO VERIFICABLE", "No se puede comprobar"], ["SIN VEREDICTO", "Sin veredicto"]
])
const settings = {guest:true, online:true}
const report = {
  titular:"El aviso corresponde a otra fecha.", resumen:"El calendario lo confirma [1].",
  fecha:"2024-01-02", confianza:"ALTA", limitaciones:["Falta saber la hora."],
  respuesta:"Mensaje revisado.", informe:"<p>Texto completo</p>", rondas:2,
  afirmaciones:[{texto:"Se cancela la función.",valoracion:"FALSO"}], multimedia:[],
  fuentes:[{n:1,referencia:"Calendario del teatro",url:"https://example.org/programa"}]
}
const job = {
  id:"a".repeat(32), title:"Mensaje", kind:"Texto", state:"listo", attempt:1, viewing:1,
  input:{text:"Mensaje original",files:[]}, created:1, expires:10, history:[],
  audit:"<h2>Ronda 2 · CAMBIOS</h2>", detail:"Detalle interno"
}

for (const [grade,label] of labels) {
  test("Lectura en bandeja, informe privado y compartido para " + grade, () => {
    const canSend = !["SIN VEREDICTO","NO VERIFICABLE"].includes(grade)
    const r = {...report, calificacion:grade, compartible:canSend}
    const current = {...job, verdict:grade, report:r}
    assert.equal(resultLabel(current),label)
    assert.ok(listing([current]).includes(">"+label+"</span>"))
    const owner = jobView(current,settings)
    const shared = sharedReport(r)
    for (const html of [owner,shared]) {
      assert.ok(html.includes("<h1>"+label+"</h1>"))
      assert.ok(html.indexOf("<h1>") < html.indexOf(r.titular))
      const start = html.indexOf("El calendario lo confirma")
      assert.ok(start > 0 && start < html.indexOf("Ver pruebas y fuentes"))
      assert.match(html,/class="citation" href="https:\/\/example.org\/programa"/)
      assert.match(html,/<details id="evidence" class="card fold"><summary>Ver pruebas y fuentes/)
      assert.equal(html.includes("Copiar respuesta"),canSend)
      assert.doesNotMatch(html.split('id="technical"')[0],/ronda|CAMBIOS|PALANTE|Detalle interno/i)
    }
    assert.equal(owner.match(/data-action="publish"/g)?.length,1)
    assert.doesNotMatch(shared,/CAMBIOS|Ronda|Mensaje original|Detalles técnicos|data-action="publish"/)
  })
}

test("La revisión incompleta explica el motivo sin enseñar ni difundir el borrador", () => {
  const blocked = {...job,state:"revision",report:null,review_reason:"correction"}
  const html = jobView(blocked,settings)
  assert.match(html,/<h1>Sin veredicto<\/h1>/)
  assert.match(html,/No hemos podido confirmar si es un bulo/)
  assert.match(html,/imprecisiones/)
  assert.equal(html.match(/data-action="retry"/g)?.length,1)
  assert.doesNotMatch(html,/data-action="(publish|send|copy|followup|poster)"|Descargar PDF|Detalle interno/)
  assert.match(html,/<details id="technical"[^>]*><summary>Detalles técnicos.*?<details id="audit"/s)
  assert.doesNotMatch(html.split('id="technical"')[0],/CAMBIOS|ronda|PALANTE/i)
  assert.match(jobView({...blocked,review_reason:"rejected"},settings),/no superó la revisión/)
  assert.match(jobView({...blocked,review_reason:""},settings),/no se completó/)
  const expired = jobView({...blocked,media_expired:true,input:{files:[{kind:"Imagen",size:5}]}},settings)
  assert.doesNotMatch(expired,/data-action="retry"/)
  assert.match(expired,/adjunta los archivos de nuevo/)
})

test("La explicación de un plazo no copia el borrador ni instrucciones internas", () => {
  const blocked = {...job,state:"revision",report:null,review_reason:"deadline"}
  const html = jobView(blocked,settings)
  assert.match(html,/qué días entraban en el plazo/)
  assert.doesNotMatch(html,/deadline|data-action="(send|copy|publish)"/)
  const unknown = jobView({...blocked,review_reason:"<código extraño>"},settings)
  assert.doesNotMatch(unknown,/código extraño/)
  assert.match(unknown,/no se completó/)
})

test("Un intento fallido no hereda el veredicto ni las acciones del actual", () => {
  const html = jobView({...job,attempt:2,history:[
    {number:1,started:1,state:"revision"},{number:2,started:2,state:"listo"}
  ],verdict:"VERDADERO",review_reason:"correction"},settings)
  assert.match(html,/Sin veredicto/)
  assert.match(html,/Volver al caso actual/)
  assert.doesNotMatch(html,/Es verdad|data-action="(retry|publish|copy|delete)"/)
})

test("Se conserva la lectura del informe anterior mientras se revisa el mensaje", () => {
  const first = {number:1,started:1,state:"listo"}
  const queued = {...job,history:[first],state:"cola",report:{...report,solo_informe:true,calificacion:"CONTEXTO"}}
  const html = jobView(queued,settings)
  assert.ok(html.includes('href="#caso/'+job.id+'/1">Leer el último informe aprobado'))
  assert.doesNotMatch(html,/Necesita contexto|Resolver lo pendiente|Copiar respuesta/)
  const old = jobView({...queued,historical:true},settings)
  assert.match(old,/Necesita contexto/)
  assert.match(old,/Volver al caso actual/)
  assert.doesNotMatch(old,/data-action="(retry|publish|copy|delete|resolve|cancel)"/)
  const running = {...queued,attempt:2,viewing:2,state:"trabajando",report:null,
    history:[{number:2,started:5,state:"trabajando",resumed_from:1},first]}
  assert.match(jobView(running,settings),/Leer el último informe aprobado/)
})

test("El matiz de un resumen largo se conserva entero y se escapa como texto", () => {
  const r = {...report,calificacion:"CONTEXTO",compartible:true,titular:"<alerta>",
    resumen:"Explicación. ".repeat(40)+"Con la excepción de <este caso>."}
  const html = sharedReport(r)
  assert.match(html,/<summary>¿Por qué\?<\/summary>/)
  assert.match(html,/Con la excepción de &lt;este caso&gt;\./)
  assert.doesNotMatch(html,/<alerta>|<este caso>/)
})

test("Las citas sin una fuente comprobada quedan como texto", () => {
  const html = sharedReport({...report,calificacion:"CONTEXTO",resumen:"Es una prueba [3]."})
  assert.match(html,/Es una prueba \[3\]\./)
  assert.doesNotMatch(html,/class="citation"/)
})

test("La respuesta nueva precede al informe anterior en una conversación", () => {
  const html = jobView({...job,report:{...report,calificacion:"CONTEXTO",compartible:true},
    input:{...job.input,previous:{...report,calificacion:"VERDADERO",titular:"Anterior"}}},settings)
  assert.ok(html.indexOf("<h1>Necesita contexto") < html.indexOf("Informe anterior"))
  assert.ok(html.indexOf(report.respuesta) < html.indexOf("Informe anterior"))
})

test("La aprobación de hechos muestra la conclusión sin difundir mensajes ni archivos", () => {
  const r = {...report,calificacion:"CONTEXTO",solo_informe:true,compartible:false}
  const html = jobView({...job,report:r,can_resume:true},settings)
  assert.match(html,/Necesita contexto/)
  assert.match(html,/Resolver lo pendiente/)
  assert.match(html,/solo tú puedes leer/)
  assert.doesNotMatch(html,/Mensaje revisado|data-action="(poster|send|publish|copy|followup)"|informe.pdf/)
  assert.deepEqual(replyChoices({...r,compartible:true}),[])
})

test("Solo las correcciones recuperables se pueden retomar", () => {
  const blocked = {...job,state:"revision",report:null,can_resume:true}
  const html = jobView(blocked,settings)
  assert.match(html,/Resolver lo pendiente/)
  assert.match(html,/Empezar de cero/)
  assert.doesNotMatch(jobView({...blocked,can_resume:false},settings),/Resolver lo pendiente/)
  assert.doesNotMatch(jobView({...blocked,attempt:2,history:[{number:1,state:"revision"}]},settings),/Resolver lo pendiente/)
})

test("Los textos de los tres estilos se mantienen separados y se escapan", () => {
  const r = {...report,calificacion:"FALSO",compartible:true,respuestas:{familiar:"Mira <hola>", directa:"Es falso."}}
  assert.deepEqual(replyChoices(r),[["familiar","Mira <hola>"],["directa","Es falso."],["detallada",report.respuesta]])
  const page = jobView({...job,report:r},settings)
  assert.match(page,/Mira &lt;hola&gt;/)
  assert.doesNotMatch(page,/Mira <hola>|Es falso\.|Mensaje revisado/)
  for (const name of ["Familiar","Directa","Detallada"]) assert.ok(page.includes(name))
  assert.deepEqual(replyChoices({...r,respuestas:null}),[["detallada",report.respuesta]])
})

test("Una coincidencia tiene fecha, aviso, enlace al informe anterior y ningún veredicto propio", () => {
  const entry = {...job,state:"coincidencia",matches:[{id:"b".repeat(32),attempt:3,date:123,reason:"visual",
    title:"Noticia <anterior>",verdict:"VERDADERO",caution:"changed"}]}
  const html = jobView(entry,settings)
  assert.match(html,/Imagen parecida/)
  assert.match(html,/Veredicto anterior/)
  assert.match(html,/Hay diferencias/)
  assert.match(html,/Noticia &lt;anterior&gt;/)
  assert.match(html,/Verificar igualmente/)
  assert.doesNotMatch(html,/data-action="(copy|retry|publish|resolve|poster|followup)"/)
  assert.match(jobView({...entry,matches:[]},settings),/ya no está disponible/)
})

test("El par de imágenes y las señales técnicas se quedan fuera de la vista compartida", () => {
  const r = {...report,calificacion:"CONTEXTO",compartible:true}
  const entry = {...job,report:r,inspection:[{id:"M1",kind:"Vídeo",finding:"clip",scenes:[5,9],
    explanation:"Falta la <negación>",pair:[{code:"A1",time:5},{code:"B1",time:131}],frames:3,markers:true}]}
  const html = jobView(entry,settings)
  assert.match(html,/recorte cambia el sentido/)
  assert.match(html,/Falta la &lt;negación&gt;/)
  assert.match(html,/Versión localizada · ≈ 2:11/)
  assert.match(html,/no demuestra que la imagen/)
  assert.doesNotMatch(sharedReport(r),/vista\/|Cambios de plano|Versión localizada/)
})
