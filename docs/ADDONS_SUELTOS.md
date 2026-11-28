# Add-ons mensuales de Verify y Guard

Candidato local, sin instalación ni pasarela de pago. La migración es `project/sql/schema/113_subscription_addons.sql`; su reversión está en `project/sql/rollback/113_subscription_addons.sql`.

| Código | Producto | Cuota adicional por mes | USD/mes |
| --- | --- | ---: | ---: |
| verify_pack_30 | Verify | 30 consultas | 5 |
| guard_pack_60 | Guard | 60 revisiones | 6 |

`entitlement_addon_products` guarda código, nombre, producto, cuota, ventana de un mes, `price_usd`, `price_ars` y estado activo. ARS queda en NULL porque no se definió un precio en esa moneda; no se convierte desde una cotización implícita.

`entitlement_subscriber_addons` conserva suscriptor, código, cantidad de packs, cuota otorgada, período inicial, estado y renovación automática. La cuota se fija al habilitar el pack: modificar el catálogo no altera acuerdos existentes. El período inicial es el ancla mensual del alta. `hooklight_addon_periods` calcula el período vigente desde esa ancla, incluso para altas del día 31, sin tareas programadas ni escrituras desde los endpoints de estado. No hay acumulación de saldo entre meses. `auto_renew=false` conserva solo el período inicial; la cancelación administrativa corta el acceso inmediatamente.

La cuota efectiva suma el saldo base y el de todos los packs vigentes del producto y suscriptor. Se consume primero el plan base y luego el pack que renueva antes. `entitlement_addon_usage` registra la asignación del consumo al pack y mes correspondientes. Las consultas pagadas con packs quedan excluidas del consumo base para evitar que un reinicio semanal de Gratis recargue los sueltos. En organizaciones, los packs forman una bolsa compartida; la cuota base de Verify mantiene su alcance por persona. Un plan ilimitado sigue siendo ilimitado. Los controles técnicos diarios y por minuto existentes se conservan y cuentan también los consumos de los packs.

`GET /v1/verify/quota` y la cuota de `GET /v1/guard/status` exponen `base_remaining`, `addon_remaining`, `addon_limit` y `next_renewal_at`. Agotar todo conserva HTTP 429 y Retry-After. `next_renewal_at` muestra la próxima reposición de saldo; `next_available_at` de Verify conserva el bloqueo técnico cuando corresponde.

El sitio lee `GET /v1/plans/addons`. Sumar abre “Contanos tu caso” con los packs y cantidades preseleccionados. La cuenta autenticada aporta nombre y correo a través del flujo de perfil existente. El pedido se guarda como `public_contact_leads.addon_selection` junto con el mensaje y consentimiento. Registrar o enviar ese contacto no cobra, no habilita productos y no crea add-ons activos.

La habilitación efectiva usa la administración de entitlements, con autoridad de `platform_admin` verificada nuevamente en PostgreSQL, motivo obligatorio y auditoría:

- `POST /v1/administration/entitlements/subscribers/{sid}/addons`: `addon_code`, `quantity`, `reason`.
- `GET /v1/administration/entitlements/subscribers/{sid}/addons`: acuerdos registrados.
- `POST /v1/administration/entitlements/subscribers/{sid}/addons/{aid}/cancel`: `reason`.

Los botones están en Administración → Planes y productos → Suscriptores → detalle. El equipo debe confirmar el acuerdo comercial antes de habilitarlo. La aplicación no procesa pagos ni liquida renovaciones financieras.

La recomendación compara el costo mensual de los packs elegidos con el siguiente plan de la audiencia que incluya esos productos sin cuota comercial. Lee precios del catálogo y toma en cuenta el plan actual. Para personas, Verify + Guard suma USD 11 y dos Verify suman USD 10: ambos recomiendan Plus por USD 10. Dos Guard suman USD 12 y también recomiendan Plus. Para empresas usa la cotización de Pro del tramo de personas seleccionado. Cambiar los precios cambia la recomendación. Una cuenta que ya tiene Plus no recibe una recomendación de contratar Plus otra vez.

Pruebas: `test_subscription_addons.py`, `test_subscription_addons_postgres.py`, `subscription_addons_ui.cjs`. Las de PostgreSQL solo se habilitan con `HOOKLIGHT_ADDONS_TEST_DSN=postgresql://addons_qa@127.0.0.1:55487/hooklight_addons_qa`; rechazan otra base. La evidencia y las capturas se guardan en `outputs/`, fuera de Git. Una reversión elimina los acuerdos y asignaciones de packs: conservar un respaldo antes de aplicarla a una instalación con datos.
