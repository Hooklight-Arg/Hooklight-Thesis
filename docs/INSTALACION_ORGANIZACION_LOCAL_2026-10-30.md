# Vista de Organización instalada en LOCAL

Instalación final autorizada y completada el **30/10/2026**.

**App real:** http://127.0.0.1:8010/operator/

Se tomó nuevamente el código efectivo del contenedor instalado antes de preparar la imagen. Sus 261 archivos seguían coincidiendo con la base revisada; se incorporó únicamente la integración aprobada: cuatro archivos existentes adaptados y tres módulos nuevos. Los otros 257 archivos se conservaron por SHA-256. No se publicó el checkout concurrente completo.

Imagen instalada: `hooklight-local-organization-detail:20261030`. Flag LOCAL habilitado: `HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED=true`. Los demás valores efectivos de entorno, los montajes y el transporte Mailpit se conservaron. Los perfiles persistentes existentes apuntan a la nueva imagen para que un reinicio normal no revierta la instalación.

## Verificación final

- API en `ready`, entorno LOCAL y Mailpit.
- Las 19 organizaciones reales de la base cargan desde el API instalado.
- Métricas contrastadas con el cohort canónico en PostgreSQL.
- Tres pestañas, confirmación de empresa, menú, campañas, destinatarios agrupados y Actividad filtrada verificados en navegador.
- Capturas claro/oscuro en escritorio y móvil; cero errores de página o de API en la comprobación final.
- HTML, navegación, JS y CSS servidos coinciden con los archivos instalados por SHA-256.
- Migración `067_create_organization_detail.sql` aplicada transaccionalmente. Se preservaron los datos de las 95 tablas existentes y se agregaron tres tablas vacías de proyección con RLS forzada. No se copiaron fixtures ni usuarios de QA a la base real.
- La verificación en la app instalada fue de lectura: no aprobó solicitudes, no creó campañas y no generó entregas.
- Los servicios Grafana, n8n, PostgreSQL, Mailpit, gateway y túnel conservaron sus identificadores, imágenes y fechas de inicio. Únicamente se reemplazó `hooklight-ai`.
- Se verificaron 42 archivos protegidos de Grafana, workflows y configuración de producción, además del índice de Git. No hubo stage, commit, push ni acciones sobre producción.

La comparación de datos excluye únicamente `checked_at` y `synced_at`, marcas de comprobación del worker de sincronización. Las decisiones, participantes, campañas, autorizaciones, eventos y demás datos de negocio permanecieron iguales.

## Evidencia y respaldo

Directorio ignorado por Git: `outputs/organization-install-local-20261030/`.

- `installation-result.json`: resultado final y preservación.
- `api-live-checks.json`, `ui-live-checks.json`: comprobaciones instaladas.
- `capturas/`: capturas de la instalación real.
- `migration-result.json`, `backup-sha256.json`: migración y respaldo verificable.
- `hooklight_app_before.dump`: respaldo PostgreSQL anterior a la instalación, con catálogo de restauración comprobado.
- `installed-before/`, `installed-after/`: archivos efectivos antes y después.
- `before-compose.*.private.json`: respaldo de perfiles anteriores; contienen configuración privada y no deben publicarse.

El prototipo y la copia aislada de revisión se conservaron; no sustituyen la app real instalada en el puerto 8010.
