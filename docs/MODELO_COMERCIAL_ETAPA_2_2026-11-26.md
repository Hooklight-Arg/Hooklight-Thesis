# Cuotas y precios del modelo comercial

El candidato incorpora las decisiones aprobadas para Verify, Guard y los precios en USD. Las migraciones 102 a 104 pueden aplicarse sobre una base con la migración 101 registrada.

| Plan | Verify | Guard | Precio mensual |
| --- | --- | --- | --- |
| Gratis | 3 en 168 h por persona. Verify también ofrece una cuota para visitantes. | 3 en 168 h por suscriptor | USD 0 |
| Plus | 30 en 720 h por persona | Sin tope comercial | USD 10 |
| Pro | 30 en 720 h por persona de la empresa | Sin tope comercial | Por tamaño de la empresa |
| Clientes | 30 en 720 h por persona en su organización | Sin tope comercial | Misma cotización por tamaño |

## Cuota individual de Verify

Verify combina el suscriptor organizacional con la huella personal que ya guardaba en cada consulta. Cada persona consume su propio cupo en ese contexto. Las consultas históricas con huella personal siguen contando en su ventana y las filas sin esa huella siguen aportando al total agregado de la organización. Se conservan los topes técnicos y las exenciones vigentes. Los paneles muestran el total del período y el mayor uso individual entre las personas activas, sin identificar a la persona. El umbral del aviso de administración a Partner se calcula sobre ese uso individual.

## Saldo y renovación de Guard

El saldo de Gratis se calcula con las revisiones persistidas en las últimas 168 horas. El bloqueo de la fila del suscriptor serializa la comprobación y el registro. El estado devuelve `quota.limit`, `quota.window_hours`, `quota.remaining` y `quota.next_renewal_at`. En planes sin tope comercial esos campos devuelven `null`. El tope técnico por frecuencia y la pausa por simulación siguen aplicando.

El sitio muestra las tres revisiones semanales cuando la API confirma el acceso del plan y su límite efectivo. Si falta esa confirmación, muestra la descripción general de Guard.

## Cotización mensual en USD

La portada y la administración consultan `GET /v1/plans/pro/quote?personas=…`. La cotización usa la tabla de tramos de `pro` y devuelve el importe y el tramo aplicado. Los planes Pro y Clientes usan este cálculo. Los precios fijos se guardan en `price_usd` y el campo `price_ars` sigue disponible para las lecturas existentes.

Queda pendiente definir quién cuenta como persona cubierta y en qué fecha del período se toma el tamaño facturable. El cotizador recibe el tamaño como dato ingresado por quien lo usa.

## Salidas verificadas en PostgreSQL

| Personas ingresadas | Tramo aplicado | Importe mensual devuelto |
| ---: | --- | ---: |
| 1 y 10 | 1 a 10 | USD 25,00 |
| 11 y 50 | 11 a 50 | USD 49,00 |
| 51 y 100 | 51 a 100 | USD 99,00 |
| 101 | Desde 101 | USD 101,00 |
| 150 | Desde 101 | USD 199,00 |

El endpoint devolvió HTTP `422` para `0`, `-1`, `1.5`, `1.0` y `dos`. La comparación antes y después de las migraciones mostró los mismos valores en `price_ars` y `billing_note`.

En Pro y Clientes se probaron dos miembros por organización. Con 30 consultas vigentes, el primero obtuvo saldo 0 y HTTP `429`. El segundo mantuvo saldo 26 y pudo consultar. Su saldo pasó a 25. El panel conservó las consultas sin huella en el total y mostró 30 como mayor uso individual.

| Paso en Guard Gratis | Resultado del análisis | Saldo informado |
| --- | --- | ---: |
| Antes de empezar | Estado disponible | 3 |
| Primera revisión | HTTP 200 | 2 |
| Segunda revisión | HTTP 200 | 1 |
| Tercera revisión | HTTP 200 | 0 |
| Cuarta revisión | HTTP 429, `Retry-After: 604797` | 0 |

Al agotar el cupo, el estado mantuvo `permission_enabled: true` y devolvió `available: false` y `next_renewal_at: "2026-12-03T12:45:12.811826-03:00"` en esa ejecución. El cuerpo del `429` fue `{"detail":"Ya usaste todas tus revisiones de Guard. Consultá cuándo se libera una revisión."}`. Cuatro solicitudes simultáneas produjeron tres respuestas `200`, una `429` y tres filas persistidas. Plus aceptó la cuarta revisión y devolvió saldo `null`.

La suite de API terminó con **1.954 aprobadas, 43 omisiones optativas y un fallo esperado**. Las 47 pruebas de Node también pasaron. La integración usó PostgreSQL 15.20 portable y datos sintéticos. El servidor de prueba se apagó al terminar. En Edge se comprobaron la cotización en portada y administración, la condición para publicar la cuota de Guard y la ausencia de desborde horizontal a 390 y 1440 píxeles, con respuestas simuladas de la API.
