# Métricas de adquisición

El tablero `Hooklight · Embudo de adquisición` (`hooklight-acquisition-funnel`) se genera con `python project/grafana/build_funnel_dashboard.py`. Se provisiona junto a los tableros existentes. Requiere la migración 109 y el datasource **Hooklight-Embudo**, con credenciales restringidas a agregados.

## Eventos y fuentes

| Etapa | Fuente y definición |
| --- | --- |
| Visita | POST público `/v1/public/funnel/visit` desde el script común de las páginas públicas. Una carga de página, incluidas recargas; no son personas únicas. Sin cookies ni identificador de visitante. |
| Prueba anónima | Consulta completada de `verify_consultations`, vinculada a una cuenta de cuota de Verify clasificada como anónima. Reutiliza su huella existente, que no sale al tablero. |
| Registro | Alta confirmada de `app_users` con emisor `hooklight-self-service-*`. Incluye proveedores externos y correo verificado; excluye solicitudes de registro pendientes y altas administrativas. Estas cuentas nacen en Gratis. |
| Activación | Primera consulta efectiva de Verify o Guard por cuenta pública confirmada. Se calcula con `MIN` sobre las consultas existentes y se cuenta una sola vez aunque se usen ambos productos. No se infiere una instalación desde un clic a la tienda. |
| Choca límite | Intento de consulta rechazado por cupo comercial, en el control de cuotas del servidor. Leer el saldo no suma eventos. Los límites de seguridad de Verify se contabilizan por separado. |
| Contacto / lead | `public_contact_leads` comerciales guardados. Excluye el motivo `privacy`. Incluye estado pendiente, enviado y fallido: el lead existe aunque falle el correo. |

Las etapas son conteos de actividad independientes. No se identifica a una persona entre su navegación anónima y su cuenta ni se presentan esas etapas como una cohorte secuencial. Una persona puede recargar páginas y realizar varios contactos. No se suman las etapas.

Sólo visitas e intentos rechazados crean nuevos contadores en `funnel_counters`, con hora UTC, evento, producto y total. El incremento es atómico. No contienen IP, correo, nombre, URL, referrer, texto, ID ni huellas. Se guardan en una transacción independiente para sobrevivir al rollback del intento rechazado. Si falla la telemetría se conserva la respuesta del producto y se emite un aviso técnico sin datos de conexión; en ese caso puede haber subregistro. El endpoint público limita solicitudes por origen mediante un hash efímero en memoria y no almacena esa clave en la base. No constituye una medición antibots.

## Conversión gratis → contacto

Denominador: cuentas públicas confirmadas dentro de `[inicio, fin)`. Numerador: cuentas de ese conjunto que tienen al menos un lead comercial con el mismo correo, sin distinguir mayúsculas, ocurrido desde el alta y antes de `fin`. La coincidencia se resuelve dentro de PostgreSQL; sólo salen los dos conteos y el porcentaje. Varios contactos de una cuenta cuentan una sola vez. Sin registros, el porcentaje es `N/D`, no cero.

No se trata del cociente entre todos los leads y todos los registros. Los invitados y contactos anteriores al alta quedan fuera del numerador. La ventana de observación termina al final del rango seleccionado y no aplica un plazo de maduración fijo: las cohortes recientes tienen menos tiempo para convertir. Una modificación posterior del correo puede modificar la atribución, porque se reutiliza el correo actual y no se crea una copia histórica de identidad.

El indicador mide contacto, no pago confirmado. No se interpreta un plan asignado, una evaluación o un precio de catálogo como un cobro real.

## Uso y datos históricos

El uso corresponde a cuentas personales de `entitlement_subscribers`. Reutiliza `personal_guard_analyses` y `verify_consultations`; la migración añade a `verify_accounts` una referencia nullable al suscriptor y una clasificación de audiencia. Una consulta real actualiza esa referencia en la misma transacción que la consulta. No se duplican análisis, registros ni leads.

El tablero muestra por producto usuarios activos, consultas, media, mediana y percentil 95 por usuario activo, con un mínimo de cinco usuarios por producto en todo el rango. No devuelve filas individuales, identificadores ni huellas. Los usuarios de ambos productos se pueden superponer. No incluye actividad de organizaciones, equipos internos o soporte, ni presume uso de cuentas inactivas.

Las cuentas históricas de Verify quedan inicialmente en `legacy`: no se consideran anónimas por tener una huella o un campo nulo. Cuando una consulta posterior vincula un suscriptor, sus consultas históricas de esa cuenta de cuota pueden entrar en los agregados. Las visitas y límites anteriores a la instrumentación no se reconstruyen. Guard conserva su historial existente.

Las consultas de totales y conversión usan `[inicio, fin)`. Los contadores horarios se asignan al inicio de la hora; para comparaciones exactas de visitas/límites se deben seleccionar horas completas. El gráfico diario muestra los días calendario UTC completos que intersectan el rango y rellena días sin registros con cero; el total de registros usa los límites exactos del rango.

## Instalación futura y permisos

Este cambio es candidato hasta recibir autorización explícita de instalación. Aplicar el procedimiento de backup e instalación de `AGENTS.md`; no ejecutar seeds en LOCAL.

1. Aplicar la migración 109 con la cuenta propietaria de las tablas. Esa migración crea el rol **NOLOGIN** `hooklight_funnel_reader`, funciones con `SECURITY DEFINER` y búsqueda de esquema fija, y vistas de agregados. El rol no puede leer las fuentes personales ni `funnel_person_activity`.
2. Crear un login exclusivo de Grafana, sin privilegios administrativos, y concederle únicamente `hooklight_funnel_reader`. Definir su contraseña fuera del repositorio. Ejemplo de comandos en una sesión administrativa de `psql`:

   ```sql
   CREATE ROLE hooklight_funnel_grafana LOGIN;
   GRANT hooklight_funnel_reader TO hooklight_funnel_grafana;
   ```

   Asignar la contraseña con `\password hooklight_funnel_grafana`. No añadir permisos directos sobre `app_users`, leads o consultas.
3. Configurar `HOOKLIGHT_FUNNEL_DB_USER=hooklight_funnel_grafana` y `HOOKLIGHT_FUNNEL_DB_PASSWORD` en el entorno privado de Grafana. Ambos Compose pasan esas variables al datasource con UID `hooklight-funnel-postgres`. Sin configurarlas, ese datasource no tendrá acceso: no recurre a las credenciales privilegiadas del tablero de campañas.
4. Provisionar el datasource y el JSON generado en el Grafana autorizado. No es necesario cambiar el datasource ni las consultas de los tableros de campañas.

La prueba nativa utiliza PostgreSQL y Grafana 11.1.0 aislados, con fixtures sintéticos y un login que sólo hereda `hooklight_funnel_reader`. Todas las consultas del JSON deben funcionar con ese rol; la lectura directa de `app_users` debe fallar.

Rollback: retirar primero el tablero/datasource y desplegar la aplicación anterior; ejecutar luego `project/sql/rollback/109_acquisition_funnel.sql`. Se elimina únicamente la telemetría nueva y la metadata añadida a Verify; las consultas, cuentas y leads originales se conservan. El rol vacío se conserva para no romper membresías de logins.
