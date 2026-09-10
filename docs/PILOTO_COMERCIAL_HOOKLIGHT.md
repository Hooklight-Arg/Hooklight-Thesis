# Flujo comercial del piloto Hooklight

## Principio de experiencia

La organizacion cliente no necesita entrar a un portal durante la simulacion. El formulario alimenta automaticamente la organizacion, la autorizacion, la nomina, el contexto y los borradores. El portal operativo pertenece a Hooklight y se usa para revisar el resultado automatizado, aprobar, solicitar correcciones, rechazar y controlar los envios.

## Antes de la simulacion

1. Hooklight contacta a la autoridad responsable por correo o WhatsApp.
2. La autoridad abre el formulario institucional, lee el documento previo, elige las fechas de inicio y finalizacion, carga o adjunta los participantes autorizados, revisa la vista previa y firma la autorizacion.
3. El sistema procesa automaticamente los datos y prepara la configuracion y los borradores.
4. Hooklight valida internamente el alcance, las fechas, las marcas o sistemas autorizados y la nomina; no vuelve a cargar los datos manualmente.
5. Ninguna extension defensiva se instala o se muestra a los participantes durante esta etapa.

## Durante la simulacion

1. Hooklight genera borradores mediante un proveedor IA real.
2. Un operador de Hooklight revisa y aprueba cada borrador o lote.
3. La campaña aprobada queda programada con las fechas elegidas en el formulario, comienza automáticamente a las 07:00 de la fecha de inicio y no admite envíos después de las 23:00 de la fecha de finalización, horario de Argentina.
4. Mailgun envia exclusivamente a participantes autorizados y dentro de las fechas acordadas.
5. Hooklight registra entrega, apertura, clic y rebote sin solicitar credenciales reales.
6. La organizacion no recibe alertas que puedan advertir a los participantes y alterar la medicion.

Las fechas elegidas por la autoridad son las fechas definitivas y quedan plasmadas en la autorizacion institucional y su constancia PDF.

## Despues de la simulacion

1. Hooklight cierra la captura de resultados en la fecha acordada.
2. Genera un reporte PDF ejecutivo con metricas agregadas, hallazgos y recomendaciones.
3. Envia el reporte al correo de la autoridad indicada en el consentimiento.
4. El correo ofrece acciones concretas:
   - solicitar una reunion de devolucion;
   - contratar capacitacion;
   - programar una nueva campana comparativa;
   - habilitar el detector defensivo para Gmail;
   - solicitar una propuesta comercial integral.

El acceso a datos individuales permanece deshabilitado por defecto y requiere autorizacion expresa, motivo y auditoria.

## Extension defensiva

El detector de Gmail es un producto posterior a la medicion. No se distribuye durante la simulacion porque podria entrenar o advertir a los participantes y sesgar los resultados.

Si la organizacion lo contrata, un operador utiliza el interruptor `Detector defensivo` del panel interno de Hooklight. Esa unica accion habilita el servicio para todas las cuentas autorizadas de la organizacion; el empleado no accede a campanas, participantes ni resultados institucionales.

Recibir un correo simulado no instala automaticamente la extension. Finalizada la prueba, la organizacion debe distribuirla mediante Chrome Web Store o una politica administrada de Google Workspace. Una vez instalada e iniciada la sesion, la habilitacion central se aplica sin reinstalarla.

## Marca y marca blanca

La presentacion puede ofrecerse en tres niveles:

1. **Hooklight:** logo, colores y datos de contacto de Hooklight.
2. **Co-branding:** encabezado `Hooklight + nombre de la organizacion`, ambos logos y colores compatibles.
3. **Marca blanca:** el PDF y las comunicaciones de cierre usan principalmente el logo, colores y datos de la organizacion; Hooklight puede figurar discretamente como proveedor tecnologico segun lo acordado.

La marca blanca afecta la presentacion del reporte y las comunicaciones. No autoriza el uso de marcas o sistemas en correos simulados: ese uso se controla por separado mediante el consentimiento institucional.
