# Landing y suscripción en /planes

El landing conserva sus tarjetas, pestañas por público, selector de tamaño, frases, tabla comparativa y banner de ahorro. Gratis abre el componente de registro que ya existía, en un modal sobre el landing. Los enlaces de los planes pagos abren `/planes` con la selección en la URL.

La página `/planes` se genera desde las secciones actuales del landing en `serve_public_web.py`: reutiliza las mismas tarjetas, tabla, encabezado, pie y formulario de contacto. El resumen usa `plan-card`, `plan-price`, `plan-audience`, `addon-recommendation` y los botones existentes. No se agregó una hoja de estilos ni se rediseñaron esos componentes. Los assets se resuelven desde la raíz tanto en `/planes` como en `/planes/`.

Ejemplos de enlaces:

- `/planes?aud=persona&plan=plus`
- `/planes?aud=persona&plan=sueltos&productos=verify,guard`
- `/planes?aud=empresa&tramo=50&productos=guard,academy`
- `/planes?aud=empresa&plan=pro&tramo=135`
- `/planes?aud=partner&plan=reseller`

Los tres públicos pueden verse y cambiarse desde las pestañas y tarjetas existentes. El resumen se posiciona al abrir la página, muestra nombre, precio y alcance, y se actualiza al cambiar público, plan, productos o tamaño. Cambiar las opciones actualiza la query; recargar o volver atrás conserva la selección. Los productos y tamaños se normalizan a valores admitidos. El estado del navegador no concede entitlements.

Los precios personales se leen de `/v1/verify/plans` y `/v1/plans/addons`. Empresa reutiliza `/v1/plans/company/quote`: Pro, sueltos, tramo y ahorro provienen de la misma respuesta. Los cambios de tamaño descartan cotizaciones anteriores. Desde 101 personas se muestra Contactanos, sin descuento numérico. Las condiciones de Partner se leen de `/v1/plans/partners`, que proyecta `partner_commercial.TERMS`; no hay otra copia de precios o comisiones en el resumen.

Verify + Guard personal recomienda Plus cuando la suma de los precios lo alcanza. La recomendación toma en cuenta el plan actual. En Empresa, si los sueltos seleccionados alcanzan el precio de Pro, el resumen ofrece cambiar a Pro. La comparación del paquete completo identifica expresamente que enfrenta los cuatro sueltos contra Pro del mismo tramo.

Gratis usa el mismo modal de registro, tanto desde la tarjeta como desde el resumen. Para planes pagos se reutiliza el alta/contacto actual: Plus y sueltos personales guardan su intención y selección; Empresa conserva tamaño y productos; Partner conserva la modalidad. El perfil autenticado sigue autocompletando nombre y correo. No se añadió una pasarela de pagos ni activación automática: se mantiene la confirmación de alta y el mecanismo de entitlements existente.

El registro puede volver a `/planes` con su selección tras verificar el correo o iniciar sesión. La validación de retorno admite únicamente esa ruta interna y los parámetros públicos de audiencia, plan, tramo y productos; sigue rechazando destinos externos, parámetros desconocidos, repeticiones y estados incompatibles. El alta Gratis se comprobó de extremo a extremo en QA desde el landing y el resumen, con el enlace de verificación capturado en archivo local.

Pruebas: `plan_state.test.cjs`, `test_subscription_page.py` y `subscription_levels_ui.cjs`, además de las regresiones de planes, sueltos y contacto. `/planes` se comprueba también con GET y HEAD contra el servidor público real. La prueba de precarga cubre los tres públicos, cambio de selección, recarga, atrás y registro Gratis. La evidencia local se conserva en `outputs/`, fuera de Git.
