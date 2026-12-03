# Guía de Hooklight

Esta guía te acompaña paso a paso para conocer Hooklight. Hay dos formas de hacerlo:

<p align="center"><img src="../assets/diagramas/dos-formas.png" alt="Dos formas de conocer Hooklight: desde el navegador o en tu computadora" width="820"></p>

👉 **Si no sabés cuál elegir, usá la Opción 1.** No hay que instalar nada.

> 📸 Las capturas de esta guía son ejemplos con **datos ficticios**.

---

## Opción 1 · Desde el navegador

### Paso 1. Conocé el sitio (no hace falta cuenta)

1. Abrí **[hooklight.org](https://hooklight.org)**.
2. En el menú de arriba tocá **Soluciones** para ver los productos: **Simulator**, **Verify**, **Guard**, **Academy** y **Partner**.
3. Tocá **Planes** para ver las opciones **Gratis**, **Plus** y **Pro**.
4. Más abajo vas a encontrar la guía **«los primeros cinco pasos»**. Es lo que Hooklight le explica a una persona que hizo clic en un correo falso.

<p align="center"><img src="../assets/capturas/sitio-inicio.png" alt="Página de inicio de hooklight.org" width="820"></p>

### Paso 2. Entrá al panel

1. Abrí **[el panel de Hooklight](https://api.hooklight.org/operator/)**.
2. Elegí una de estas dos formas de entrar:
   - **Con tu cuenta de Google:** tocá **Continuar con Google** y elegí tu cuenta. Hooklight no ve ni guarda tu contraseña de Google.
   - **Con la cuenta de demostración:** escribí el **Correo** y la **Contraseña** que figuran en el anexo **«Acceso a la demostración»** del informe, y tocá **Ingresar**.
3. Si al entrar con Google ves un aviso de que la cuenta no tiene acceso, usá la cuenta de demostración.

<p align="center"><img src="../assets/capturas/panel-ingreso.png" alt="Pantalla para iniciar sesión en el panel" width="420"></p>

> 🔒 **Podés probar con tranquilidad.** La cuenta trabaja dentro de una **organización de prueba**: podés crear, editar y aprobar, y los correos de esa organización solo llegan a casillas de prueba del equipo, nunca a personas reales.

### Paso 3. Recorré el panel

A la izquierda tenés el menú: **Inicio**, **Organizaciones**, **Campañas**, **Pendientes**, **Actividad** y **Métricas**.

**1. Organizaciones.** Son las empresas e instituciones que usan Hooklight. Tocá cualquiera para ver sus campañas.

<p align="center"><img src="../assets/capturas/panel-organizaciones.png" alt="Lista de organizaciones en el panel" width="820"></p>

**2. Una campaña por dentro.** Cada campaña tiene pestañas que siguen su recorrido: **Resumen**, **Contenido (correos)**, **Destinatarios**, **Programación**, **Revisión** y **Resultados e informe**. Arriba se ve en qué paso está.

<p align="center"><img src="../assets/capturas/campana-detalle.png" alt="Detalle de una campaña con su recorrido paso a paso" width="820"></p>

**3. Los resultados.** En **Resultados e informe** ves cuántos correos se enviaron y cuántas personas los abrieron o hicieron clic, siempre en números agrupados.

<p align="center"><img src="../assets/capturas/campana-resultados.png" alt="Resultados de una campaña: enviados, abiertos, clics y tasa de clic" width="820"></p>

**4. El informe.** Al cerrar la campaña, Hooklight genera un **informe en PDF** para la organización, con lo que pasó y qué conviene reforzar.

<p align="center"><img src="../assets/capturas/informe-pdf.png" alt="Páginas del informe en PDF de una campaña" width="720"></p>

**5. Si querés probar:** en la organización de prueba creá una campaña, revisá el correo que propone la plataforma y aprobalo.

> 👥 **Privacidad:** los resultados se muestran siempre agrupados, nunca por persona. Si un grupo tiene menos de cinco personas, no se muestran números, para que nadie pueda ser identificado.

### ¿Cómo empieza una campaña?

Nada se envía sin una autorización firmada. La organización completa este formulario de 7 pasos:

<p align="center"><img src="../assets/diagramas/formulario.png" alt="Los 7 pasos del formulario de autorización" width="860"></p>

Y así sigue el recorrido completo:

<p align="center"><img src="../assets/diagramas/campana.png" alt="El recorrido de una campaña en seis pasos" width="820"></p>

### Los otros productos

**Verify:** pegás un mensaje o un enlace sospechoso y te explica las señales de alerta, sin pedirte contraseñas. Entrá desde **Soluciones → Verify** en el sitio.

<p align="center"><img src="../assets/capturas/verify.png" alt="Pantalla de Hooklight Verify" width="820"></p>

**Guard:** una extensión del navegador que analiza el correo que elegís y te dice qué tan riesgoso es, y por qué.

<p align="center"><img src="../assets/capturas/guard.png" alt="La extensión Guard marcando un correo de práctica como crítico" width="720"></p>

**Academy:** prácticas breves y privadas según los riesgos detectados.

<p align="center"><img src="../assets/capturas/academy.png" alt="Pantalla de Hooklight Academy" width="820"></p>

---

## Opción 2 · Instalarlo en tu computadora

Esta opción es para quien se maneja con la terminal. Se instala una copia completa de Hooklight, separada de todo lo demás y con **datos ficticios**. Los correos **no salen a internet**: quedan en un buzón de prueba que podés abrir desde el navegador.

### Antes de empezar

Instalá estos tres programas:

- [Git](https://git-scm.com/downloads)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/). Tiene que estar **abierto** mientras instalás.
- [PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell)

### Instalación

1. Abrí **PowerShell 7** y pegá estas tres líneas:

   ```powershell
   git clone https://github.com/Hooklight-Arg/Hooklight-Thesis.git Hooklight-Thesis
   cd Hooklight-Thesis
   pwsh -NoProfile -File e2e/instalar-evaluador.ps1
   ```

2. Esperá a que termine. La primera vez tarda varios minutos.
3. Abrí estos tres enlaces en el navegador:
   - **Sitio:** <http://127.0.0.1:19471/>
   - **Panel:** <http://127.0.0.1:19471/operator/>
   - **Buzón de prueba (Mailpit):** <http://127.0.0.1:19472/>, donde llegan los correos simulados.

<p align="center"><img src="../assets/capturas/mailpit.png" alt="Buzón de prueba Mailpit con un correo simulado" width="720"></p>

### Usuarios de prueba

El instalador crea **14 cuentas ficticias** con distintos roles. Están listadas en la carpeta `outputs/evaluador-local/estado/cuentas/`, dentro de la carpeta `Hooklight-Thesis`.

| Rol | Qué puede hacer |
|---|---|
| **Administrador** | Administra toda la plataforma |
| **Gerente de campañas** | Prepara clientes y campañas |
| **Aprobador** | Revisa y aprueba las campañas |
| **Analista** | Consulta resultados e informes, sin modificar nada |

### Probá el circuito completo

1. Entrá al panel como **Gerente de campañas** y creá una campaña.
2. Cerrá sesión y entrá como **Aprobador** para aprobarla. Una campaña siempre la aprueba otra persona.
3. Abrí el **buzón de prueba** y mirá el correo simulado.
4. Entrá como **Analista** y revisá los resultados.

### Para apagarlo

```powershell
pwsh -NoProfile -File e2e/instalar-evaluador.ps1 -Accion detener
```

Los datos se conservan para la próxima vez.

---

## ¿Algo no funciona?

Escribinos a **[hooklightar@gmail.com](mailto:hooklightar@gmail.com)**.

## Para profundizar

- [Arquitectura](arquitectura.md): las piezas de la plataforma
- [Notas de la entrega](ENTREGA_20261202.md)
- [Detalle técnico de la validación](GUIA_EVALUADORES.md)
