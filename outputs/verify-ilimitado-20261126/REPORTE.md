# Verify en los planes pagos · 26 de noviembre de 2026

| Oferta | Cuota comercial de Verify | Tope técnico diario |
| --- | --- | --- |
| Gratis | 3 consultas por semana | Conserva su configuración |
| Plus | Ilimitado por persona | 20 por persona cada 24 horas |
| Pro | Ilimitado por persona | 100 por persona cada 24 horas |
| Clientes | Ilimitado por persona | 100 por persona cada 24 horas |
| Verify suelto para personas | 30 consultas por mes · USD 5 al mes | Oferta informativa en la portada |

La migración 106 guarda `verify_limit = NULL` en Plus, Pro y Clientes. La API pública devuelve ese valor y la portada, el comparador y la ficha de Verify lo muestran como «ilimitado». Si el catálogo no responde, el HTML de los planes pagos muestra «incluido». La oferta suelta conserva el contacto comercial como vía de contratación.

## Evidencia

- Una respuesta controlada con 7 consultas semanales para Plus confirmó que el texto cambia con el valor de la API. [Respuesta de `GET /v1/verify/plans`](api-planes.json) y [texto leído en Edge](textos-web.json).
- [Comparador con Plus, Pro y Clientes](capturas/1440-dark-comparar.png), [Gratis, Plus y Verify suelto en escritorio](capturas/1440-dark-personas.png) y [vista móvil de Personas](capturas/390-light-personas.png).
- Se aplicó, revirtió y reaplicó la migración sobre un clúster vacío de QA con el esquema del repositorio. Con 31 consultas anteriores a la ventana diaria, los tres planes pagos permitieron seguir consultando. Al alcanzar el tope diario, la función de control devolvió 429 con `Retry-After`. En Pro y Clientes, otra persona del mismo suscriptor conservó el acceso. [Validación con PostgreSQL](postgres.json).

## Suite y alcance

- Python cerró con 1.975 aprobadas, 43 omitidas por la configuración de la suite, un fallo esperado del Workflow 10 histórico y una advertencia de deprecación de ReportLab. Las pruebas nuevas cubren el tope diario, el límite por minuto y los suscriptores sin umbral comercial. [Salida de pytest](pytest.log).
- Las 48 pruebas de Node pasaron. Edge verificó la portada, el comparador, la ficha de Verify, los productos sueltos y los flujos públicos existentes en cinco combinaciones de ancho y esquema de color, incluida la vista de 320 px. [Salida de Node](node.log) y [salida de Edge](navegador.log).
- Candidato verificado en una copia aislada de los commits locales `7396f34` (datos y aplicación de cuotas) y `f04c04e` (copia pública). La instalación queda pendiente. [Cierre de QA](cierre-qa.txt).
