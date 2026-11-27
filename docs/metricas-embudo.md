# Cómo avanza la gente

El tablero `Hooklight · Cómo avanza la gente` mantiene el identificador `hooklight-acquisition-funnel`. Se genera con `python project/grafana/build_funnel_dashboard.py` y utiliza el datasource restringido `Hooklight-Embudo`.

## Qué se puede comprobar

**No se puede reconstruir visitas → registro con los datos actuales.** Las visitas sólo conservan un total de cargas de página por hora, sin una referencia a la persona que creó una cuenta. Ese total incluye recargas y no representa personas únicas. El tablero lo advierte antes del gráfico y no usa ese número como primer paso ni calcula un porcentaje de visitas que terminan en registro.

El recorrido comprobable empieza en las personas que se registraron durante las fechas elegidas:

1. **Se registraron:** cuentas públicas confirmadas en `[inicio, fin)`, incluidas las creadas por correo verificado o proveedor externo. Se excluyen altas administrativas y solicitudes pendientes.
2. **Hicieron su primera consulta:** personas del paso anterior con al menos una consulta efectiva de Verify o Guard desde su registro y antes de `fin`. Una persona cuenta una vez aunque consulte varias veces o use ambos productos.
3. **Pidieron contacto:** personas del segundo paso con una consulta comercial guardada desde su primera consulta de producto y antes de `fin`. El correo se compara dentro de PostgreSQL, sin distinguir mayúsculas. Varios pedidos de una persona cuentan una sola vez. Se excluyen los pedidos anteriores a su primera consulta, invitados y consultas sobre privacidad. Un pedido guardado cuenta aunque falle el envío del correo.

Cada grupo es parte del anterior. El porcentaje compara cada paso con el anterior, con dos decimales cuando hace falta. Sin personas en el paso anterior, no se calcula el porcentaje. Los bloques del gráfico están centrados y su ancho representa la cantidad de personas, formando un embudo que se angosta. La cantidad de personas que se registraron aparece una sola vez; no hay una tarjeta duplicada.

No se llama pago a un pedido de contacto. No se interpreta un plan asignado, una evaluación o un precio de catálogo como un cobro confirmado. Tampoco se toma un clic a la tienda como una instalación: el paso comprobable es la primera consulta efectiva.

## Textos y otros paneles

Cada gráfico tiene una explicación breve visible encima, sin necesidad de abrir una ayuda. Los textos usan “persona”, “interesado” y “pedido de contacto”. El tablero muestra:

- El recorrido de las mismas personas y el porcentaje que sigue en cada paso.
- Las cuentas creadas día por día, sin repetir un total de registros.
- Promedio y máximo de consultas por persona para Verify y Guard. Se muestran sólo grupos de cinco o más personas; no hay filas individuales, nombres, correos, identificadores ni huellas.
- Intentos frenados por el plan o por protección. Repetir un intento suma otra vez; no es una cantidad de personas.

Las fechas se muestran con horario de Argentina. El gráfico diario usa los límites exactos del rango, agrupa por día de Argentina y completa los días sin registros con cero. Su suma coincide con el primer paso del recorrido incluso si el rango empieza o termina en medio de un día.

## Fuentes, privacidad y límites

Se reutilizan `app_users`, `entitlement_subscribers`, `personal_guard_analyses`, `verify_accounts`, `verify_consultations` y `public_contact_leads`. La migración 110 añade únicamente funciones de consulta agregada: no duplica personas, contactos ni análisis y no agrega seguimiento de visitas.

Los contadores de visitas y límites de la migración 109 siguen funcionando. Guardan hora, evento, producto y total, sin IP, identidad, URL, referrer ni contenido. Los límites se escriben en otra transacción para sobrevivir al rechazo de la consulta. Una falla de telemetría conserva la respuesta del producto y puede producir subregistro.

El uso corresponde a cuentas personales; los usuarios de Verify y Guard pueden superponerse. No incluye las consultas de organizaciones, equipos internos o soporte. Las cuentas históricas de Verify sin referencia comprobada al suscriptor siguen como `legacy`. Una consulta posterior puede vincular esa cuenta de cuota e incorporar su historial. Los datos desconocidos no se inventan como actividad anónima.

El último paso utiliza el correo actual de la cuenta; cambiarlo puede modificar la atribución histórica porque no se guarda una segunda copia de identidad. Las personas recién registradas tienen menos tiempo para avanzar: la observación termina en `fin`, sin un plazo adicional fijo.

El login del datasource sólo debe heredar `hooklight_funnel_reader`. Las funciones usan `SECURITY DEFINER`, nombres de esquema fijos y devuelven agregados. El rol no puede leer las tablas de personas ni `funnel_person_activity`. La función del recorrido devuelve el paso de visitas como desconocido (`NULL`), no como cero. El gráfico muestra únicamente los tres pasos comprobables y la advertencia de visitas aparece por separado.

## Instalación futura

Este cambio sigue siendo un candidato hasta recibir autorización explícita de instalación. Aplicar los backups y el procedimiento de `AGENTS.md`; no ejecutar seeds en LOCAL.

1. Aplicar las migraciones 109 y 110, en ese orden, con la cuenta propietaria de las tablas.
2. Crear un login exclusivo de Grafana, sin privilegios administrativos, y concederle únicamente `hooklight_funnel_reader`:

   ```sql
   CREATE ROLE hooklight_funnel_grafana LOGIN;
   GRANT hooklight_funnel_reader TO hooklight_funnel_grafana;
   ```

   Asignar la contraseña fuera del repositorio, por ejemplo con `\password hooklight_funnel_grafana` en `psql`. No conceder acceso directo a las tablas de personas o consultas.
3. Configurar `HOOKLIGHT_FUNNEL_DB_USER` y `HOOKLIGHT_FUNNEL_DB_PASSWORD` en el entorno privado de Grafana. Los dos Compose los pasan al datasource `hooklight-funnel-postgres`. Si faltan, el datasource no recurre a las credenciales privilegiadas del tablero de campañas.
4. Provisionar el JSON regenerado del tablero. No es necesario cambiar los tableros de campañas ni sus consultas.

Para volver sólo a la versión anterior del tablero, restaurar su JSON y ejecutar `project/sql/rollback/110_funnel_person_journey.sql`. No se borra ninguna cuenta, interesado, consulta o contador. Para retirar también la instrumentación anterior, seguir después el rollback 109, con la aplicación anterior ya desplegada. El rol vacío se conserva para no romper membresías de logins.
