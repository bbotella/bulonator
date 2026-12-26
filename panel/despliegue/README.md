# Web y cola de Bulonator con Docker Compose

Este directorio se genera desde el proyecto principal con `panel/despliegue/exportar.py`.
El exportador reúne el código de la web, el núcleo y las dependencias de ejecución.
Las modificaciones de la aplicación se hacen en el proyecto principal y se vuelven a exportar.

## Configuración privada

Usa un archivo de entorno **fuera del repositorio y del contexto de construcción**, con
permisos `0600`. El siguiente ejemplo usa un origen de prueba. Sustituye sus valores por los
de tu instalación y usa los identificadores numéricos de una cuenta sin privilegios.

```dotenv
BULONATOR_DIR=/srv/ejemplo
BULONATOR_UID=2000
BULONATOR_GID=2000
HOME_ORIGIN=https://panel.home.arpa
CLAUDE_PLAN=pro
PANEL_PORT=8080
ADMIN_PORT=8000
```

- Crea `datos` y `control` dentro de `BULONATOR_DIR`, con permisos `0700` y el usuario y el
  grupo indicados. Usa almacenamiento local para SQLite. La web guarda los casos, las
  propuestas y los informes en `/datos` y crea el socket privado `/control/mac.sock`.
- `HOME_ORIGIN` es el origen HTTPS de la red privada, sin barra final. El proxy inverso debe
  conservar el nombre de host, el origen y las cookies. Limita la entrada a la red privada
  y elimina las cabeceras de autenticación externas de esa ruta.
- `CLAUDE_PLAN` debe coincidir con el plan configurado en el trabajador. `ADMIN_PORT` es el
  puerto en el equipo del titular y debe coincidir con `--puerto` del trabajador. Evita el
  puerto interno `8001`. La web solo se publica en `127.0.0.1` del servidor en `PANEL_PORT`.
- Para cambiar el nombre del contenedor, indica `BULONATOR_CONTAINER` y usa el mismo valor
  al preparar el trabajador con `--contenedor`. Por defecto ambos usan `bulonator-panel`.
- Para habilitar Cloudflare Access, coloca `access.json` en `datos` con permisos `0600`.
  Mantén ese archivo, las cuentas, los certificados y los casos fuera del control de versiones.

## Despliegue

Ejecuta estas órdenes en el directorio exportado con la ruta del archivo privado.

```sh
docker compose --env-file "$CONFIG" config --quiet
docker compose --env-file "$CONFIG" up --build -d
docker compose --env-file "$CONFIG" ps
```

La imagen se construye con una base fijada por su digest y dependencias con versiones y
hashes. El trabajador inicia el enlace SSH y ejecuta el canal de intercambio con
`docker exec -i bulonator-panel python -u -B -m bulonator_panel.channel`.
La web no monta el socket de Docker ni guarda credenciales de Claude.

Si el trabajador se desconecta, siguen disponibles los informes, las propuestas y la cola.
Los casos interrumpidos requieren un nuevo intento. Antes de actualizar, conserva la revisión
anterior y una copia consistente de los datos. Después comprueba la salud del contenedor, el
acceso privado, los permisos de cada cuenta habilitada y la conexión del trabajador.
