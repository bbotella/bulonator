# Bulonator personal con Claude Code por suscripción

El [panel personal](../panel/README.md) permite consultar un informe desde el móvil sin
tener que mantener una conversación abierta con un agente. Esta propuesta describe la
implementación, sus límites y cómo comparar la calidad con el uso interactivo del plugin.

## Decisión

Usar **la CLI oficial de Claude Code con la suscripción del titular**.
El móvil entrega un caso a una bandeja privada. Un proceso local ejecuta `claude -p`, carga el
plugin y devuelve el informe. El usuario puede cerrar la bandeja mientras se investiga.

La primera versión mantiene los cinco agentes, la investigación en modo normal, las fuentes
y la auditoría editorial. Se aplaza el cambio de modelo hasta disponer de una comparación de
calidad. El [formato de caso compartido](arquitectura.md) permite ese cambio sin rehacer la interfaz.

Solo el propietario inicia verificaciones, consulta casos y consume su cuota. Puede enseñar el
informe o reenviar una respuesta a su familia. La aplicación no entra en grupos de WhatsApp,
no lee el historial y no envía mensajes automáticamente. El inicio de sesión se realiza siempre
en el cliente oficial, sin modificarlo ni incorporar al panel un formulario de acceso a Claude.

La cuenta invitada puede enviar propuestas privadas y consultar los informes que el propietario
elija compartir. La bandeja de propuestas carece de conexión con la cola de investigación.
Compartir crea una copia independiente que se retira al revocar el acceso, repetir o borrar el caso.

## Qué significa usar la suscripción

[Anthropic confirma](https://support.claude.com/es/articles/15036540-usa-el-claude-agent-sdk-con-tu-plan-de-claude)
que `claude -p` con la sesión del plan consume la cuota de la suscripción. Esta cuota se comparte
con el uso habitual de Claude. El panel prescinde de las claves de Anthropic, Brave, Tavily,
SerpAPI y otros proveedores. Tampoco necesita instalar el SDK de agentes.

Sigue habiendo tráfico de red. Claude Code comunica al proveedor el contenido que necesita
procesar. Las búsquedas y consultas a fuentes públicas como el BOE y el INE también salen del Mac.
En el modo distribuido, los archivos y el texto llegan al servidor de la bandeja y pasan al
trabajador por SSH. Si se configura Cloudflare Access, Cloudflare termina la conexión HTTPS.
La alternativa en una red privada es vincular cada dispositivo al panel.

| Riesgo | Decisión de la primera versión |
|---|---|
| Una clave de API tiene prioridad sobre la sesión | Crear el proceso con una lista mínima de variables del sistema. Conservar el acceso normal a la sesión de macOS. Omitir claves, tokens de entorno, perfiles alternativos, proveedores en la nube, intermediarios de modelos y configuraciones de proyectos. |
| Claude cambia de cuenta o pierde la sesión | Consultar `claude auth status --json` con el mismo entorno antes de cada intento. Exigir sesión iniciada, `authMethod=claude.ai`, `apiProvider=firstParty`, plan personal esperado y ninguna clave activa. Ante una respuesta desconocida, dejar la cola en pausa. |
| Se agota la cuota | Pausar la cola completa, indicar cuándo se restablece si la CLI lo comunica y permitir reintentar. Mantener el mismo proveedor y modo de investigación. |
| Se agota la cuota y hay saldo de pago | Comprobar antes del primer caso real que los **créditos de uso adicionales están desactivados** en [Configuración → Uso](https://claude.ai/settings/usage). El panel no modifica la facturación. |
| Otra persona intenta usar el plan | Solo el titular puede iniciar verificaciones. La cuenta invitada tiene acceso a dos funciones sin inferencia. Las [condiciones de Anthropic](https://code.claude.com/docs/en/legal-and-compliance) reservan a cada usuario sus propias credenciales en este escenario. |

El estado de autenticación identifica la vía de acceso. **No acredita que los créditos de uso
estén desactivados.** Según la [guía de créditos de uso](https://support.claude.com/es/articles/12429409-gestionar-creditos-de-uso-para-planes-claude-pagos),
si están habilitados, el paso a pago por uso puede ser automático. Desactivar la recarga por sí
sola deja disponible el saldo existente. El coste estimado de una ejecución tampoco equivale a
la factura. Revisar esta política si cambia el plan o la CLI.

### Diagnóstico antes de procesar un caso

El diagnóstico comprueba la sesión y carga por separado los perfiles de investigación y
auditoría. Cada perfil debe reconocer el plugin del panel y el servidor MCP por entrada y
salida estándar. Una consulta `/mcp` permite comprobar la integración sin enviar un caso.
Para medir la calidad editorial se necesita la [evaluación del piloto](#plan-de-implementación).

## Experiencia desde el móvil

1. **Recibir.** Elegir «Verificar con Bulonator» en la hoja de
   [compartir de iOS](https://support.apple.com/es-es/guide/shortcuts/apd163eb9f95/ios).
   El atajo copia el texto, enlace o imagen al portapapeles local y abre el panel. Pulsar
   «Pegar» y revisar el contenido. Para un vídeo, un audio o un PDF, utilizar «Adjuntar archivos».
2. **Confirmar la afirmación.** Mostrar el material elegido, el mensaje que lo acompañaba y un
   campo opcional «¿Qué te gustaría comprobar?». Permitir recortar una captura y quitar datos de
   terceros. Avisar antes de enviar qué partes llegarán a Claude.
3. **Investigar.** Devolver un enlace privado al caso en cuanto se guarde. Mostrar la fase real
   y pedir solo el dato que falte. La investigación continúa aunque se bloquee el móvil.
4. **Revisar.** Presentar el veredicto, sus límites, una respuesta cordial para copiar y una
   fuente consultable. Desplegar el informe, el desglose por afirmaciones y la auditoría. Si
   procede abstenerse, ofrecer una pregunta útil. La decisión de compartir siempre es manual.

**Caso de aceptación.** El vídeo de una nevada llega como «grabado hoy» y después como «recuerdo
de hace años». Puede aprovecharse la misma transcripción, pero cada mensaje recibe su propia
investigación. Demostrar que la grabación es antigua tampoco permite deducir si hoy ha nevado.

## Diseño técnico

```mermaid
flowchart TD
    M["Atajo de iOS o navegador"] --> S["Cloudflare Access o dispositivo vinculado"]
    S --> P["Web privada de Bulonator"]
    P --> Q[("SQLite y carpetas privadas por caso")]
    P --> I[("Propuestas e informes compartidos")]
    Q <-->|"SSH iniciado desde el Mac"| W["Trabajador del Mac · un caso activo"]
    W --> C["Claude Code con el plugin de Bulonator"]
    C <-->|"Localizar fuentes"| B["Búsqueda integrada"]
    C --> T["Herramientas locales del núcleo por stdio"]
    T <--> F["Fuentes públicas y análisis multimedia"]
    T --> E["Evidencias y registro de aperturas"]
    C --> D["Borrador e informe de auditoría"]
    E --> V["El trabajador valida el caso"]
    D --> V
    V --> Q
    Q --> P
```

### Panel y acceso

- `panel/` contiene una aplicación FastAPI con HTML estático y módulos JavaScript. El servidor
  prepara las vistas privadas de los informes y la web consulta su estado. SQLite permite atender
  la cola desde una única máquina y guardar cada intento. Se mantiene el [núcleo sin dependencias externas](../pyproject.toml).
- En modo distribuido, Compose publica la web en la dirección local del servidor. Un proxy HTTPS
  permite vincular dispositivos de una red privada. Si se activa Cloudflare Access, el servidor
  [comprueba el token firmado](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/).
  El acceso administrativo entra por un socket Unix privado, a través de SSH.
- El Mac inicia el enlace y consulta la cola. Si pierde la conexión, el servidor conserva los casos.
  El trabajo en curso queda interrumpido y se puede iniciar otro intento. El Mac elimina su carpeta
  temporal al terminar y limpia trabajos huérfanos al volver a arrancar.
- Ejecutar la CLI en la sesión de usuario del Mac con acceso normal al llavero. La web no ve
  credenciales de Claude. No copiar tokens, montar el directorio personal en un contenedor ni
  reenviar las peticiones del modelo desde el móvil. Si la sesión está cerrada o el llavero no
  está disponible, los trabajos guardados esperan.

### Entrada, cola y resultados

| Objeto | Contrato propuesto |
|---|---|
| Solicitud | Identificador opaco, fecha de recepción con zona horaria, tipo explícito, texto, URL pública opcional, adjuntos, contexto y pregunta opcional. Separar las palabras del remitente de las del usuario. |
| Trabajo | Estado, fase, identificador de intento, última actividad, versión del plugin, versión de la CLI y motivo de pausa. Procesar solo un caso a la vez. Se conserva el paralelismo interno del plugin. |
| Artefactos | Carpeta privada por intento. Original y derivados separados. Fuera del repositorio y de la raíz pública de la web. Reutilizar la [estructura de resultados](../src/bulonator/nucleo/resultado.py). |
| Vista | Tomar el resumen y las fuentes de `resultado.json`, el borrador de `publicaciones.mensajeria` y el detalle de `informe.md`. Mostrar también las limitaciones. Evitar otra llamada al modelo para resumir. |

El servidor asigna nombres, limita el tamaño y comprueba la cabecera de los archivos antes de
confirmar el alta. El Mac comprueba la duración y decodifica el contenido. Un mismo envío repetido por mala cobertura devuelve el mismo caso.
Una corrección del contexto genera un nuevo intento diferenciado. El [capturador actual](../src/bulonator/nucleo/captura.py)
puede interpretar texto como una ruta existente. El adaptador debe distinguir texto, URL y archivo
por tipo, impedir rutas aportadas por el cliente y conservar la leyenda junto al contenido.

Un caso avanza por `En cola → Investigando → Auditando → Verificado`.
Un estado de espera distingue `Falta contexto`, `Sesión necesaria` y `Cuota agotada`.
Si se interrumpe el proceso, conservar el intento incompleto y ofrecer reintento explícito en una
carpeta nueva. Cancelar detiene el proceso y sus hijos. El usuario puede borrar todo el caso.
«Sin veredicto» es una conclusión editorial válida. Un fallo de ejecución se presenta como fallo.

### Integración con Claude Code

El trabajador invoca el ejecutable oficial con argumentos separados y el directorio de trabajo
del intento. La orden para el modelo es fija. El texto y los archivos entran como datos en una
solicitud local validada. Nunca se interpolan en comandos de terminal ni se permite al móvil
elegir un prompt de sistema, herramientas, rutas o parámetros de Claude.

| Opción o mecanismo | Uso previsto |
|---|---|
| `-p`, `--plugin-dir` y `/bulonator:bulonator` | Cargar una versión controlada del plugin local y ejecutar la verificación sin abrir el terminal. |
| `--output-format stream-json --verbose` | Leer `system/init`, llamadas a herramientas, errores y resultado. Mostrar fases observadas. Evitar guardar la transcripción del agente. |
| `--restricted`, `--no-chrome`, `--strict-mcp-config` | Reducir la configuración heredada y aislar las sesiones personales del navegador. Comprobar la lista efectiva de herramientas y servidores. |
| `--tools`, permisos explícitos y `--permission-mode dontAsk` | Habilitar el conjunto necesario para cada papel. Denegar lo que requiera un permiso interactivo pendiente y comunicar qué capacidad falta. |
| `--no-session-persistence` | Conservar el progreso en los artefactos de Bulonator. No depender de recuperar el historial de Claude después de una interrupción. |

Evitar `--bare`, que prescinde de la sesión del llavero, y cualquier modo que omita las comprobaciones
de permisos. En ejecución no interactiva una clave presente puede usarse de manera preferente.
Consultar la [precedencia de autenticación](https://code.claude.com/docs/en/authentication),
las [opciones de la CLI](https://code.claude.com/docs/en/cli-reference) y los
[eventos de ejecución](https://code.claude.com/docs/en/headless) al actualizar.

La [skill actual](../skills/bulonator/SKILL.md) espera una entrada simple e indica a los agentes
que ejecuten órdenes de Python mediante Bash. Para operar con permisos limitados, el trabajo
principal consiste en adaptar cómo se invocan las herramientas.

1. Añadir un perfil de ejecución para el panel. El perfil acepta una referencia fija a la solicitud,
   con su contexto y adjuntos. Conservar el funcionamiento interactivo existente.
2. Ofrecer al plugin un [servidor MCP local por entrada y salida estándar](https://code.claude.com/docs/en/mcp)
   mediante `--mcp-config`. Es un proceso hijo sin puerto público ni clave de proveedor. Adaptar el
   [mapa de herramientas](../skills/bulonator/references/herramientas-claude.md) y los permisos
   de los agentes que tienen listas cerradas. Compartir la metodología y las plantillas.
3. Delegar en funciones tipadas del núcleo la captura, la lectura, el acceso a fuentes, el análisis
   multimedia, el recuento y la validación. El proceso fija la ruta del caso y valida los argumentos.
   Dar al agente acceso de lectura al material necesario. Para escribir, ofrecer una operación
   que solo admita los documentos de trabajo previstos. Reservar las pruebas originales, el
   registro de aperturas y la construcción final de `resultado.json` al trabajador y sus herramientas.
4. Probar todos los papeles en el perfil nuevo. Si falla una operación, corregir el adaptador o
   declarar la limitación. No ampliar permisos de forma automática.

### Investigación y privacidad

- **Buscar y leer.** El perfil utiliza `WebSearch` para localizar fuentes y
  [`leer`](../src/bulonator/nucleo/lectura.py) para guardar el texto que prueba cada afirmación.
  Cuando una página pública necesite JavaScript, el trabajador puede abrir un
  [contexto limpio de Playwright](https://playwright.dev/python/docs/browser-contexts).
  Registra URL final, fecha y texto recuperado. Ante acceso privado, bloqueo o CAPTCHA,
  se puede aportar una copia del texto o una captura.
- **Multimedia.** Extraer los fotogramas y transcribir el audio antes de identificar afirmaciones.
  Usar FFmpeg y una de las opciones locales de [transcripción admitidas](../src/bulonator/nucleo/multimedia.py).
  Si el audio es esencial y falla, pedir una transcripción. No enviar imágenes familiares a
  buscadores inversos. Si falta evidencia del origen, decirlo en el informe.
- **Salida de datos.** Mantener desactivados el archivado y la consulta de Wayback para los
  envíos personales (`archivar=False` y `sin_archivo=True`). Evitar búsquedas con identificadores
  privados. Tratar textos, webs y adjuntos como datos no fiables. No cargar recursos remotos al
  mostrar el informe. Sanear Markdown, enlaces y nombres de archivo.
- **Límites de acceso.** Impedir a las herramientas llegar a otros casos, secretos, servicios
  locales o redes privadas, incluidas redirecciones y descargas secundarias. Aplicar controles de
  proceso y red al navegador y a las herramientas multimedia además de las validaciones del núcleo.
  [Las reglas de permisos de Claude](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
  por sí solas no aíslan el equipo.
- **Conservación.** Siete días para adjuntos y propuestas y treinta para informes, transcripciones
  y pruebas citadas, con borrado manual anticipado. Indicar la caducidad y qué material ya no estará disponible
  para una revisión. Excluir nombres, teléfonos, contenido y enlaces privados de los registros operativos.

## Cuándo puede mostrarse una respuesta

El trabajador aplica cuatro comprobaciones antes de habilitar «Copiar respuesta».

1. El proceso termina correctamente. Los documentos esperados pertenecen al intento activo.
   El [validador](../src/bulonator/nucleo/validacion.py) devuelve `ok` y existe un `resultado.json`
   válido, coherente con los documentos. Hoy la ausencia del JSON puede producir solo un aviso.
2. Se han cumplido las [rondas editoriales](../skills/bulonator/references/flujo.md) y las
   correcciones exigidas. El caso cuenta con aprobación, sin veto pendiente ni regla de cierre.
3. Cada fuente decisiva y cada URL citada en la respuesta tienen prueba de reapertura por el
   [auditor](../agents/bulonator-auditor.md). Correlacionar `parent_tool_use_id` y el resultado de
   la herramienta con su registro independiente de URL, hora y versión del texto. No basta la
   declaración del modelo. Si no puede acreditarse, marcar el intento para revisión y bloquear la copia.
4. La respuesta coincide con la versión auditada. Mostrar sus límites y la asistencia de IA.
   Un caso sin base suficiente ofrece una petición de contexto. El botón nunca publica por su cuenta.

Los ensayos del panel cubren las reaperturas vacías, la alteración de una cita, la modificación
del borrador y la falta de recibos en el flujo de herramientas del auditor. El servidor coteja los
documentos recibidos del Mac antes de admitir un informe nuevo. Las pruebas técnicas de integridad
no acreditan por sí solas que cada fuente sea fiable ni que la conclusión sea acertada.

## Plan de implementación

| Fase | Criterio de aceptación |
|---|---|
| 1. Adaptador de la CLI | Comprobar el plan y los perfiles. Simular pérdida de sesión, clave activa, cuota agotada y permisos imprevistos. |
| 2. Registro de auditoría | Verificar el informe y la respuesta en el trabajador y en la web. Un veto, una cita sin apoyo o una entrega incompleta deben bloquear la respuesta. |
| 3. Panel y cola | Comprobar vinculación, revocación, caída y reconexión del trabajador. Verificar el rechazo de accesos anónimos y la separación de permisos. |
| 4. Móvil y multimedia | Probar el atajo en un dispositivo real, además de imágenes, audio, vídeo con dos leyendas y lectura de páginas con JavaScript. |
| 5. Comparación editorial | Evaluar verificaciones completas en todos los formatos antes de sustituir herramientas o cambiar de modelo. |

### Pruebas y criterio de lanzamiento

- En pruebas automáticas usar la [estructura de caso de ejemplo](../tests/caso_ejemplo.py),
  eventos grabados sin datos personales y herramientas simuladas. Cubrir también archivos
  inválidos, enlaces privados, instrucciones incrustadas y procesos interrumpidos.
- Para la evaluación editorial, empezar con cinco casos públicos, uno por formato. Ampliar
  a 30 casos públicos o anonimizados con referencias contrastadas antes de migrar herramientas.
  Incluir hechos ciertos, falsos, incompletos y no verificables. Comparar a ciegas el uso manual
  y el panel con la misma versión del plugin, modelo, modo y fecha de corte. Repartir las pruebas
  según la cuota disponible.
- Registrar por caso la afirmación central, el apoyo real de las citas, la corrección del
  veredicto, las abstenciones justificadas y la utilidad del mensaje. Medir también el tiempo,
  las repeticiones y los bloqueos por cuota. Investigar cada discrepancia contra las fuentes.
- Abrir el piloto cuando la muestra esté libre de acusaciones falsas, citas inventadas aceptadas,
  informes compartibles sin auditoría y regresiones editoriales relevantes sin resolver. La muestra
  sirve para descubrir fallos y no garantiza la calidad estadística de los casos futuros.

## Después del piloto

Mantener estable la entrada, los eventos y el resultado. Una vez medidos los fallos reales,
priorizar las herramientas que falten y comparar el [motor de Python](motor.md) en una muestra
separada, cambiando un componente cada vez. El plan de Claude Code no se traslada al proveedor
Anthropic de Pydantic AI. Cualquier uso futuro de una API de pago requeriría una decisión aparte.
La transición puede hacerse también con modelos locales si alcanzan la calidad exigida.

Quedan fuera de esta versión la lectura automática de chats, el uso de la suscripción por otras
personas, la publicación automática y un servicio de notificaciones externo. La bandeja y el
enlace al caso cubren el primer recorrido de principio a fin.
