import assert from "node:assert/strict"
import test from "node:test"
import {jobView, listing, resultLabel, sharedReport} from "../bulonator_panel/web/reports.js"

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
