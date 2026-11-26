# Cuotas de Verify y acceso por plan

El candidato actualiza el catálogo de planes y la copia pública de Verify. La decisión comercial que incorpora para revisión es **300 consultas de Verify cada 30 días corridos, compartidas por empresa**, para Pro y Clientes. Los cambios de precios y el tope comercial de Guard quedan pendientes de aprobación.

## Planes del candidato

| Plan | Verify | Productos |
| --- | --- | --- |
| Gratis (`free`) | 3 cada 168 h por persona. Verify también ofrece la cuota de visitante. | Verify y Guard |
| Plus (`plus`) | 30 cada 720 h por persona | Verify y Guard |
| Pro (`pro`) | 300 cada 720 h por empresa | Verify, Guard, Simulator, Academy y Métricas |
| Clientes (`clients`) | 300 cada 720 h por suscriptor organizacional | El combo Pro y Operación Partner |

Las personas que usan Verify en la misma empresa consumen el mismo saldo. Las empresas operativas de un Partner tienen su propio suscriptor Pro y su propia cuota. El plan `clients` conserva `partners` porque ese permiso habilita las rutas del panel Partner. Las 300 consultas dan un promedio de 10 al día por equipo y dejan margen para picos bajo el límite técnico vigente de 100 en 24 h. Plus conserva el límite técnico de 20 en 24 h.

La migración [101](../project/sql/schema/101_update_commercial_entitlements.sql) ajusta la matriz de productos, incrementa la revisión de los planes modificados y actualiza la proyección de Guard de los suscriptores organizacionales cuando corresponde. Los cambios de acceso se aplican a suscriptores existentes. La página principal y la ficha de Verify, incluida la FAQ, muestran las cuotas de `/v1/verify/plans` y traen los valores del candidato como respaldo si la API no responde. La publicación debe coordinarse con la migración para que la API y el texto de respaldo coincidan.

## Verificación

- PostgreSQL 15.20 portable con una base exclusiva y datos sintéticos. Se aplicó el esquema anterior y luego se ejecutó dos veces la migración 101. Se verificaron los cuatro planes, los límites diarios, los productos, las revisiones, los precios ARS existentes, los suscriptores y la proyección de Guard para un suscriptor activo y otro inactivo. El servidor de prueba se apagó al finalizar.
- La suite completa de API quedó verde con 1.952 aprobadas, 43 omisiones optativas y un `xfail` esperado de la plantilla histórica desactivada de Workflow 10. Pasaron también las 15 pruebas dirigidas de Python y las 47 de Node.
- Una prueba del renderizador web con respuestas simuladas comprobó los seis textos de cuotas de la portada y los seis de la ficha de Verify. También verificó que los valores del HTML coincidan con el candidato.
- Los commits locales del cambio funcional son `c21577c` para la migración y las pruebas de cuotas, y `3888845` para la copia pública. La verificación se hizo sobre una copia del commit base `1e54412` con el mismo contenido de esos cuatro archivos. La migración queda como candidata para una instalación aprobada.
- El intento inicial con Docker dejó el contenedor desechable `hooklight-pruebas-modelo-negocio-base-run-7a1b72a0b650` en estado `Created`. Docker no completó la eliminación por nombre.

## Decisiones para Martina

### Cuota comercial de Guard

Guard registra las revisiones personales por `subscriber_id` y `created_at` en `personal_guard_analyses`. Actualmente aplica permisos de plan y un límite técnico de 30 análisis por minuto. Con la migración sola, Gratis y Plus tendrían acceso a Guard sin tope comercial. Para publicar la oferta de **3 por semana en Gratis**, hace falta aplicar antes la cuota o coordinar ambos cambios en la misma instalación.

Propongo configurar `guard_limit` y `guard_window_hours` por plan para esta etapa. Gratis tendría `3` y `168` y Plus tendría ambos en `NULL`, que representa uso comercial ilimitado. El servidor puede contar las revisiones personales persistidas con un índice por suscriptor y fecha. La comprobación y el registro deben compartir una transacción y un bloqueo por suscriptor para que dos solicitudes simultáneas consuman el cupo correctamente. La cuarta revisión debería devolver HTTP `429` con `Retry-After`. El estado de Guard puede exponer el saldo y la próxima renovación para la extensión. El control técnico de frecuencia y la pausa de Guard durante simulaciones seguirían aplicando donde correspondan.

### Precios en USD

Propongo agregar `price_usd NUMERIC(12,2)` nullable con un control de importe no negativo, guardar `0.00` en Gratis y `10.00` en Plus y mostrar `USD` explícitamente. `price_ars` puede seguir disponible para las lecturas existentes. Pro y Clientes tendrían el precio fijo en `NULL` y usarían la cotización por tramo. Conviene confirmar si Clientes comparte toda la tarifa de Pro o requiere un acuerdo comercial por cartera.

### Tramos de Pro

Propongo conservar un único plan de acceso `pro` y guardar los tramos en una tabla ligada al plan, con mínimo y máximo de personas, base en USD, importe por persona adicional y umbral desde el que se cobra el adicional. Una función de cotización validaría un tamaño entero positivo y elegiría un único tramo. La misma salida serviría para portal y administración.

| Personas cubiertas | Precio mensual |
| --- | ---: |
| 1 a 10 | USD 25 |
| 11 a 50 | USD 49 |
| 51 a 100 | USD 99 |
| 101 o más | USD 99 + USD 2 por cada persona por encima de 100 |

Con ese cálculo, 100 personas cuestan USD 99 y 101 cuestan USD 101. Falta definir qué personas se contabilizan y en qué momento del período se toma el tamaño facturable.

### Productos sueltos

El catálogo comercial propuesto contempla Verify para persona con 15 consultas cada 30 días por USD 5 y Guard con 10 revisiones al mes por USD 6. Para empresas de hasta 10 personas, el ejemplo es Verify USD 7, Guard USD 7, Academy USD 6 y Simulator USD 15. Falta decidir vigencia, cuotas empresariales y cómo se combina un producto suelto con un plan. Una oferta por producto podría usar asignaciones explícitas por suscriptor, con su propia vigencia y cuota comercial. El candidato mantiene los cuatro códigos de plan actuales.
