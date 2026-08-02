# Asistente local de atención por WhatsApp

Primera versión para **un operador en Windows 10**. Recibe mensajes por WhatsApp Cloud API o simulación, agrupa cada conversación abierta en una sola fila de Google Sheets, permite atención manual desde un panel y, opcionalmente, pide a Ollama local un resumen y clasificación. La IA nunca escribe al cliente.

## Alcance y límites

El sistema no aprueba, rechaza, calcula montos, promete fechas, entrena modelos, usa IA externa, OCR ni analiza imágenes/carnets. Una imagen solo registra su `media_id` para verificación humana. Meta no expone la agenda personal: los reconocidos salen exclusivamente de `data/contactos_conocidos.json`, del panel o de importaciones. La anonimización previa a Ollama es una protección adicional, no perfecta.

La cancelación del recordatorio se garantiza al usar **Ya respondí** o enviar desde el panel. Una respuesta desde otra aplicación de WhatsApp puede no ser visible y no cancelar el temporizador. Esta versión no tiene autenticación: mantenga panel y Ollama en localhost.

## Instalación (PowerShell)

Requiere Python 3.11.9 recomendado y Git. En la carpeta:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
.\iniciar_sistema.bat
```

Abra <http://127.0.0.1:8000>. Para detener, pulse `Ctrl+C`; para reiniciar, cierre y ejecute `iniciar_sistema.bat`. También puede iniciar exactamente con:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Primera prueba sin Meta

Con `APP_ENV=development`, use **Simulación local**. `59170000001` es conocido; escriba varias líneas para simular mensajes seguidos. Use otro número para comprobar “Posible cliente nuevo” y **Simular imagen**. Abra el caso para marcar respuesta, cerrarlo o confirmar contacto. Tras cerrar, otro mensaje crea un caso nuevo. Los endpoints `/dev/*` no se registran fuera de desarrollo. El reset exige literalmente `{"confirm":"BORRAR DATOS DE PRUEBA"}` y nunca ocurre por defecto.

Google Sheets es el único almacenamiento de casos. La pestaña `Casos` y sus encabezados se crean al iniciar si aún no existen. La columna “Datos técnicos” conserva el estado interno en JSON; no la edite manualmente.

## Configuración de Google Sheets

Google Sheets es el **único** almacenamiento principal de casos. El programa solicita únicamente el alcance de la API de hojas de cálculo: no obtiene acceso general a Gmail ni a todo Google Drive. La cuenta personal crea y conserva la propiedad del archivo; la cuenta de servicio recibe permiso solo sobre la hoja que usted comparta expresamente.

### 1. Crear el proyecto y la cuenta de servicio

1. Entre en [Google Cloud Console](https://console.cloud.google.com/) con su cuenta de trabajo `@gmail.com`.
2. Abra el selector de proyectos de la barra superior, pulse **Proyecto nuevo**, escriba un nombre (por ejemplo, `atencion-ia`) y pulse **Crear**.
3. Compruebe en la barra superior que ese proyecto esté seleccionado.
4. Abra **APIs y servicios → Biblioteca**, busque **Google Sheets API**, ábrala y pulse **Habilitar**. No hace falta habilitar Gmail API ni dar acceso completo a Drive.
5. Abra **IAM y administración → Cuentas de servicio**, pulse **Crear cuenta de servicio**, indique un nombre como `atencion-ia-sheets` y continúe. No necesita asignarle roles sobre el proyecto para editar una hoja compartida; termine con **Listo**.
6. Abra la cuenta recién creada y copie su correo, con formato `nombre@proyecto.iam.gserviceaccount.com`. Este es el correo que se compartirá como Editor, no su correo personal.
7. En la pestaña **Claves**, elija **Agregar clave → Crear clave nueva → JSON → Crear**. El navegador descargará un archivo JSON. Trátelo como una contraseña: no lo envíe por correo ni lo publique.

### 2. Guardar la clave de forma segura en Windows

Desde `E:\proyectos\atencionIA`, cree una carpeta `secrets` y mueva allí el archivo descargado con el nombre exacto siguiente:

```powershell
New-Item -ItemType Directory -Force .\secrets
Move-Item "$HOME\Downloads\nombre-descargado.json" ".\secrets\google-service-account.json"
```

La ruta resultante será `E:\proyectos\atencionIA\secrets\google-service-account.json`. Tanto `secrets/` como archivos con nombre de cuenta de servicio están ignorados por Git. Verifique antes de cada commit con `git status`; el JSON nunca debe aparecer. La aplicación tampoco registra el contenido de las credenciales.

### 3. Crear y compartir únicamente la hoja

1. Entre en [Google Sheets](https://sheets.google.com/) con la cuenta personal de trabajo y cree una hoja en blanco. Puede nombrar el archivo, por ejemplo, **Atención IA**; el nombre del archivo no tiene que ser `Casos`.
2. Pulse **Compartir**, pegue el correo `...iam.gserviceaccount.com` copiado anteriormente, seleccione **Editor**, desactive la notificación si Google lo permite y confirme.
3. No comparta carpetas ni todo Drive. Ese permiso individual da acceso a la cuenta de servicio únicamente a este archivo.
4. Copie el identificador que está entre `/d/` y `/edit` en la URL. Por ejemplo, en `https://docs.google.com/spreadsheets/d/IDENTIFICADOR_DE_LA_HOJA/edit`, copie solo `IDENTIFICADOR_DE_LA_HOJA`.

### 4. Configurar `.env` e iniciar

Copie `.env.example` a `.env` si todavía no existe y complete estas líneas:

```dotenv
STORAGE_PROVIDER=google_sheets
GOOGLE_SHEETS_ID=IDENTIFICADOR_DE_LA_HOJA
GOOGLE_SHEETS_WORKSHEET=Casos
GOOGLE_SERVICE_ACCOUNT_FILE=secrets/google-service-account.json
```

Instale las dependencias e inicie desde PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
.\iniciar_sistema.bat
```

Al arrancar, actualice el navegador de Google Sheets: debe aparecer una pestaña llamada **Casos** con once encabezados. Si la pestaña ya estaba vacía, se completará; si no existía, se creará. No cambie los encabezados.

### 5. Comprobar mensajes y filas

1. Con `APP_ENV=development`, envíe primero un mensaje desde **Simulación local**, o termine el webhook de Meta y escriba desde el celular autorizado.
2. Actualice la hoja. El primer mensaje de un teléfono crea una fila y un identificador `CASO-000001`.
3. Envíe otro mensaje desde el mismo teléfono: mientras el estado sea **Por atender**, debe actualizarse esa misma fila.
4. Marque el caso **Atendido** desde el panel y envíe otro mensaje: debe aparecer una fila nueva con otro identificador.
5. Los webhooks se guardan primero en `data/eventos_pendientes.jsonl` y siguen pasando por la cola existente.

### Errores comunes

- **`GOOGLE_SHEETS_ID es obligatorio`**: copie en `.env` solo el texto entre `/d/` y `/edit`, sin la URL completa, y reinicie.
- **Archivo de credenciales no encontrado**: compruebe el nombre y ejecute `Test-Path .\secrets\google-service-account.json` desde la raíz del proyecto.
- **`403 PERMISSION_DENIED`**: habilite Google Sheets API en el proyecto correcto y comparta el archivo con el correo exacto de la cuenta de servicio como **Editor**.
- **`404 Requested entity was not found`**: el ID es incorrecto o la hoja no fue compartida con esa cuenta de servicio.
- **Encabezados incompatibles**: restaure exactamente los once encabezados indicados o use una pestaña vacía; no use una hoja antigua con otra estructura.
- **No aparece `Casos`**: revise conexión, permisos y `logs/app.log`; reinicie el sistema después de corregirlos.
- **El webhook responde pero no aparece una fila**: revise `data/eventos_pendientes.jsonl` y `logs/app.log`. Los eventos fallidos quedan pendientes para recuperarse al reiniciar.
- **El JSON aparece en `git status`**: no haga commit; muévalo a `secrets/google-service-account.json`, confirme las reglas de `.gitignore` y, si alguna vez se publicó, elimine/revoque esa clave en Google Cloud y cree otra.

### Probar recordatorio en un minuto

Cambie `ACK_DELAY_MINUTES=1` y, si desea, `REMINDER_CHECK_SECONDS=10` en `.env`; reinicie, simule un reconocido y no pulse acciones. El envío real exige Meta. Las pruebas automatizadas usan mocks. Devuelva luego 10 y 30.

## Contactos CSV y VCF

La API/panel acepta CSV UTF-8 con encabezados `nombre,telefono` (también `name,phone`). Para VCF, exporte contactos desde la aplicación Contactos del celular mediante **Exportar/Compartir → vCard (.vcf)**, copie el archivo localmente y use la importación. Se normalizan dígitos y se omiten duplicados. La vista previa indica duplicados antes de confirmar; confirmar un desconocido actualiza todos sus casos abiertos sin analizar la imagen.

## Ollama local

1. Instale Ollama manualmente desde su sitio oficial; la aplicación no lo instala.
2. Ejecute `verificar_ollama.bat`.
3. Descargue el modelo con `descargar_modelo_ollama.bat` o `ollama pull llama3.2:1b` (puede tardar y ocupar más de 1 GB).
4. Pruebe: `ollama run llama3.2:1b "Responde OK"`.
5. Mantenga `OLLAMA_BASE_URL=http://127.0.0.1:11434` y compruebe `netstat -ano | findstr 11434`: debe escuchar solo localmente.

Use `AI_PROVIDER=ollama` para activar o `disabled` para desactivar y reinicie. Puede cambiar manualmente `OLLAMA_MODEL=llama3.2:3b`, tras descargarlo, y volver a `llama3.2:1b`; nunca se cambia ni descarga solo. El modelo 1B es preferible en este equipo. Hay una sola llamada simultánea, debounce y límite de texto. Si Ollama falta, falla o devuelve JSON inválido, Google Sheets, webhook y panel continúan y el caso queda para revisión/reanálisis.

## Configuración de Meta (prueba segura)

No se probó contra Meta sin credenciales. Recomendación: no toque aún el número laboral.

1. En Meta for Developers cree/elija una app, agregue **WhatsApp** y localice el número de prueba.
2. Añada y verifique su celular como destinatario. Según la configuración, este celular actúa como cliente que escribe al número de Meta, no como número empresarial conectado.
3. Copie el **Phone Number ID** a `META_PHONE_NUMBER_ID` y el token temporal a `META_ACCESS_TOKEN`.
4. Cree una cadena privada propia para `META_VERIFY_TOKEN`; configure expresamente la versión vigente en `META_GRAPH_API_VERSION` (no está hardcodeada).
5. Para firma, coloque App Secret en `META_APP_SECRET` y `META_VALIDATE_SIGNATURE=true`.
6. Exponga FastAPI por HTTPS usando ngrok o Cloudflare Tunnel y establezca `PUBLIC_BASE_URL`. Configure en Meta `PUBLIC_BASE_URL/webhook`, el verify token y suscríbase a `messages`.
7. Envíe desde el celular autorizado, revise `logs/app.log` y la pestaña `Casos`, y pruebe el envío manual del panel.

Un túnel usual expone toda la aplicación: es un riesgo. Use reglas del túnel/proxy que publiquen solo `/webhook`; no publique el panel, la cuenta de servicio, archivos `data/` ni el puerto 11434. La URL de envío usa exclusivamente la versión configurada. Tokens nunca se guardan en Google Sheets ni se imprimen completos.

## Pruebas y operación

```powershell
.\ejecutar_pruebas.bat
# o
.\.venv\Scripts\python.exe -m pytest -q
Get-Content .\logs\app.log -Tail 100
Get-Content .\data\eventos_pendientes.jsonl
```

El JSONL conserva eventos antes de escribir en Google Sheets y los pendientes se recuperan al iniciar. Líneas dañadas van a `.quarantine`. Si Google no está disponible, conserve el JSONL, revise los logs y reinicie cuando vuelva la conexión. No edite el JSON técnico manualmente.

## Archivos principales

- `app/main.py`: API, webhook, ciclo de vida y panel.
- `app/services/google_sheets_service.py`: pestaña única de casos, autenticación de cuenta de servicio y operaciones por fila.
- `case_service.py`, `automatic_messages_service.py`: casos y plantillas controladas.
- `contacts_service.py`: JSON, CSV y vCard.
- `whatsapp_service.py`: firma HMAC y envío Cloud API.
- `pending_events_service.py`: recuperación JSONL.
- `ai_analysis_service.py`, `ollama_service.py`, `privacy_service.py`: cola única, JSON validado y anonimización.
- `app/static/`: HTML/CSS/JS sin framework.

## Protección y mantenimiento

Proteja Windows con contraseña; no sincronice `data/` con servicios públicos; haga backups controlados; mantenga `.env`, logs, media y conversaciones fuera de Git. No exponga el panel. Borre medios locales (si en el futuro habilita descarga) únicamente dentro de `data/media` con el servidor detenido. Los datos y logs están ignorados por Git.

Limitaciones: una sola instancia local debe escribir en la hoja; una caída de red retrasa escrituras; no se observa toda respuesta hecha fuera del panel; no hay autenticación; el envío real y webhooks necesitan credenciales/túnel; Ollama requiere instalación/modelo manuales; imágenes no se descargan ni validan. Ninguna IA se entrena y ninguna conversación se manda a una API externa de IA.

## Garantías operativas de esta revisión

Los webhooks se registran primero en JSONL y se incorporan a una única cola interna; un solo worker los procesa en orden. La creación o actualización completa de cada caso ocurre dentro de una transacción bloqueada en el proceso y persistida en Google Sheets, evitando identificadores repetidos y mensajes perdidos. Tanto webhook como simulador pasan por el mismo flujo: guardado, solicitud controlada de carnet y programación IA.

El análisis usa un debounce reiniciable por caso (`AI_DEBOUNCE_SECONDS`): un mensaje nuevo cancela la espera anterior, la versión evita aplicar resultados antiguos y el bloqueo de IA permite una sola llamada a Ollama. Al iniciar se reprograman casos con `ai_pending=true`. Una solicitud de carnet fallida no se marca enviada y se reintenta exclusivamente desde el botón del detalle.

Si `contactos_conocidos.json` está dañado, se crea una copia con nombre `contactos_conocidos.corrupto_FECHA.json`, aparece una alerta y se bloquean solicitudes automáticas de carnet. El original no se sustituye: detenga el servidor, corrija el JSON o restaure una copia y reinicie.

## Modo de envío de WhatsApp

En desarrollo, `META_SEND_MODE=mock` permite probar solicitudes de carnet, confirmaciones y mensajes manuales sin credenciales: se guardan como enviados con un identificador `mock-message-UUID`, pero **no salen por WhatsApp**. El panel muestra una advertencia visible mientras este modo está activo.

Para conectar Meta debe cambiar expresamente `.env` a `META_SEND_MODE=real`, completar `META_ACCESS_TOKEN`, `META_PHONE_NUMBER_ID` y `META_GRAPH_API_VERSION`, y reiniciar. El sistema nunca cambia automáticamente a modo real. En producción se recomienda verificar esta variable de manera explícita antes de iniciar.
