# Arquitectura de Hooklight

<p align="center"><img src="../imagenes/diagramas/arquitectura.png" alt="Arquitectura de Hooklight" width="900"></p>

Hooklight funciona en un servidor propio. Todo el tráfico entra por una única puerta segura (HTTPS) y desde ahí se reparte entre las piezas de la plataforma.

## Las piezas del servidor

| Pieza | Qué hace |
|---|---|
| **Entrada segura (Caddy)** | Recibe todas las visitas, las protege con HTTPS y las dirige a la pieza correspondiente. |
| **Sitio web** · hooklight.org | Presenta los productos y planes, las guías de ayuda y el formulario de contacto. |
| **Plataforma y panel** · api.hooklight.org | El corazón de Hooklight: aplica las reglas (autorizaciones, horarios, privacidad), administra campañas y permisos por rol y genera los informes en PDF. |
| **Automatizaciones (n8n)** | Programa los envíos y registra lo que pasa con cada correo. |
| **Tableros (Grafana)** | Muestran las métricas agregadas de las campañas. |
| **Base de datos (PostgreSQL)** | Guarda organizaciones, autorizaciones, campañas y eventos, con historial de auditoría. |

## Servicios externos

| Servicio | Para qué se usa |
|---|---|
| **Google** | Iniciar sesión sin que Hooklight vea ni guarde la contraseña. |
| **Mailgun** | Enviar los correos desde el dominio propio `mg.hooklight.org`. |
| **Inteligencia artificial** | Redactar borradores de correos según el área y el puesto. Una persona siempre los revisa y aprueba antes del envío. |
| **Extensión Guard** | Ayudar a revisar, desde el navegador, los correos que el usuario elige. |

## Quién usa cada parte

- **Visitantes:** recorren el sitio web.
- **Equipo de Hooklight y clientes:** trabajan en el panel según su rol: Administrador, Gerente de campañas, Aprobador o Analista.
- **Personas de la organización:** reciben los correos simulados y, si hacen clic, ven en el momento una explicación breve.

Para ver cómo avanza una campaña, paso a paso, mirá el [recorrido de una campaña](flujo.md).
