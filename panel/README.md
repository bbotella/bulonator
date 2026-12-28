# Panel personal de Bulonator

Envía una captura, una nota de voz, un enlace o un mensaje. La bandeja guarda el caso enseguida.
Puedes cerrar el navegador y volver más tarde al informe, las fuentes y la respuesta para WhatsApp.
La revisión humana antes de reenviar sigue siendo necesaria.

## Primer uso

1. **Verificar.** Pega lo recibido o adjunta hasta cuatro archivos que sumen como máximo 80 MiB.
   Cada audio o vídeo puede durar hasta 15 minutos. También se aceptan PDF con texto.
   Recorta la captura y oculta nombres, teléfonos y fotos ajenas antes de enviarla.
2. **Añadir la leyenda.** Si un vídeo llegó con «esto pasó hoy», incluye esa frase en el mensaje.
   Escribe tu pregunta aparte. Si el mismo vídeo llega con otra leyenda, abre un caso nuevo.
3. **Consultar la bandeja.** El estado refleja lo que está haciendo el trabajador. Si falta
   material, puedes completar el mensaje original, aportar una transcripción o añadir contexto.
   Para cambiar los adjuntos, abre otro caso con «Cambiar archivos».
4. **Leer y decidir.** La primera frase explica el veredicto. Si faltan pruebas, el panel lo indica.
   Toca los números del resumen para abrir las fuentes comprobadas. «Ver pruebas y fuentes» muestra
   las citas disponibles. En «Leer el informe completo» encontrarás todos los detalles.
   Elige **Familiar**, **Directa** o **Detallada**. «Copiar respuesta» copia el texto visible.
   «Enviar por…» abre la hoja del dispositivo con ese mismo texto cuando está disponible.
   «Compartir» da acceso a una copia dentro del propio panel. Revisa antes si el informe cita
   información privada. «Retirar acceso» impide futuras consultas de esa copia.

### Qué pasa si ya lo has visto

Antes de gastar cuota en un caso nuevo, el panel busca coincidencias con tus informes aprobados.
Compara enlaces, mensajes, transcripciones, archivos y algunas imágenes y fotogramas. Cuando encuentra
un candidato se detiene. Puedes leer el informe anterior o pulsar «Verificar igualmente» para
investigar la nueva entrada. Una fecha distinta, otro pie de foto o un recorte pueden cambiar la
conclusión. La entrada nueva nunca hereda el veredicto. Las réplicas y los reintentos van directamente
a revisión. Las propuestas de la cuenta invitada quedan fuera de esta búsqueda.

### Cuando falta algo por comprobar

- Si hay dudas sobre los hechos, verás **Sin veredicto** y el motivo cuando se conozca. Si el
  revisor aprueba expresamente los hechos y solo faltan los mensajes para redes, ya puedes leer el
  informe en privado. Hasta la aprobación completa se bloquean las respuestas, las descargas,
  las réplicas y el acceso compartido.
- **Resolver lo pendiente** abre un nuevo intento con el borrador y las observaciones anteriores.
  Se vuelve a obtener el material, se comprueba que siga siendo el mismo, se consultan otra vez las
  fuentes y se pide una revisión independiente. No se heredan aprobaciones. Puedes seguir leyendo
  el último informe aprobado mientras tanto. Las notas del revisor están en «Detalles técnicos».
- Solo se ofrece la continuación cuando se conservan los documentos, las pruebas de la revisión
  y los adjuntos necesarios. Un veto exige una investigación nueva. Tanto reanudar como empezar
  de cero requiere confirmación y usa cuota de tu plan. Los intentos anteriores se conservan.

### Trabajar con un informe

- **Comparar las versiones** muestra la imagen o el fotograma recibido junto al de una versión
  pública localizada, cuando se dispone de ambos. Consulta la fuente y el motivo para distinguir
  una leyenda equivocada, una fecha distinta, un recorte o una manipulación. El parecido, los
  cambios de plano y los metadatos por sí solos no demuestran el origen ni el uso de IA.
  Se distingue un indicio sin confirmar de una atribución documentada. Si faltan pruebas, el
  origen puede quedar sin determinar. Las dos vistas son privadas y caducan a los siete días.
- **Respuesta para WhatsApp** permite cambiar de estilo sin pedir otra verificación. El revisor ve
  las tres versiones y sus fuentes. En informes antiguos las dos versiones breves se forman con
  el titular y el enlace ya comprobados. Las copias compartidas anteriores conservan su texto.
- **¿Dónde está la prueba?** Despliega la afirmación para ver la cita en el idioma de la
  fuente, su ubicación, qué demuestra y sus límites. Se comprueba el recibo de la última
  auditoría aprobada y se extrae el texto del documento reabierto. Una frase del propio
  mensaje nunca cuenta como corroboración. Cuando hay una página de PDF o un minuto de
  un archivo multimedia explícitos, el enlace lleva esa referencia. El visor puede ignorarla.
  Los casos nuevos pueden mostrar una vista privada de la página, imagen o primer fotograma.
  Las capturas son parciales, no siempre están disponibles y caducan a los siete días.
- **Crear imagen** prepara un PNG vertical con el veredicto, la conclusión, el contexto,
  la fecha y una fuente comprobada. El QR apunta a esa fuente si la URL cabe en la tarjeta.
  Puedes guardar la imagen y, si el dispositivo lo admite, enviarla directamente.
  **Descargar PDF** incluye el resumen, los límites, las citas y enlaces a las fuentes.
  Solo están disponibles para la última versión aprobada con una respuesta verificable.
  No se insertan los adjuntos, el formulario ni enlaces al caso. Revisa el contenido antes
  de reenviarlo. Retirar el acceso al panel no revoca los archivos descargados.
- **Me han contestado** permite pegar una objeción o aportar un enlace o adjunto.
  Al confirmar, comienza un caso privado independiente con un extracto del informe y hasta
  seis fuentes anteriores. Consume cuota de la suscripción del titular. Las fuentes que se
  reutilicen deben volver a abrirse y la conclusión puede cambiar. El original y la réplica
  quedan enlazados. Al borrar uno, el otro conserva su contenido y su propia fecha de caducidad.
  El extracto se conserva en la réplica. Compartir un informe no comparte la conversación.

Las descargas, las pruebas desplegables y las réplicas están disponibles en la vista del titular.
La lectura de pruebas y la creación de archivos se ejecutan sin iniciar Claude.

| Acceso | Permisos |
|---|---|
| Mac del titular en `http://127.0.0.1:8000` | Casos, propuestas, informes, vinculación y confirmación de los créditos |
| Dispositivo vinculado en la red privada | Verificar, consultar, compartir, retirar, borrar y desvincular ese dispositivo |
| Cuenta del titular en Cloudflare Access | Gestionar casos, leer propuestas y compartir informes |
| Cuenta invitada en Cloudflare Access | Enviar, consultar y retirar propuestas privadas y ver solo las copias compartidas |

Se configura **una cuenta invitada**. Las propuestas tienen su propia tabla y su propia carpeta.
No existe una operación que las convierta en investigación. Un informe compartido incluye sus
fuentes, el análisis y las respuestas disponibles. Quedan fuera los archivos originales, las
vistas de comparación, las coincidencias, el historial, los registros del auditor y el formulario.

Desde el Mac, ve a **Ajustes → Dispositivos vinculados → Generar código**. Introdúcelo una vez
en la web HTTPS de la red privada. Dura cinco minutos y se bloquea tras cinco fallos. La vinculación dura
30 días y puede revocarse. Para el acceso exterior utiliza la identidad autorizada.

## Qué se conserva y dónde

- El **servidor** guarda SQLite y los archivos en disco local fuera de Git. Los adjuntos, las vistas previas y las
  propuestas caducan a los siete días. Los descriptores de aspecto y las huellas de las palabras
  que se extraen localmente para detectar capturas parecidas caducan con las vistas.
  Los textos, transcripciones, informes, auditorías y
  evidencias se conservan hasta los treinta días del caso. La limpieza se ejecuta al arrancar
  y cada media hora. Se puede borrar antes desde la web. Reintentar retira la copia compartida.
- El **Mac** mantiene la sesión del cliente oficial de Claude Code, la instalación versionada,
  Chromium y el modelo local de Whisper. En modo remoto procesa una copia temporal por trabajo.
  Elimina la carpeta al terminar y limpia trabajos huérfanos en el próximo arranque.
- **Claude** recibe el material necesario para investigar. Las búsquedas y consultas de fuentes
  salen a Internet. El acceso exterior opcional pasa por Cloudflare. La caducidad de Bulonator solo se
  aplica a sus propios datos. No garantiza el borrado en proveedores, copias de seguridad
  independientes, el portapapeles o los dispositivos de quien recibió el informe.

El trabajador exige la sesión personal configurada y rechaza una clave de API activa.
Utiliza `claude-opus-5-6` en la investigación, las correcciones y la auditoría. Los agentes
heredan el modelo y el trabajador comprueba el identificador comunicado por Claude Code. Si
se selecciona otro modelo, la cola se pausa. Usa una versión compatible del cliente y un plan
con acceso a Opus 5.6. Consulta la [configuración de modelos de Claude Code](https://code.claude.com/docs/en/model-config).
La cuota es la de la cuenta del titular y se comparte con su uso habitual de Claude Code.
Comprueba [Configuración → Uso](https://claude.ai/settings/usage) antes de confirmar en el Mac
que los créditos de uso adicionales están desactivados. La CLI no permite comprobar ese ajuste.
Una sesión incorrecta, permisos inesperados o falta de cuota ponen en pausa la cola. Resuelve la
causa y pulsa «Reanudar la cola». Un reintento puede volver a consumir cuota.

## Instalación local para desarrollo

Requiere Python 3.12 o 3.13, `uv`, Claude Code en la sesión personal y FFmpeg con `ffprobe`
para vídeo y audio. Ejecuta las órdenes desde `panel/`. Utiliza una carpeta de datos privada
distinta a la del trabajador remoto y un puerto libre.

```sh
uv sync --locked --extra audio --python 3.13
DATOS="$HOME/Library/Application Support/Bulonator-local"
.venv/bin/python -B -m bulonator_panel preparar --datos "$DATOS"
PLAN=max
.venv/bin/python -B -m bulonator_panel diagnostico --datos "$DATOS" --plan "$PLAN"
.venv/bin/python -B -m bulonator_panel servir --datos "$DATOS" --plan "$PLAN"
```

Abre `http://127.0.0.1:8000` en la misma máquina. El modo local confía en los procesos de
esa máquina. Usa un equipo personal y evita publicar o reenviar este puerto.
`preparar` descarga el modelo y el navegador. `diagnostico` comprueba la sesión y la carga
de los dos perfiles con `/mcp`. Ajusta `PLAN` a tu suscripción (`pro`, `max` o `ultra`). La web y el
trabajador deben usar el mismo plan. El valor predeterminado en modo local es `pro`.

## Separar la web del trabajador

La web funciona aunque el Mac esté apagado. El titular puede encolar casos y seguir leyendo
informes. El trabajador inicia SSH desde el Mac, recoge un caso cada vez y devuelve solo los
documentos permitidos. No se monta el socket Docker en la web. La imagen excluye Claude,
la llave SSH, el perfil del navegador, los datos de acceso y los casos. Un corte interrumpe el
intento activo y conserva la cola. La reanudación del caso interrumpido requiere un nuevo intento.

1. Revisa la [plantilla de Compose](despliegue/docker-compose.yml). Define el origen HTTPS, los
   identificadores de usuario y grupo, el directorio de datos y el plan en un archivo externo
   con permisos `0600`. La [guía del servidor](despliegue/README.md) explica cada variable y
   cómo preparar el almacenamiento privado.
2. Para acceso exterior, configura una aplicación de Cloudflare Access con las dos identidades
   exactas y su proveedor de acceso. Coloca `datos/access.json` con permisos `0600` fuera de
   Git. Sus campos son `host` sin esquema, `issuer` con el origen HTTPS del equipo de Access,
   `audience` de esa aplicación, `owner` y `guest` con los correos autorizados. La web valida
   la firma, el emisor, la audiencia, el tipo de token, las fechas y la identidad. El túnel
   debe exigir Access para esa misma audiencia y conservar el host exterior.
3. Genera un directorio nuevo con `.venv/bin/python -B despliegue/exportar.py /ruta/nueva`.
   Revisa el contenido y despliega desde ese directorio con las órdenes de la guía del servidor.
   Incluye `.dockerignore` si versionas el contenido exportado.
4. Compose publica la web en `127.0.0.1` del servidor. El proxy HTTPS de la red privada limita
   la red de origen, fija el host privado, conserva el origen de la petición y la cookie y
   elimina cabeceras de Access externas. La vía administrativa utiliza exclusivamente
   `control/mac.sock` con modo `0600`. El Mac necesita un destino SSH previamente verificado,
   sin interacción, con permiso para ejecutar el canal en el contenedor. El acceso a Docker
   en el servidor es privilegiado. Usa únicamente una cuenta de confianza.
5. Prepara los componentes locales en la carpeta privada del trabajador con `preparar` y
   genera una versión de la instalación. El script no modifica el agente activo.

```sh
.venv/bin/python -B -m bulonator_panel preparar
.venv/bin/python -B despliegue/preparar_mac.py --version mi-version \
  --destino usuario@host.example.org --socket /srv/ejemplo/control/mac.sock \
  --plan "$PLAN" --puerto 8000
```

Desde el directorio `panel` de la versión generada ejecuta
`.venv/bin/python -B -m bulonator_panel diagnostico --plan "$PLAN"`.
Comprueba la ruta de Claude y los argumentos del archivo `.plist` generado. Para el primer arranque,
instala ese archivo con permisos `0600` en `~/Library/LaunchAgents` y cárgalo con
`launchctl bootstrap "gui/$(id -u)" /ruta/al/archivo.plist`. El trabajador estará disponible
al iniciar sesión en el Mac. Para actualizar, conserva la versión anterior hasta comprobar
la nueva y espera a que no haya ningún trabajo en curso. El protocolo de intercambio es la
versión 2. Actualiza el servidor y el trabajador juntos. Si hay un compilador Swift en el Mac,
`preparar_mac.py` compila el lector local de texto de imágenes con Vision. Si falta, la búsqueda
sigue usando el texto disponible y el aspecto de las imágenes.

### Atajo de iPhone

En Ajustes, el titular puede descargar «Verificar con Bulonator» cuando está instalado.
Al usarlo desde la hoja de compartir, copia el texto, enlace o imagen al portapapeles local
y abre el panel. Pulsa «Pegar», revisa y confirma. Si WhatsApp no ofrece el contenido al
atajo, usa una captura o adjunta el archivo directamente desde Safari.

Para generar el atajo, usa `despliegue/atajo.py --origen` con el
origen HTTPS del panel y una ruta de salida nueva. [Firma el archivo con Atajos de macOS](https://support.apple.com/es-es/guide/shortcuts-mac/-apd455c82f02/mac)
y coloca el resultado en `datos/Verificar con Bulonator.shortcut`. Apple recibe una copia
del flujo al validarlo. El flujo solo incorpora las acciones y la URL fija del panel.

## Comprobaciones y límites del piloto

```sh
.venv/bin/python -B -m unittest discover -s tests
.venv/bin/ruff check bulonator_panel tests despliegue
.venv/bin/ruff format --check bulonator_panel tests despliegue
# Para probar la presentación con Node.js 22.7 o posterior
node --test tests/reports.test.mjs
```

Las pruebas simulan las respuestas de Claude y las identidades de la web. Para las de vídeo
se utiliza FFmpeg. Los ejemplos no necesitan credenciales ni consultas a proveedores.

Un archivo ilegible o un enlace privado puede requerir más material. Los fotogramas se
muestrean y la transcripción automática puede equivocarse, especialmente con nombres propios.
El navegador trabaja sin una sesión personal. La búsqueda inversa de imágenes y el archivo
externo de contenido están desactivados en el panel. Los informes requieren un dictamen
favorable y pruebas de reapertura. El tiempo máximo por intento es de cuarenta minutos.

La [propuesta técnica y el plan del piloto](../docs/propuesta-panel-personal.md) detallan el
contrato de la CLI, los controles de entrega y las pruebas de calidad pendientes.
