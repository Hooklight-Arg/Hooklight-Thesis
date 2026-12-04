# Consentimiento institucional Hooklight

## Objetivo

Reemplazar el consentimiento individual visible para todos los empleados por una autorizacion institucional firmada por una autoridad responsable.

Esto permite una medicion mas realista sin avisar a cada participante sobre fecha, contenido o tipo exacto de simulacion.

## Responsable autorizado

Puede autorizar:

- dueno;
- socio gerente;
- director general;
- autoridad academica;
- responsable de IT;
- responsable de seguridad;
- RRHH o compliance con autorizacion interna.

## Datos de la autoridad

- Nombre.
- Apellido.
- Cargo.
- Email corporativo.
- Telefono opcional.
- Confirmacion de que tiene autoridad para aprobar la simulacion.

## Datos de organizacion

- Nombre de la empresa o institucion.
- Rubro o sector.
- Pais.
- Provincia.
- Dominio corporativo.
- Cantidad aproximada de empleados.
- Areas incluidas.
- Fechas permitidas para la prueba.

## Datos de participantes

La autoridad puede cargar o adjuntar:

- nombre;
- apellido;
- email corporativo;
- area;
- rol;
- rango etario opcional;
- ubicacion opcional.

## Alcance autorizado

- Envio de correos simulados.
- Registro de evento enviado.
- Registro de apertura.
- Registro de clic.
- Landing educativa posterior al clic.
- Analisis agregado por area/campana.
- Reporte ejecutivo.
- Reporte anonimizado por defecto.
- Acceso individual controlado solo si la organizacion lo autoriza.

## Funcionamiento interno posterior al formulario

Esta seccion describe el funcionamiento interno de Hooklight y no debe mostrarse en el documento dirigido a la autoridad cliente.

Los datos completados por la autoridad deben crear o actualizar automaticamente la organizacion, la autorizacion, la nomina, el contexto y los borradores. El equipo de Hooklight no vuelve a cargar esa informacion manualmente: revisa el resultado y aprueba, solicita correcciones o rechaza antes de habilitar envios.

## Cierre y comunicacion a la autoridad

La autoridad debe elegir en el formulario una fecha de inicio y una fecha de finalizacion. Ambas deben quedar registradas en el payload, la autorizacion y la constancia PDF. Internamente, Hooklight debe tomar esas fechas para programar el inicio a las 07:00 y el cierre a las 23:00, horario de Argentina, sin volver a cargarlas manualmente.

Los envíos deben terminar dentro de la fecha elegida. El tracking de aperturas y clics continúa las 24 horas y los resultados se cierran 72 horas después del último correo enviado. Luego Hooklight debe enviar al correo de la autoridad:

- reporte PDF ejecutivo;
- resultados generales y principales riesgos;
- recomendaciones;
- invitacion a una reunion;
- alternativas de capacitacion, nueva campana, reportes periodicos o detector defensivo.

La extension defensiva no debe instalarse ni activarse durante la simulacion. Su habilitacion posterior requiere explicacion, acuerdo y contratacion expresa de la autoridad.

## Contacto

La autoridad puede comunicar dudas, correcciones, cambios de alcance, retiro de la autorizacion o incidentes mediante:

- correo: `hooklightar@gmail.com`;
- el mismo canal oficial de WhatsApp por el que recibio la invitacion.

## Restricciones

Hooklight no debe:

- recolectar contrasenas reales;
- pedir datos bancarios reales;
- pedir documentos sensibles reales;
- instalar malware;
- ejecutar descargas peligrosas;
- sancionar empleados individualmente;
- publicar resultados personales;
- usar datos para fines ajenos a capacitacion y seguridad defensiva.

## Privacidad y acceso a detalle individual

Hooklight debe trabajar con reportes agregados por defecto.

Ejemplo de reporte anonimizado:

```text
Area: Recepcion
- 10 participantes
- 7 aperturas
- 3 clics
```

En este modo no se muestran nombres en el reporte ejecutivo.

La organizacion puede autorizar, de forma opcional, el acceso a detalle individual para fines defensivos o de capacitacion.

Ejemplo de acceso individual controlado:

```text
Motivo: asignar capacitacion personalizada
Solicitante: Responsable de Seguridad
Alcance: participantes que hicieron clic en campana camp01
```

Cada acceso al detalle individual debe registrar:

- quien lo solicito;
- cargo o rol del solicitante;
- motivo;
- alcance consultado;
- fecha y hora;
- aprobador, si corresponde.

Este mecanismo permite equilibrar privacidad con accion preventiva. El objetivo no es sancionar personas, sino orientar capacitaciones y reducir riesgo.

## Aviso etico recomendado

La organizacion puede incluir en sus politicas internas una comunicacion general:

```text
La organizacion realiza periodicamente actividades de concientizacion y evaluacion de seguridad informatica, incluyendo simulaciones controladas, con fines educativos y de mejora continua.
```

No se deben revelar fechas, plantillas ni destinatarios exactos antes de la prueba.
