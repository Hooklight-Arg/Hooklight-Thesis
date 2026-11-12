# Prompt 6 · Motor compartido y Academy · candidato sin instalar

**Instalado y verificado en LOCAL tras el OK del usuario.** Ver `docs/INSTALACION_MOTOR_ACADEMY_LOCAL_2026-11-05.md`. Lo siguiente conserva el informe histórico de preparación del candidato, anterior a la instalación.

Muestra funcional: <http://127.0.0.1:18927/review/>. Accesos directos: [Guard](http://127.0.0.1:18927/review/open/guard), [Verify](http://127.0.0.1:18927/review/open/verify), [Academy](http://127.0.0.1:18927/review/open/academy). Las identidades, organizaciones y mensajes de esta muestra son ficticios. Los accesos rápidos de revisión viven exclusivamente en `qa_entry.py`; no forman parte de la aplicación candidata instalable.

## Base efectiva y dependencias

Se extrajo el código de `hooklight-ai`, cuya imagen efectiva es `hooklight-local-operator-order:20261105-reviewed`. Incorpora P2, Configuración y el orden del panel instalados el 5/11. El checkout por sí solo no representaba todos esos cambios. El manifiesto fija el ID de imagen y los SHA-256 de los archivos candidatos.

**P2 está presente:** se verificaron las tablas reales `entitlement_plans`, `entitlement_products`, `entitlement_plan_products`, `entitlement_subscribers` y su proyección `organization_entitlements`. Se reutilizan `snapshot`, `verify_subject`, `quota`, `require_product` y el bloqueo transaccional existentes. No se creó otro sistema de planes ni una tabla alternativa llamada `subscription_entitlements`. En un entorno sin P2, primero deben estar aplicados su código y sus migraciones 068/072; este candidato depende de ellos.

## Motor explicable

`risk_engine.analyze_email_risk` conserva las reglas existentes y suma comprobaciones sobre `brand_catalog` y `brand_aliases`, sin navegar enlaces, resolver DNS ni descargar archivos.

- Compara nombre mostrado y dominio real cuando el nombre declara un dominio o una marca reconocida. Un nombre arbitrario como “Ana” no se considera una declaración de marca.
- Detecta semejanzas con dominios oficiales, transposiciones, sustituciones comunes, algunos homógrafos Unicode y dominios oficiales incrustados antes de un sufijo ajeno. Es una heurística local, no una lista exhaustiva de homógrafos o sufijos públicos.
- Compara remitente y destinos de enlaces con los dominios de `official_website` y `official_email`; acepta subdominios oficiales y normaliza `www.`.
- Mantiene señales de datos sensibles, urgencia, enlaces, acortadores, IP y adjuntos; incorpora `.html` y `.htm` a las extensiones riesgosas, junto con `.exe`, `.zip` y las anteriores.
- Cada motivo devuelve código, descripción, peso y evidencia estructurada. Las coincidencias de marca incluyen ID, nombre, dominios oficiales y dominio observado. El puntaje es la suma acotada a 100, con versión del motor y puntaje de reglas separados.

Una coincidencia indica **posible suplantación**, no fraude confirmado. Un proveedor externo legítimo también puede quedar fuera del dominio oficial; la recomendación es confirmar por otro canal. El contenido que menciona credenciales puede activar la regla aun cuando no se pueda determinar la intención con certeza. No se reinterpretó el catálogo como aprobación humana de casos de phishing ni se modificó su estado de revisión.

## IA de refuerzo existente

Se usa exclusivamente el ajuste efectivo `analysis_ai` y el proveedor existente de `platform_settings` / `HOOKLIGHT_AI_PROVIDER`. No se agregaron controles ni secretos a la UI. Groq requiere el toggle activo, proveedor Groq y `GROQ_API_KEY` en el servidor.

La segunda opinión recibe solo códigos y pesos técnicos, sin texto del mensaje, casilla, URLs, nombres de archivos ni identidades del catálogo. Explica su evaluación en español y puede añadir hasta 20 puntos; nunca baja el resultado de las reglas. Se conservan ambas puntuaciones y la explicación. El proveedor de análisis tiene timeout de 3 segundos, sin modificar el timeout habitual de generación de campañas. La falta de clave, proveedor, respuesta válida o disponibilidad produce resultado por reglas, con estado de IA explícito.

**No hubo llamadas a Groq ni a otro proveedor real durante estas pruebas.** Se comprobaron respuestas válidas, inválidas, timeout, errores y ausencia de key con dobles de prueba o el proveedor real sin key. Esto acredita el comportamiento de integración y fallback, no la calidad de una respuesta de Groq en producción.

## Verify y cuota

P2 ya realizaba consumo y validación reales. Se conservó ese mecanismo: cuota y ventana vienen de `entitlement_plans`, el consumo de `verify_consultations`, y la identidad/cuota del suscriptor elegido del backend. Cambiar el UUID de visitante no concede un plan pago. No se duplicó el bloque de sesión ni la cuota existente.

La respuesta incorpora límite y ventana para explicar el dato actual. Al agotarla se rechaza con 429, `Retry-After` calculado hasta la liberación más próxima y ningún consumo adicional. La página muestra cuándo volver a consultar y deshabilita el envío. La prueba concurrente cambió solo el plan QA a 3 consultas / 2 horas: 12 pedidos simultáneos admitieron exactamente 3 y rechazaron 9. Se verificó también la recuperación al vencer la ventana, y se restauraron los parámetros QA de Gratis.

La página existente conserva formularios e IDs, añade entrada de nombres de adjuntos y muestra pesos, marcas y estado de reglas/IA. No recibe archivos. Se corrigió el texto comercial que antes decía que Plus no tenía cupo fijo.

## Guard

El endpoint existente `/v1/guard/status` agrega `activity`: conteos de los últimos 180 días y hasta 12 detalles recientes. El agregado se calcula en SQL, sin cargar todo el historial en memoria. Ofrece analizados, riesgo medio, alto/crítico y análisis con al menos una posible suplantación del catálogo. Cada análisis cuenta una sola vez en este último indicador.

El tablero usa verde, aurora y superficies glass dentro del shell existente. Los motivos desplegables explican cada puntaje sin mostrar el contenido del correo. Vacío muestra **Sin datos**. Se conservan el gating de P2, la separación de organizaciones y el bloqueo de Guard durante campañas activas de Simulator. El historial anterior no se recalculó: puede carecer de motivos detallados o señales de marca.

## Academy

El gate existente de P2 sigue activo: en la configuración por defecto QA, Pro/Clientes incluyen Academy y Gratis/Plus no. No se cambiaron productos ni precios de planes.

Se conservan los seis ejercicios y se agregan cuatro: dominios parecidos, nombre y dominio, marca y enlace, y adjuntos HTML. Los ejercicios y sus respuestas se validan en servidor.

El recorrido prioriza errores del último intento de Academy; una práctica completada puede necesitar refuerzo si se falla al repasarla. Después pondera señales de consultas propias en Verify e interacciones con enlaces en Simulator, relegando prácticas ya resueltas. Cada recomendación explica su origen. Una señal en Verify se describe como exposición/oportunidad de práctica, nunca como una respuesta incorrecta de la persona.

Verify mantiene la cuota compartida por suscriptor, pero las consultas nuevas autenticadas llevan además un HMAC de la identidad de aprendizaje. Academy filtra por esa identidad **y** por el suscriptor/contexto elegido. No atribuye a una persona consultas antiguas o anónimas ni historia ajena de una organización. Simulator se vincula por la casilla individual autenticada dentro de la organización y de los últimos 180 días; las casillas compartidas quedan excluidas de la recomendación individual. Se describen interacciones registradas, no se afirma una clasificación humana del clic. Sin evidencia se ofrece un punto de partida preventivo.

## PostgreSQL: migración aditiva preparada

Archivo candidato: `prototypes/analysis-academy-20261105/073_analysis_academy.sql`. **Solo se aplicó en las bases QA.** No hay tablas nuevas ni cambios en políticas, restricciones, claves, auth o autoridad de planes.

| Tabla existente | Columna nueva | Propósito |
| --- | --- | --- |
| `verify_consultations` | `analysis_details jsonb NULL` | Puntajes, versión, motivos, evidencia técnica y estado de IA/catálogo |
| `verify_consultations` | `learning_subject_hash text NULL` | HMAC de la identidad autenticada para recomendaciones privadas |
| `email_ai_analyses` | `analysis_details jsonb NULL` | Auditoría completa del análisis Guard de organización |
| `personal_guard_analyses` | `analysis_details jsonb NULL` | Auditoría completa del análisis Guard personal |
| `academy_personal_progress` | `last_correct boolean NULL` | Último resultado; NULL en historia anterior desconocida |
| `academy_organization_progress` | `last_correct boolean NULL` | Último resultado individual, preservando la finalización histórica |

Se agrega un índice en `verify_consultations(learning_subject_hash, created_at)`. Los datos anteriores permanecen sin rellenado inferido. Los motivos de Guard también se mantienen en el array `reasons` anterior, ahora con descripción y evidencia. No se guardan cuerpo, asunto, dirección completa del remitente, URLs completas ni nombres de adjuntos en la nueva auditoría.

## Verificación y evidencia

- **43 pruebas de reglas, IA/fallback, PostgreSQL, concurrencia, permisos y personalización aprobadas**, con `unittest` disponible en la imagen, sin descargar dependencias. No se ejecutó la suite Python completa del repositorio.
- **6 recorridos de navegador aprobados**, incluyendo consulta real de Verify, ejercicio persistido de Academy, cuota agotada y rechazo por plan. **14 capturas**: claro/oscuro de las tres vistas en 1440/390 px, más ejercicio y cuota agotada. Sin errores JavaScript, respuestas API 5xx ni desbordamiento horizontal. Los recursos externos se bloquearon durante la captura; las fuentes pueden usar fallback local. El navegador respetó movimiento reducido.
- **311 rutas preservadas**, cero endpoints nuevos de aplicación. `auth.py`, `auth_repository.py`, `main.py`, contraseñas, cuentas, administración de roles y HTML/IDs del operador permanecen idénticos al runtime. Las funciones `require_*` se compararon por AST. Los IDs públicos de Verify/Academy se conservaron.
- La base habitual se inspeccionó en transacciones **REPEATABLE READ READ ONLY**: **117 tablas**, mismo esquema, políticas y restricciones, y hashes idénticos de **19 tablas protegidas** entre las dos lecturas. Es una comparación de esas tablas y ese intervalo, no una afirmación de inmovilidad de todos los workers del sistema.
- La primera aplicación se comprobó en una segunda base QA con el esquema anterior y **112 filas ficticias de 18 tablas**: todos los valores originales se conservaron. Dos repeticiones posteriores de la migración en QA conservaron esquema y filas.
- Se comprobó que el contenedor instalado conserva ID, imagen y arranque. Sus archivos efectivos coinciden con la extracción inicial. No hubo instalación, migración habitual, envío real, commit ni push.

Los resultados están en `prototypes/analysis-academy-20261105/evidence/`: `tests.txt`, `ui-checks.json`, `postgres-checks.json`, `first-migration-preservation.json`, `contracts.json` y `acceptance.json`. Las capturas están en `capturas/`; la galería funcional también enlaza cada imagen.

El candidato está en `candidate/` y los archivos públicos candidatos en `web/`. No copiar la carpeta de revisión ni sus rutas rápidas a la app habitual. El entorno efímero QA se conserva únicamente bajo `outputs/analysis-academy-20261105/`, ignorado por Git.

## Estado para revisión

**La instalación fue aprobada y completada en LOCAL.** Se revisó el manifiesto frente al runtime vigente, se conservaron los objetos anteriores, se aplicó la migración aditiva y se promovieron exclusivamente los archivos revisados. Ver el informe de instalación para el estado vigente y la evidencia posterior.
