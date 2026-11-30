# Sueltos personales y por equipo

Los precios de Persona y Empresa tienen públicos y alcances separados en la página de planes.

Para vos ofrece un único mini-plan mensual de Verify (USD 5, 30 consultas) y uno de Guard (USD 6, 60 revisiones), renovables automáticamente tras el alta. Los botones seleccionan una sola unidad por cuenta. Repetir Sumar no aumenta la cantidad. Quitar elimina el producto de la selección. El total se compara con el precio vigente de Plus: ambos sueltos suman USD 11 y recomiendan Plus por USD 10. Las APIs administrativas conservan la capacidad de gestionar acuerdos existentes con varias unidades.

Para tu equipo toma el tamaño del selector de Pro. La migración 114 agrega `entitlement_company_product_prices`, vinculada por clave foránea a los mismos tramos de Pro. El endpoint `GET /v1/plans/company/quote?personas=…` devuelve una única cotización con Pro, los cuatro productos, público, tramo y comparación.

| Equipo | Verify | Guard | Academy | Simulator | Suma | Pro | Ahorro real |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hasta 10 | USD 7 | USD 7 | USD 6 | USD 15 | USD 35 | USD 25 | 28,57% |
| 11–50 | USD 14 | USD 14 | USD 12 | USD 30 | USD 70 | USD 49 | 30,00% |
| 51–100 | USD 28 | USD 28 | USD 24 | USD 60 | USD 140 | USD 99 | 29,29% |
| Más de 100 | Contactanos | Contactanos | Contactanos | Contactanos | — | Contactanos | — |

Todos los importes son mensuales por equipo. El ahorro se calcula como `(suma de los cuatro sueltos - precio Pro) / suma de los cuatro sueltos × 100`, usando decimales. El cartel identifica que compara los cuatro productos y redondea el resultado con `~` a un porcentaje entero. Si Pro no resulta más barato, muestra ambos importes sin afirmar un ahorro; si el total es cero, no divide por cero. Desde 101 personas el endpoint público de equipos no devuelve precios ni porcentajes, aunque reciba una cantidad exacta como 135. El cotizador técnico preexistente de Pro continúa disponible para sus otros consumidores.

Una sola respuesta actualiza todos los precios, sus etiquetas y el cartel. Cambiar el tamaño cancela la respuesta anterior. Ante un error se ocultan los precios anteriores y se ofrece reintentar. Persona mantiene su propia selección, independiente de Empresa.

Sumar un producto de equipo conserva los productos elegidos y la cantidad de personas en el enlace y en el mensaje editable de contacto. El mensaje se registra por el flujo existente. No envía los códigos de mini-planes personales como habilitaciones de Empresa. La habilitación comercial sigue siendo manual y no hay pago en el sitio.

La migración 114 tiene rollback propio. Los precios de los mini-planes personales y los acuerdos de cuota existentes no se modifican.
