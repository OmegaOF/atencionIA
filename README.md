# Asistente local de atención por WhatsApp

Primera versión para **un operador en Windows 10**. Recibe mensajes por WhatsApp Cloud API o simulación, agrupa cada conversación abierta en una sola fila de Excel, permite atención manual desde un panel y, opcionalmente, pide a Ollama local un resumen y clasificación. La IA nunca escribe al cliente.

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

El libro se crea en `data/casos_whatsapp.xlsx`: una hoja `Casos`, diez columnas visibles y una técnica oculta. Conviene cerrar Excel mientras el servicio escribe; Windows puede bloquearlo, tras lo cual se reintenta y el evento permanece en JSONL. Recupere cerrando Excel y reiniciando. Backups rotativos están en `data/backups`; para uno controlado, detenga el servidor y copie el XLSX.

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

Use `AI_PROVIDER=ollama` para activar o `disabled` para desactivar y reinicie. Puede cambiar manualmente `OLLAMA_MODEL=llama3.2:3b`, tras descargarlo, y volver a `llama3.2:1b`; nunca se cambia ni descarga solo. El modelo 1B es preferible en este equipo. Hay una sola llamada simultánea, debounce y límite de texto. Si Ollama falta, falla o devuelve JSON inválido, Excel, webhook y panel continúan y el caso queda para revisión/reanálisis.

## Configuración de Meta (prueba segura)

No se probó contra Meta sin credenciales. Recomendación: no toque aún el número laboral.

1. En Meta for Developers cree/elija una app, agregue **WhatsApp** y localice el número de prueba.
2. Añada y verifique su celular como destinatario. Según la configuración, este celular actúa como cliente que escribe al número de Meta, no como número empresarial conectado.
3. Copie el **Phone Number ID** a `META_PHONE_NUMBER_ID` y el token temporal a `META_ACCESS_TOKEN`.
4. Cree una cadena privada propia para `META_VERIFY_TOKEN`; configure expresamente la versión vigente en `META_GRAPH_API_VERSION` (no está hardcodeada).
5. Para firma, coloque App Secret en `META_APP_SECRET` y `META_VALIDATE_SIGNATURE=true`.
6. Exponga FastAPI por HTTPS usando ngrok o Cloudflare Tunnel y establezca `PUBLIC_BASE_URL`. Configure en Meta `PUBLIC_BASE_URL/webhook`, el verify token y suscríbase a `messages`.
7. Envíe desde el celular autorizado, revise `logs/app.log` y el Excel, y pruebe el envío manual del panel.

Un túnel usual expone toda la aplicación: es un riesgo. Use reglas del túnel/proxy que publiquen solo `/webhook`; no publique el panel, Excel, archivos `data/` ni el puerto 11434. La URL de envío usa exclusivamente la versión configurada. Tokens nunca se guardan en Excel ni se imprimen completos.

## Pruebas y operación

```powershell
.\ejecutar_pruebas.bat
# o
.\.venv\Scripts\python.exe -m pytest -q
Get-Content .\logs\app.log -Tail 100
Get-Content .\data\eventos_pendientes.jsonl
```

El JSONL conserva eventos antes de Excel y los pendientes se recuperan al iniciar. Líneas dañadas van a `.quarantine`. Si Excel queda bloqueado, ciérrelo, conserve el JSONL, revise logs y reinicie. No edite el JSON técnico manualmente.

## Archivos principales

- `app/main.py`: API, webhook, ciclo de vida y panel.
- `app/services/excel_service.py`: hoja única, bloqueo, escritura atómica y backups.
- `case_service.py`, `automatic_messages_service.py`: casos y plantillas controladas.
- `contacts_service.py`: JSON, CSV y vCard.
- `whatsapp_service.py`: firma HMAC y envío Cloud API.
- `pending_events_service.py`: recuperación JSONL.
- `ai_analysis_service.py`, `ollama_service.py`, `privacy_service.py`: cola única, JSON validado y anonimización.
- `app/static/`: HTML/CSS/JS sin framework.

## Protección y mantenimiento

Proteja Windows con contraseña; no sincronice `data/` con servicios públicos; haga backups controlados; mantenga `.env`, logs, media y conversaciones fuera de Git. No exponga el panel. Borre medios locales (si en el futuro habilita descarga) únicamente dentro de `data/media` con el servidor detenido. Los datos y logs están ignorados por Git.

Limitaciones: almacenamiento Excel para un operador; bloquear el libro retrasa escrituras; no se observa toda respuesta hecha fuera del panel; no hay autenticación; el envío real y webhooks necesitan credenciales/túnel; Ollama requiere instalación/modelo manuales; imágenes no se descargan ni validan. Ninguna IA se entrena y ninguna conversación se manda a una API externa de IA.

## Garantías operativas de esta revisión

Los webhooks se registran primero en JSONL y se incorporan a una única cola interna; un solo worker los procesa en orden. La creación o actualización completa de cada caso ocurre dentro de una transacción bloqueada de Excel, evitando identificadores repetidos y mensajes perdidos. Tanto webhook como simulador pasan por el mismo flujo: guardado, solicitud controlada de carnet y programación IA.

El análisis usa un debounce reiniciable por caso (`AI_DEBOUNCE_SECONDS`): un mensaje nuevo cancela la espera anterior, la versión evita aplicar resultados antiguos y el bloqueo de IA permite una sola llamada a Ollama. Al iniciar se reprograman casos con `ai_pending=true`. Una solicitud de carnet fallida no se marca enviada y se reintenta exclusivamente desde el botón del detalle.

Si `contactos_conocidos.json` está dañado, se crea una copia con nombre `contactos_conocidos.corrupto_FECHA.json`, aparece una alerta y se bloquean solicitudes automáticas de carnet. El original no se sustituye: detenga el servidor, corrija el JSON o restaure una copia y reinicie.

## Modo de envío de WhatsApp

En desarrollo, `META_SEND_MODE=mock` permite probar solicitudes de carnet, confirmaciones y mensajes manuales sin credenciales: se guardan como enviados con un identificador `mock-message-UUID`, pero **no salen por WhatsApp**. El panel muestra una advertencia visible mientras este modo está activo.

Para conectar Meta debe cambiar expresamente `.env` a `META_SEND_MODE=real`, completar `META_ACCESS_TOKEN`, `META_PHONE_NUMBER_ID` y `META_GRAPH_API_VERSION`, y reiniciar. El sistema nunca cambia automáticamente a modo real. En producción se recomienda verificar esta variable de manera explícita antes de iniciar.
