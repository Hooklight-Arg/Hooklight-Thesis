<p align="center">
  <img src="imagenes/marca/hooklogo.png" alt="Hooklight" width="420">
</p>

<h1 align="center">Hooklight</h1>

<p align="center">
  <b>Plataforma para reducir el riesgo humano frente al phishing:<br>simulación, formación y defensa cotidiana.</b>
</p>

<p align="center">
  Trabajo Final Integrador · Tecnicatura Universitaria en Programación · UTN Facultad Regional Mendoza<br>
  Equipo: <b>Martina Molina</b> · <b>Giani Sponton</b>
</p>

---

## 🚀 Empezá por acá

| | |
|---|---|
| 🌐 **Visitá el sitio** | [hooklight.org](https://hooklight.org) |
| 📘 **Guía de uso** | [Cómo recorrer Hooklight paso a paso](docs/GUIA.md), desde el navegador y sin instalar nada |
| 💻 **Instalalo en tu computadora** | Descargá el ZIP y hacé doble clic en `INSTALAR_HOOKLIGHT`: [cómo hacerlo](docs/GUIA.md#opción-2--instalarlo-en-tu-computadora) |
| 📄 **Informe final** | [Descargá el informe en PDF](docs/INFORME_FINAL_HOOKLIGHT.pdf) |
| 🎥 **Video** | [Miranos en YouTube (con música)](https://youtu.be/vd8IHzrVjRs) · [versión sin música](https://youtu.be/emQ8VZAPUUM) |

---

## ¿Qué es Hooklight?

La mayoría de los ataques informáticos empiezan con un correo engañoso: un falso aviso del banco, un paquete que no llegó o una contraseña que «vence hoy». La tecnología ayuda, pero la última decisión la toma una persona.

**Hooklight ayuda a las organizaciones a entrenar a su gente** con simulaciones de phishing controladas y autorizadas, enseña en el momento a quien cae en la trampa y mide cómo mejora la organización con el tiempo. Todo cuida la privacidad de cada persona.

<p align="center"><img src="imagenes/diagramas/productos.png" alt="Los cinco productos de Hooklight: Simulator, Verify, Guard, Academy y Partner" width="860"></p>

---

## ¿Cómo funciona?

<p align="center"><img src="imagenes/diagramas/campana.png" alt="El recorrido de una campaña en seis pasos" width="860"></p>

### Todo empieza con una autorización

<p align="center"><img src="imagenes/diagramas/formulario.png" alt="Los 7 pasos del formulario de autorización" width="860"></p>

### Privacidad y ética

- Nada se envía sin la **autorización aceptada en el formulario** por la organización ni sin la **aprobación** de una segunda persona.
- Los resultados se muestran **agrupados por área; el informe individual solo a pedido**. Si un grupo tiene menos de cinco personas, no se muestran números.
- Los correos salen siempre desde un dominio **propio de Hooklight**: no se suplanta el dominio de ninguna empresa.

## 📸 Así se ve

<table>
<tr>
<td width="50%"><img src="imagenes/capturas/sitio-inicio.png" alt="Sitio hooklight.org"><br><sub><b>El sitio</b> · productos, planes y guías</sub></td>
<td width="50%"><img src="imagenes/capturas/campana-resultados.png" alt="Resultados de una campaña"><br><sub><b>Resultados de una campaña</b> · siempre agrupados</sub></td>
</tr>
<tr>
<td width="50%"><img src="imagenes/capturas/guard.png" alt="Extensión Guard"><br><sub><b>Guard</b> · analiza el correo que elegís</sub></td>
<td width="50%"><img src="imagenes/capturas/informe-pdf.png" alt="Informe en PDF"><br><sub><b>Informe en PDF</b> · para la organización</sub></td>
</tr>
</table>

<sub>Capturas de ejemplo con datos ficticios. Más imágenes, paso a paso, en la <a href="docs/GUIA.md">Guía de uso</a>.</sub>

---

## ¿Cómo está armado?

<p align="center"><img src="imagenes/diagramas/arquitectura.png" alt="Arquitectura de Hooklight" width="860"></p>

El detalle de cada pieza está en [Arquitectura](docs/arquitectura.md).

### Estructura del repositorio

| Carpeta | Qué contiene |
|---|---|
| `aplicacion/servidor/` | API, paneles internos, pruebas automáticas (`api/tests/`) y herramientas del servidor (`scripts/`). |
| `aplicacion/web/` | Sitio público hooklight.org. |
| `aplicacion/sql/` | Migraciones (`schema/`, `views/`), reversiones, consultas y datos de demostración. |
| `aplicacion/n8n/` | Flujos de n8n (`flujos/`) y el script que los prepara para producción. |
| `aplicacion/grafana/` | Tableros, aprovisionamiento y panel propio de Grafana. |
| `aplicacion/extension-guard/` | Extensión Guard para Gmail y Outlook. |
| `despliegue/` | Compose local, de la aplicación y de producción, Caddyfile, ejemplos de `.env` y scripts de operación local (`local/`). |
| `pruebas/` | Pruebas de punta a punta con Playwright y kit de instalación para evaluadores. |
| `docs/` | Guía, arquitectura, pruebas realizadas, investigación y producto. |
| `imagenes/` | Capturas, diagramas y logo (`marca/`). |

El informe final describe esta estructura. La versión [v1.0](https://github.com/Hooklight-Arg/Hooklight-Thesis/tree/v1.0) conserva la anterior, con las carpetas `project/` y `e2e/`.

---

## 📚 Documentación

| Documento | Contenido |
|---|---|
| [Guía de uso](docs/GUIA.md) | Cómo recorrer Hooklight desde el navegador o instalarlo en tu computadora |
| [Sobre el proyecto](docs/proyecto.md) | Objetivos y alcance |
| [Arquitectura](docs/arquitectura.md) | Las piezas de la plataforma y cómo se conectan |
| [Recorrido de una campaña](docs/flujo.md) | Paso a paso, de la autorización al informe |
| [Investigación sobre phishing](docs/investigacion/investigacion.md) | Qué es el phishing y por qué funciona |
| [Consentimiento institucional](docs/investigacion/consentimiento-institucional.md) | Qué autoriza una organización antes de una simulación |
| [Hooklight IA: tesis y producto](docs/producto/producto-hooklight-ia.md) | Cómo se usa la inteligencia artificial en la plataforma |
| [Roadmap comercial](docs/producto/roadmap-comercial.md) | Hacia dónde puede crecer Hooklight |
| [Notas de la entrega](docs/entrega-20261202.md) | Qué versión se entregó y cómo se validó |
| [Pruebas realizadas](docs/PRUEBAS_REALIZADAS.md) | Pruebas, instalación aislada y evidencia técnica |

---

## 🛠️ Para desarrolladores

- **Instalar una copia local:** doble clic en `INSTALAR_HOOKLIGHT.cmd`, o el kit `pruebas/instalar-evaluador.ps1` desde una terminal ([opción 2 de la Guía](docs/GUIA.md#opción-2--instalarlo-en-tu-computadora)).
- **Panel en una instalación local ya configurada:** [Panel Simulator LOCAL](docs/panel-simulator-local.md), o doble clic en `INICIAR_HOOKLIGHT_LOCAL.cmd`.

---

## ✉️ Contacto

[hooklightar@gmail.com](mailto:hooklightar@gmail.com)

<p align="center">
  <img src="imagenes/marca/footer.png" alt="Hooklight · UTN FRM">
</p>
