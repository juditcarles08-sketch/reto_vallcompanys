# Guía del agente Recordatorios

Este agente debe permitir crear recordatorios que lleguen al reloj y suenen allí, manteniendo una conversación simple con estado y datos válidos de fecha, hora y tono.

## Objetivo

Implementar un agente conversacional `Recordatorios` que permita crear recordatorios.

La plantilla gestiona automáticamente el estado entre mensajes. Vuestra implementación debe conservar los datos del recordatorio mientras el usuario lo completa o corrige.

## Archivos de este agente

- `ReminderAgent.py`
- `ReminderPrompt.py`
- `REGLAS_RETO_RECORDATORIOS.md`

## Qué ya tenéis hecho

En `app.py` ya están resueltos:

- llamada al LLM
- routing cuando `selected_agent == "Recordatorios"`
- helpers hacia `brain`
- helpers para crear, consultar y cancelar recordatorios

## JSON que recibe el agente

La plantilla entrega la propuesta del LLM en `self.chatGPTResponse`. Desarrollad
`ReminderPrompt.py` para interpretar el mensaje y actualizar esta estructura:

```json
{
  "ModelName": "Recordatorios",
  "ModelParms": {
    "Estado": "REM_CAPTURE",
    "Validado": "No",
    "Reminder": {
      "ReminderId": "",
      "Texto": "Reunión",
      "Fecha": "20-08-2026",
      "Hora": "15:00",
      "Tono": "tono1"
    }
  },
  "Message_text": "Voy a comprobar el recordatorio.",
  "Message_voice": "Voy a comprobarlo."
}
```

Es un ejemplo de estructura: la fecha debe estar en el futuro al crear el recordatorio.
`Texto` puede ser `""`; `ReminderId` queda vacío al crear y se obtiene de Brain después.
Dentro de `validateResponse()`, tras comprobar la estructura:

```python
model_parms = self.chatGPTResponse["ModelParms"]
reminder = model_parms["Reminder"]
hora_recibida = reminder["Hora"]
```

No confiéis en `Validado` ni en el estado propuesto por el LLM: vuestro código debe
comprobar los datos antes de actuar. Definid vosotros qué devuelve `validateReminder()`
y cómo utiliza ese resultado `validateResponse()`.

## Endpoints de Brain disponibles

`app.py` ya os da estos helpers mediante `self.brain_api`. No importéis funciones de
`app.py` ni construyáis peticiones HTTP: los helpers añaden URL, token y `device_id`.
Por ejemplo, para la consulta opcional, desde un método de `ReminderAgent`:

```python
resultado = self.brain_api["list_reminders"](limit=5)
recordatorios = resultado["reminders"]
```

Devuelven diccionarios de Python. Si la petición falla, lanzan una excepción;
no anunciéis que se ha creado o cancelado algo sin una respuesta de éxito.

- `list_reminders(include_closed=False, limit=10)`
  Entrada:
  `include_closed`: si queréis incluir cancelados/cerrados.
  `limit`: número máximo de resultados.
  Devuelve: un JSON con `count` y `reminders`, donde cada recordatorio incluye `reminder_id`, `text`, `scheduled_at`, `status` y `tone` si existe.
  Tipos de entrada:
  `include_closed`: `boolean`
  `limit`: `int`
  Tipos devueltos:
  `count`: `int`
  `reminders`: `array<object>`
  cada elemento de `reminders`:
  `reminder_id`: `string`
  `device_id`: `string`
  `text`: `string`
  `scheduled_at`: `string` con formato ISO de `datetime`
  `status`: `string`
  `shown_at`: `string | null` con formato ISO de `datetime`
  `dismissed_at`: `string | null` con formato ISO de `datetime`
  `tone`: `string`

- `create_reminder(text, scheduled_at, tone="tono1", metadata=None)`
  Entrada:
  `text`: texto del recordatorio; puede ser `""` para una alarma sin texto.
  `scheduled_at`: fecha y hora del recordatorio, por ejemplo `2026-08-20 15:00`.
  `tone`: `tono1`, `tono2` o `tono3`.
  `metadata`: opcional.
  Devuelve: un JSON con `reminder`, incluyendo `reminder_id`, `device_id`, `text`, `scheduled_at`, `status` y `tone`.
  Tipos de entrada:
  `text`: `string`
  `scheduled_at`: `string`
  `tone`: `string`
  `metadata`: `object`
  `reminder`: `object` con los mismos campos y tipos que cada elemento de `reminders` en la consulta anterior.

- `cancel_reminder(reminder_id)`
  Entrada: `reminder_id`.
  Devuelve: un JSON con `updated` y `reminder`.
  El recordatorio queda con estado cancelado para que no vuelva a mostrarse en el reloj.
  Tipos de entrada:
  `reminder_id`: `string | int`
  `updated`: `boolean`; `reminder`: `object` con los mismos campos y tipos de la consulta.

### Formato recomendado de fecha y hora

Enviad `scheduled_at` como `YYYY-MM-DD HH:MM`, o `YYYY-MM-DD HH:MM:SS` si incluye
segundos. Ejemplo: `Fecha = "20-08-2026"` y `Hora = "15:00"` se convierten en
`"2026-08-20 15:00"`. Validar significa comprobar una fecha y hora reales, no solo su
aspecto, y que el instante esté en el futuro.

La plantilla añade al prompt la fecha y hora actuales del ordenador. Interpretar
expresiones como «en 10 minutos» sigue siendo la mejora opcional de lenguaje natural;
el mínimo obligatorio permite indicar fecha y hora concretas, también sin texto.

## Qué tenéis que desarrollar

La clase base no implementa la lógica del agente. Debéis implementar, como mínimo:

- `validateResponse()`: validar y normalizar la respuesta del LLM, y decidir el estado siguiente.
- `validateReminder()`: validar los datos y reglas del recordatorio.
- `processResponse()`: ejecutar la creación real o cerrar la conversación cuando el estado lo requiera.

Podéis crear los helpers y archivos auxiliares que prefiráis. La plantilla no obliga a
usar una estructura interna concreta; `app.py` solo orquesta el ciclo de LLM,
validación, procesado y devolución del resultado.

### Responsabilidad de `validateResponse()`

Debe ser vuestra capa de control de la respuesta del LLM. Como mínimo, debe:

- comprobar que la respuesta tenga la estructura esperada
- mantener `ModelName = Recordatorios`
- conservar o normalizar `ModelParms`, `Reminder`, `Estado`, `Validado`, `Message_text` y `Message_voice`
- detectar estados inválidos o datos incompletos
- llamar a `validateReminder()` cuando corresponda
- decidir si el recordatorio sigue en captura, pasa a confirmación, se crea o se rechaza
- preparar una respuesta clara para el reloj

### Responsabilidad de `validateReminder()`

Aquí debe ir la validación real del recordatorio.

Debe contemplar, como mínimo:

- validar formato real de fecha
- validar formato real de hora
- validar que el instante quede en el futuro
- permitir recordatorios sin texto cuando el usuario solo quiera una alarma

Como mejoras opcionales, podéis aceptar formas más naturales de fecha y hora y mejorar las cancelaciones o consultas.

### Responsabilidad de `processResponse()`

Debe ejecutar los efectos reales solo después de validar el estado. Como mínimo:

- si el estado es `REM_EXIT`, debe llamar a `self.end_conversation()`
- si el estado es `REM_CREATE`, debe comprobar que el recordatorio sigue validado antes de llamar al helper `create_reminder(...)`
- tras crear el recordatorio, debe mostrar un mensaje final y decidir si sigue o cierra la conversación
- en estados de captura, confirmación o error, no debe crear ningún recordatorio

Las consultas y cancelaciones son opcionales. Si las implementáis, podéis tratar
`REM_INFO_LIST` y `REM_CANCEL` dentro de `processResponse()` o mediante helpers propios.

### Cuándo cambiar de estado

Si falta fecha u hora, no son válidas o están en el pasado, mantened `REM_CAPTURE`
y pedid aclaración. Una vez válidas, mostrad el resumen en `REM_CONFIRM`.
Solo pasad a `REM_CREATE` cuando el usuario confirme ese resumen; si corrige un dato,
revalidádlo y pedid confirmación de nuevo. El texto vacío no es un dato que falte.

Ejemplo de creación desde `processResponse()` o un helper propio, **solo después de
validar y confirmar**, con `scheduled_at` ya normalizado:

```python
resultado = self.brain_api["create_reminder"](
    text=reminder["Texto"], scheduled_at=scheduled_at, tone=reminder["Tono"],
)
reminder["ReminderId"] = resultado["reminder"]["reminder_id"]
self.set_message("Recordatorio creado.", "Recordatorio creado.")
```

No debéis programar la alarma ni enviar nada al reloj: Brain y el firmware ya se
encargan de mostrar y reproducir el recordatorio creado cuando llegue su momento.

## Estados principales

- `REM_WAITING_REQUEST`
  El usuario aún no ha dejado claro si quiere crear, consultar o cancelar un recordatorio.

- `REM_CAPTURE`
  El agente está capturando o corrigiendo los datos del recordatorio: texto, fecha, hora y tono.
  El texto puede ir vacío si el usuario solo quiere una alarma sin mensaje.

- `REM_CONFIRM`
  El recordatorio ya parece coherente y se muestra un resumen para que el usuario confirme.

- `REM_CREATE`
  El usuario ya ha confirmado y el backend debe intentar crear el recordatorio real.

- `REM_INFO_LIST`
  El agente consulta y muestra recordatorios ya creados para ese reloj.

- `REM_CANCEL`
  El agente intenta cancelar un recordatorio existente.

- `REM_EXIT`
  El usuario quiere salir del agente. Este estado debe terminar la conversación activa del agente.

## Mejoras opcionales implementadas

- Se pueden consultar los cinco recordatorios activos más recientes y cancelar un
  recordatorio si el usuario indica su identificador.
- Se interpretan fechas relativas como «mañana a las nueve», «pasado mañana» y
  duraciones como «en diez minutos», usando la hora local de España.
- Expresiones como «esta tarde» sin una hora concreta no inventan una hora: el agente
  conserva la fecha y pregunta la hora exacta.
- Toda creación sigue mostrando un resumen y requiere confirmación explícita. Si Brain
  no confirma la operación, el agente no anuncia que se haya creado.

## Cierre de conversación

Mientras siga activa la conversación, el usuario continúa en este agente. Cuando
quiera salir, llamad a `self.end_conversation()` desde `processResponse()`.
También podéis llamarla tras crear el recordatorio; no mientras faltan datos o
confirmación. Brain gestiona el borrado y permite elegir otro agente en el siguiente
mensaje, como explica [GUIA_PARTICIPANTES.md](../GUIA_PARTICIPANTES.md#conversación-y-cambio-de-agente).

## Tonos disponibles

El reloj acepta `tono1`, `tono2` y `tono3`. Si no se indica tono o no es válido, usad `tono1`.
