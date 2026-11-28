# Guía del agente PedidoPienso

Este agente debe permitir mantener una conversación para preparar, validar y crear pedidos de pienso para una granja, respetando las reglas de negocio y el estado conversacional.

## Objetivo

Implementar un agente conversacional `PedidoPienso` que:

- reciba peticiones desde `brain`
- valide un pedido
- cree el pedido al confirmar
- permita salir del agente

La plantilla gestiona automáticamente el estado entre mensajes. Vuestra implementación debe conservar los datos del pedido mientras el usuario lo completa o corrige.

## Archivos de este agente

- `PedidoPiensoAgent.py`
- `PedidoPiensoPrompt.py`
- `REGLAS_RETO_PEDIDO_PIENSO.md`

## Qué ya tenéis hecho

En `app.py` ya están resueltos:

- llamada al LLM
- helpers hacia `brain`
- helper `create_pedido(...)` hacia `/participant_api/pedidos`
- routing cuando `selected_agent == "PedidoPienso"`

## Qué tenéis que desarrollar

La clase base no implementa la lógica del agente. Debéis implementar, como mínimo:

- `PedidoPiensoPrompt.py`: instrucciones para interpretar el mensaje y actualizar el JSON sin inventar datos. La llamada al LLM ya está resuelta.
- `validateResponse()`: validar y normalizar la respuesta del LLM, y decidir el estado siguiente.
- `validatePedido()`: aplicar todas las reglas obligatorias de negocio.
- `processResponse()`: ejecutar acciones reales solo cuando el estado sea válido, como crear el pedido o cerrar la conversación.

Podéis crear, modificar o eliminar helpers internos según os convenga. Por ejemplo,
podéis separar matching, consultas a Brain, normalización, creación del pedido o mensajes
en las funciones y archivos que prefiráis. `app.py` solo necesita que el agente conserve
el contrato de entrada y que, al final, pueda devolver `build_result()`.

## Estructura exacta del pedido

Para evitar diferencias entre grupos, tomad esta estructura como contrato del agente:

```json
{
  "Granja": "",
  "FechaPedido": "",
  "LoteGranja": "",
  "Lineas": [
    {
      "Pienso": "",
      "LineasPienso": [
        {
          "Kilos": "",
          "Silo": ""
        }
      ]
    }
  ],
  "Observaciones": ""
}
```

Interpretación de cada campo:

- `Granja`: código o texto que identifica la granja que el usuario quiere usar.
- `FechaPedido`: fecha de entrega solicitada. Si la completáis, usad formato `YYYYMMDD`.
- `LoteGranja`: lote activo de la granja.
- `Lineas`: agrupación por pienso.
- `LineasPienso`: reparto de ese pienso en uno o varios silos.
- `Observaciones`: campo libre opcional.

El pedido no es el JSON completo del LLM: va dentro de `ModelParms["Pedido"]`,
que es una **lista de pedidos**. En el caso básico contiene un solo pedido;
varios piensos van dentro de sus `Lineas`, no en pedidos separados.

Ejemplo completo de respuesta del LLM (solo ilustra la estructura, no garantiza
que esos datos cumplan las reglas de una granja real):

```json
{
  "ModelName": "PedidoPienso",
  "ModelParms": {
    "Estado": "PP_CAPTURE",
    "Validado": "No",
    "Pedido": [{
      "Granja": "0004",
      "FechaPedido": "20260819",
      "LoteGranja": "03",
      "Lineas": [
        { "Pienso": "CC-31", "LineasPienso": [
          { "Kilos": "6000", "Silo": "1" },
          { "Kilos": "4000", "Silo": "2" }
        ] },
        { "Pienso": "CC-32", "LineasPienso": [
          { "Kilos": "2000", "Silo": "3" }
        ] }
      ],
      "Observaciones": "Urgente"
    }]
  },
  "Message_text": "Voy a comprobar el pedido.",
  "Message_voice": "Voy a comprobarlo."
}
```

Dentro de `validateResponse()`, después de comprobar la estructura:

```python
model_parms = self.chatGPTResponse["ModelParms"]
pedidos = model_parms["Pedido"]
if pedidos:
    pedido = pedidos[0]
    granja_recibida = pedido["Granja"]
```

Que el JSON contenga una granja o un pienso no significa que existan: debéis resolver
sus códigos oficiales y validarlos. Definid vosotros qué devuelve `validatePedido()`
y cómo usa ese resultado `validateResponse()`.

### Responsabilidad de `validateResponse()`

La plantilla deja esta función sin implementar. Debe ser vuestra capa de control de la
respuesta del LLM. Como mínimo, debe:

- comprobar que la respuesta del LLM tenga la estructura esperada
- mantener `ModelName = PedidoPienso`
- conservar o normalizar `ModelParms`, `Pedido`, `Estado`, `Validado`, `Message_text` y `Message_voice`
- detectar estados inválidos o datos incompletos
- llamar a `validatePedido()` cuando corresponda
- decidir si el pedido sigue en captura, pasa a confirmación, se crea o se rechaza
- preparar una respuesta clara para el reloj

La estrategia concreta es decisión de cada grupo, pero el agente no debe pasar a
`PP_CREATE` mientras el pedido no sea válido.

### Responsabilidad de `validatePedido()`

Aquí es donde debe ir toda la lógica de negocio real del pedido.

Comprobad granja vigente, lote activo, silos y capacidades, piensos y programa del
circuito, etapas y límites de kilos. La lista completa está en
[REGLAS_RETO_PEDIDO_PIENSO.md](REGLAS_RETO_PEDIDO_PIENSO.md).
`validateResponse()` decide estructura y flujo; `validatePedido()` decide la validez
de negocio. No crea pedidos.

### Responsabilidad de `processResponse()`

La plantilla deja esta función sin implementar. Debe ejecutar los efectos reales solo
después de validar el estado. Como mínimo:

- si el estado es `PP_EXIT`, debe llamar a `self.end_conversation()`
- si el estado es `PP_CREATE`, debe comprobar que el pedido sigue validado antes de llamar al helper `create_pedido(...)`
- tras crear el pedido, debe construir un mensaje final y decidir si sigue o cierra la conversación
- en estados de captura, confirmación, error o consulta, no debe crear ningún pedido

Podéis implementar este flujo en esta función directamente o repartirlo en helpers propios.

## Flujo recomendado para evitar ambigüedades

El flujo recomendado del agente es este:

1. pedir o resolver la granja
2. validar que la granja existe
3. cargar lote activo, silos y programa de esa granja
4. pedir el pienso
5. validar si ese pienso encaja con la granja y con la etapa
6. pedir kilos y silo
7. validar capacidades, límites y programa
8. mostrar resumen
9. pedir confirmación
10. crear pedido

Si faltan datos o hay un error, mantened `PP_CAPTURE` y pedid el dato necesario.
Si hay varios candidatos de matching o lotes activos, pedid una elección sin decidir
por el usuario. Solo pasad a `PP_CONFIRM` al tener un pedido completo y válido;
solo a `PP_CREATE` cuando el usuario confirme ese resumen. Si corrige algo,
revalidádlo y mostrad un nuevo resumen antes de crear.

Si implementáis el mensaje informativo opcional, lo natural es mostrarlo justo después de validar la granja y antes de pedir el pienso.

## Resolución obligatoria de granja, pienso y silo

El usuario habla al reloj y Brain envía al agente una transcripción de voz. Esa
transcripción puede contener errores, abreviaturas o nombres en lugar de códigos.

Antes de validar o crear un pedido, el agente debe transformar lo que ha dicho el
usuario en el valor oficial que existe en la BBDD.

Debe resolver:

- `Granja`: código oficial, por ejemplo `0009`
- `Pienso`: código oficial, por ejemplo `CC-31`
- `Silo`: identificador oficial, por ejemplo `2`

El usuario puede indicar un código, un nombre o una aproximación. Por ejemplo:

| Texto recibido | Valor oficial esperado |
| --- | --- |
| `granja 9` | `0009` |
| `granja los olivos` | `0009` |
| `pienso crecimiento 31` | `CC-31` |
| `silo dos` | `2` |

### Cómo obtener las opciones válidas

No inventéis valores. Debéis comparar el texto del usuario contra los datos devueltos
por Brain:

- Granjas: `get_farms(...)`
- Piensos: `get_piensos()`
- Silos: `get_farm_silos(codigo_granja)`

Podéis usar `jellyfish` u otra técnica de similitud. Es recomendable construir un
texto de comparación que incluya código y descripción. Por ejemplo:

```text
0009 - Los Olivos
CC-31 - Crecimiento engorde
2 - Silo 2
```

### Resultado de la resolución

- Si existe una coincidencia clara, guardad y usad solo el valor oficial.
- Si no hay una coincidencia fiable, pedid al usuario que lo aclare.
- Si hay varios candidatos posibles, mostrad las opciones y pedid que elija.
- Nunca seleccionéis una granja, pienso o silo de forma arbitraria.

El texto combinado solo se usa internamente para buscar coincidencias. Al llamar a
Brain o crear el pedido debéis enviar solo los valores oficiales:

```text
get_farm_silos("0009")
get_farm_lots("0009")
get_farm_program("0009")

granja = "0009"
pienso = "CC-31"
silo = "2"
```

La resolución no permite saltarse las reglas de negocio: una coincidencia aproximada
sigue teniendo que validar granja vigente, lote activo, etapa, pienso, silo,
capacidades y kilos.

Consultad también el documento de reglas del agente PedidoPienso.

## Endpoints de Brain disponibles

`app.py` ya os da los siguientes helpers, que debéis usar para obtener los datos de granjas, piensos, etc.:

Desde un método de `PedidoPiensoAgent`, se llaman a través de `self.brain_api`:

```python
resultado = self.brain_api["get_farm_lots"]("0001")
lotes = resultado["lots"]
lotes_activos = [lote for lote in lotes if lote["Estado"] is True]
```

El helper realiza la petición HTTP y devuelve un diccionario; no importéis funciones
de `app.py` ni construyáis URLs, tokens o conexiones a la BBDD. Enviad solo el código
oficial de granja. `Estado` es booleano: `True` significa activo, `False` inactivo.
Si la petición falla, el helper lanza una excepción: no anunciéis una creación correcta
si no habéis recibido una respuesta de éxito.

### Consultas

Todos devuelven un diccionario. En las consultas de listas, `count` es `int` y la
colección indicada es una lista de diccionarios (`array<object>`).

| Helper | Entrada | Resultado |
| --- | --- | --- |
| `get_farms(vigente_only=True)` | `vigente_only`: `bool`, opcional | `count` y `farms`; por defecto solo granjas vigentes |
| `get_farm(granja)` | Código de granja: `str` | `farm`: diccionario de la granja; error si no existe |
| `get_farm_lots(granja)` | Código de granja: `str` | `count` y `lots`; seleccionar activo o pedir elección si hay varios |
| `get_farm_silos(granja)` | Código de granja: `str` | `count` y `silos`, con sus capacidades |
| `get_farm_program(granja)` | Código de granja: `str` | `program`: diccionario con `program_type` (`str`), `farm` y `rows` (lista de filas) |
| `get_piensos()` | Ninguna; no admite filtros | `count` y `piensos`; siempre el catálogo completo |

Campos de cada objeto o fila devueltos:

| Datos | Campos y tipos |
| --- | --- |
| Granja (`farm` o elemento de `farms`) | `Granja`, `Nombre`, `TipoGranja`, `Localidad`: `string`; `Vigente`: `boolean` |
| Lote | `Granja`, `Lote`: `string`; `Estado`: `boolean`; `FechaEntrada`: `string` ISO de fecha/hora; `Cantidad`: `int` |
| Silo | `Granja`: `string`; `Silo`, `Capacidad`: `int` |
| Fila de programa `MADRES` | `Granja`, `Pienso`, `Descripcion`: `string`; `Silo`: `int` |
| Fila de programa `ENGORDE` | `Granja`, `Pienso`, `Descripcion`: `string`; `Etapa`, `Prevista`, `Real`, `DesvioInf`, `Desvio`: `int` |
| Pienso | `Pienso`, `Descripcion`: `string`; `Principal`, `Medicado`: `boolean`; `Etapa`: `int` o `null` |

En Python, los tipos JSON `string`, `boolean` y `null` se reciben como `str`,
`bool` y `None`. Las fechas recibidas son texto, no objetos `datetime`.

### Crear el pedido

`create_pedido(granja, fecha_pedido, lote_granja, lines, metadata=None, observaciones="")`:

- `granja`, `lote_granja`: códigos oficiales (`str`); `fecha_pedido`: `str` en `YYYYMMDD`.
- `lines`: lista plana de líneas; `pienso`: `str`, `kilos`: `int | float`, `silo`: `str | int`.
- `metadata`: diccionario opcional; `observaciones`: texto opcional que Brain guarda en la BBDD.
- Devuelve `pedido`: diccionario con `pedido_id` (`int`), `granja`, `fecha_pedido`, `lote_granja`, `observaciones` (`str`), `kilos_totales` (`float`) y `lineas` (lista de líneas con `pienso`: `str`, `kilos`: `float`, `silo`: `str | int`).

Ejemplo de `lines`:

```python
lines = [
    {"pienso": "CC-21", "kilos": 6000, "silo": "1"},
    {"pienso": "CC-21", "kilos": 4000, "silo": "2"},
]
```

Ejemplo de llamada desde `processResponse()` o un helper propio, **solo después de
validar el pedido y comprobar la confirmación**:

```python
resultado = self.brain_api["create_pedido"](
    granja=pedido["Granja"], fecha_pedido=pedido["FechaPedido"],
    lote_granja=pedido["LoteGranja"], lines=lines,
    observaciones=pedido.get("Observaciones", ""),
)
pedido_id = resultado["pedido"]["pedido_id"]
self.set_message(f"Pedido {pedido_id} creado.", "Pedido creado.")
```

`pedido` debe contener datos ya normalizados. Construid `lines` convirtiendo cada
`LineasPienso` en una línea plana como las del ejemplo, con kilos numéricos.

## Circuitos de alimentación y validación

Las granjas pueden pertenecer a dos circuitos de alimentación distintos: `MADRES` o
`ENGORDE`. Antes de validar el pienso, el agente debe identificar el tipo de granja
mediante `TipoGranja` de `get_farm(...)` o `program_type` de
`get_farm_program(...)`.

Las validaciones comunes se aplican en los dos circuitos: la granja debe estar vigente,
debe existir un lote activo, el silo debe pertenecer a la granja, no se puede superar la
capacidad del silo y el pedido debe respetar sus límites globales de kilos.

Después, el flujo debe continuar según el circuito:

- `MADRES`: no trabaja por etapas. El programa relaciona cada `Silo` con el `Pienso`
  permitido. Se debe validar que el pienso solicitado corresponda al silo indicado en
  ese programa. Los campos de etapa, mínimo, máximo y paso de etapa no aplican.
- `ENGORDE`: trabaja por etapas. El programa indica para cada etapa el pienso de
  referencia, el consumo previsto, el consumo real y los desvios. Se debe calcular la
  etapa actual y aplicar las reglas de pienso permitido, mínimo, máximo y paso de etapa.

No se debe aplicar la lógica de etapas a una granja de `MADRES`, ni aceptar un pienso
de `MADRES` para una granja de `ENGORDE`. La siguiente sección explica cómo determinar
la etapa actual para el circuito de `ENGORDE`.

### Cómo saber por qué etapa va una granja de ENGORDE

La etapa actual es la más alta que tenga `Real > 0`. Buscad de mayor a menor;
si todas tienen `Real = 0`, empezad por la etapa `1`.
Después aplicad obligatoriamente los mínimos y máximos para decidir qué se puede pedir.
Mostrar al usuario el resumen de etapa, pienso principal y pendiente (`Prevista - Real`)
es opcional; calcular la etapa para validar el pedido no lo es.

### Cómo aplicar mínimos y máximos de etapa

Para evitar que cada grupo lo interprete distinto, tomad esta referencia:

- mínimo para poder pasar a la etapa siguiente = `Prevista * (1 - DesvioInf / 100)`
- máximo permitido en la etapa actual = `Prevista * (1 + Desvio / 100)`

Ejemplo:

- `Prevista = 25000`
- `DesvioInf = 25`
- `Desvio = 40`

Entonces:

- mínimo para poder pasar = `18750`
- máximo permitido = `35000`

Aplicad los límites al consumo proyectado: `Real + kilos de esa etapa en el pedido`,
sumando todas sus líneas, independientemente del orden en que el usuario las haya pedido.
Si no alcanza el mínimo, no se permite la etapa siguiente. Al alcanzar el mínimo,
se permite; si se supera el máximo, rechazad ese pienso y pedid uno válido de la
siguiente etapa, sin sustituirlo automáticamente.

Ejemplo: mínimo de etapa 3 = `18750`, `Real = 12700`. Faltan `6050` kg.
Si el pedido incluye `5000` kg de etapa 3, aún faltan `1050`: no puede incluir etapa 4.
Con `6050` kg de etapa 3 sí puede añadir etapa 4, respetando todos los demás límites.
Para un máximo de `35000` y `Real = 33000`, pedir `5000` de esa etapa se rechaza:
solo quedan `2000` hasta el máximo, aunque el total del pedido cumpla el mínimo global.

### Cómo interpretar el catálogo de piensos

`get_piensos()` devuelve todo el catálogo. Si `Etapa` está informada, el pienso es de
`ENGORDE`; si es `null`, es de `MADRES`. `Principal` distingue los principales de
los secundarios. Analizad esos campos junto con el programa; existir en el catálogo
no implica poder pedirlo para cualquier granja o etapa.

Regla práctica de rechazo:

- si el usuario pide un pienso que no corresponde a la granja o a la etapa actual, rechazadlo con un mensaje claro
- ejemplo recomendado:
  `Este pienso no está disponible en la granja-etapa actual.`
- si el usuario insiste en ese pienso, no avancéis al estado de confirmación
- en ese caso, mantened el pedido en captura y pedid un pienso válido
- si la granja está en la última etapa de `ENGORDE`, rechazad cualquier pienso `Medicado`

Sobre piensos secundarios:

- los piensos secundarios por etapa siguen siendo una mejora opcional del agente
- pero si decidís implementarlos, la cantidad pedida debe comprobarse contra la etapa que corresponda a ese pienso secundario dentro del programa de alimentación
- no debería aceptarse un pienso secundario de forma ciega solo por existir en la tabla `Piensos`

## Mejoras opcionales implementadas

Esta plantilla incluye también estas mejoras:

- `PP_INFO_FEEDS` consulta el catálogo de piensos. La disponibilidad real se valida
  después contra la granja y su programa.
- En granjas `ENGORDE`, el resumen informa de la etapa actual, el pienso principal y
  los kilos pendientes de esa etapa. Los piensos secundarios se validan contra su
  etapa y su cantidad pendiente.
- La fecha de entrega usa la hora de España y el corte de las `13:00`. Si el usuario
  indica una fecha, se conserva si es laborable; las fechas de fin de semana se
  ajustan según el corte. También se entienden fechas como «mañana» o «día 25».
- Las solicitudes superiores a `27000` kg se dividen en el menor número de pedidos
  que respete el máximo por pedido y la capacidad de cada silo. Cada pedido debe
  seguir cumpliendo el mínimo de `5000` kg y el programa de alimentación. Si no
  existe una división válida, se pide corregir los datos.
- El agente muestra un único resumen y pide confirmar el conjunto. Brain crea cada
  pedido mediante una llamada independiente; si una llamada falla tras crear alguna
  parte, se informan los identificadores conocidos y no se reintenta automáticamente
  para evitar duplicados.

## Estados principales

- `PP_WAITING_REQUEST`
  El usuario aún no ha dejado claro qué quiere hacer. El agente escucha, orienta y espera una petición concreta.

- `PP_CAPTURE`
  El agente está construyendo o corrigiendo el pedido. Aquí se capturan granja, lote, silos, piensos, kilos y observaciones.

- `PP_CONFIRM`
  El pedido ya parece coherente y se muestra un resumen para que el usuario confirme.

- `PP_CREATE`
  El usuario ya ha confirmado y el backend debe intentar crear el pedido real.

- `PP_INFO_*`
  Son estados de consulta. Se usan para mostrar información como granjas, silos, programa o datos del pedido sin crear nada.

- `PP_EXIT`
  El usuario quiere salir del agente. Este estado debe terminar la conversación activa del agente.

## Cierre de conversación

Mientras siga activa la conversación, el usuario continúa en este agente. Para cambiar
a otro, debe salir; el funcionamiento general está en
[GUIA_PARTICIPANTES.md](../GUIA_PARTICIPANTES.md#conversación-y-cambio-de-agente).

Para evitar dudas entre grupos:

- llamad a `self.end_conversation()` cuando el usuario sale del agente
- también podéis llamarla cuando el pedido ya se ha creado y queréis cerrar la conversación
- no la llaméis mientras el agente todavía necesite pedir datos, corregir o validar

`build_result()` devolverá `delete_conversation: true` cuando se haya llamado a
`end_conversation()`. Entonces `brain` eliminará la conversación activa al acabar la
petición. El agente nunca debe borrar esa conversación directamente.

## Casos de rechazo que deberían quedar claros

Para evitar soluciones demasiado laxas, estos casos deberían rechazarse:

- granja inexistente
- granja no vigente
- granja sin lote activo
- silo que no pertenece a la granja
- pienso que no corresponde al tipo de granja
- pienso que no corresponde a la etapa actual
- pedido total inferior a `5000` kg
- kilos negativos o cero
- pedido total superior a `27000` kg si no implementáis división automática
- intento de mezclar varias granjas en un mismo pedido

El rechazo no debería romper la conversación.
Lo correcto es mantener el estado en captura y pedir el dato corregido.

## Checklist final de prueba

Antes de dar el agente por terminado, comprobad al menos estos seis casos:

1. Indicad una granja no vigente: el pedido debe rechazarse sin crear nada.
2. Usad una granja con varios lotes activos: el agente debe mostrar los lotes y pedir cuál usar, sin elegir uno por su cuenta.
3. Pedid más kilos de los que admite un silo: el agente debe pedir corregir la cantidad o el silo.
4. En una granja de `ENGORDE`, solicitad un pienso de una etapa no permitida: debe rechazarlo y mantener la captura.
5. Intentad confirmar un pedido de menos de `5000` kg: debe rechazarlo y no crear el pedido.
6. Completad un pedido válido, revisad el resumen y confirmadlo: debe crear exactamente las líneas, silos, kilos y observaciones indicados.
