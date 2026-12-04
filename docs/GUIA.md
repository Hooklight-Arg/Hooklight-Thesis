# Guía de Hooklight

Esta guía te acompaña paso a paso para conocer Hooklight. Hay dos formas de hacerlo:

<p align="center"><img src="../imagenes/diagramas/dos-formas.png" alt="Dos formas de conocer Hooklight: desde el navegador o en tu computadora" width="820"></p>

👉 **Si no sabés cuál elegir, usá la Opción 1.** No hay que instalar nada.

> 📸 Las capturas de esta guía son ejemplos con **datos ficticios**.

---

## Opción 1 · Desde el navegador

### Paso 1. Conocé el sitio (no hace falta cuenta)

1. Abrí **[hooklight.org](https://hooklight.org)**.
2. En el menú de arriba tocá **Soluciones** para ver los productos: **Simulator**, **Verify**, **Guard**, **Academy** y **Partner**.
3. Tocá **Planes** para ver las opciones **Gratis**, **Plus** y **Pro**.
4. Más abajo vas a encontrar la guía **«los primeros cinco pasos»**. Es lo que Hooklight le explica a una persona que hizo clic en un correo falso.

<p align="center"><img src="../imagenes/capturas/sitio-inicio.png" alt="Página de inicio de hooklight.org" width="820"></p>

### Paso 2. Entrá al panel

1. Abrí **[el panel de Hooklight](https://api.hooklight.org/operator/)**.
2. Elegí una de las **tres cuentas de demostración**. Escribí el **Correo** y la **Contraseña** que figuran en el anexo **«Acceso a la demostración»** del informe y tocá **Ingresar**:
   - **Gerente demo:** crea y prepara campañas dentro de la **Organización de demostración**.
   - **Aprobador demo:** revisa y aprueba las campañas de esa organización; **siempre debe aprobar otra persona**.
   - **Analista demo:** consulta resultados, incluidas las **25 campañas de defensa**, sin modificar nada.
3. Si tu cuenta ya tiene acceso autorizado con Google, también podés tocar **Continuar con Google**. Hooklight no ve ni guarda tu contraseña de Google. Si aparece un aviso de que la cuenta no tiene acceso, usá una de las cuentas demo.

<p align="center"><img src="../imagenes/capturas/panel-ingreso.png" alt="Pantalla para iniciar sesión en el panel" width="420"></p>

> 🔒 **Podés probar con tranquilidad.** **Gerente demo** crea campañas y **Aprobador demo** las aprueba —siempre otra persona—, únicamente dentro de la **Organización de demostración**. **Analista demo** consulta resultados, incluidas las **25 campañas de defensa** distribuidas entre ocho organizaciones, sin modificar nada. Ninguna de estas cuentas administra usuarios. Las credenciales están en el anexo del informe.

> 📬 ¿Querés recibir el correo simulado en tu propia casilla? Escribinos a hooklightar@gmail.com y te sumamos como destinatario de la organización de prueba. Solo se envía a quien lo pide.

### Paso 3. Recorré el panel

A la izquierda tenés el menú: **Inicio**, **Organizaciones**, **Campañas**, **Pendientes**, **Actividad** y **Métricas**.

**1. Organizaciones.** Son las empresas e instituciones que usan Hooklight. Tocá cualquiera para ver sus campañas.

<p align="center"><img src="../imagenes/capturas/panel-organizaciones.png" alt="Lista de organizaciones en el panel" width="820"></p>

**2. Una campaña por dentro.** Cada campaña tiene pestañas que siguen su recorrido: **Resumen**, **Contenido (correos)**, **Destinatarios**, **Programación**, **Revisión** y **Resultados e informe**. Arriba se ve en qué paso está.

<p align="center"><img src="../imagenes/capturas/campana-detalle.png" alt="Detalle de una campaña con su recorrido paso a paso" width="820"></p>

**3. Los resultados.** En **Resultados e informe** ves cuántos correos se enviaron y cuántas personas los abrieron o hicieron clic, siempre en números agrupados.

<p align="center"><img src="../imagenes/capturas/campana-resultados.png" alt="Resultados de una campaña: enviados, abiertos, clics y tasa de clic" width="820"></p>

**4. El informe.** Al cerrar la campaña, Hooklight genera un **informe en PDF** para la organización, con lo que pasó y qué conviene reforzar.

<p align="center"><img src="../imagenes/capturas/informe-pdf.png" alt="Páginas del informe en PDF de una campaña" width="720"></p>

**5. Si querés probar:** usá **Gerente demo** para crear una campaña en la organización de prueba y revisar el correo que propone la plataforma. Después, **otra persona**, con **Aprobador demo**, debe revisarlo y aprobarlo. Con **Analista demo** podés consultar los resultados.

> 👥 **Privacidad:** los resultados se muestran agrupados por área; el informe individual solo a pedido. Si un grupo tiene menos de cinco personas, no se muestran números, para que nadie pueda ser identificado.

### ¿Cómo empieza una campaña?

Nada se envía sin una autorización aceptada en el formulario. La organización completa estos 7 pasos:

<p align="center"><img src="../imagenes/diagramas/formulario.png" alt="Los 7 pasos del formulario de autorización" width="860"></p>

Y así sigue el recorrido completo:

<p align="center"><img src="../imagenes/diagramas/campana.png" alt="El recorrido de una campaña en seis pasos" width="820"></p>

### Los otros productos

**Verify:** pegás un mensaje o un enlace sospechoso y te explica las señales de alerta, sin pedirte contraseñas. Entrá desde **Soluciones → Verify** en el sitio.

<p align="center"><img src="../imagenes/capturas/verify.png" alt="Pantalla de Hooklight Verify" width="820"></p>

**Guard:** una extensión del navegador que analiza el correo que elegís y te dice qué tan riesgoso es, y por qué.

<p align="center"><img src="../imagenes/capturas/guard.png" alt="La extensión Guard marcando un correo de práctica como crítico" width="720"></p>

**Academy:** prácticas breves y privadas según los riesgos detectados.

<p align="center"><img src="../imagenes/capturas/academy.png" alt="Pantalla de Hooklight Academy" width="820"></p>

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
   pwsh -NoProfile -File pruebas/instalar-evaluador.ps1
   ```

2. Esperá a que termine. La primera vez tarda varios minutos.
3. Abrí estos tres enlaces en el navegador:
   - **Sitio:** <http://127.0.0.1:19471/>
   - **Panel:** <http://127.0.0.1:19471/operator/>
   - **Buzón de prueba (Mailpit):** <http://127.0.0.1:19472/>, donde llegan los correos simulados.

<p align="center"><img src="../imagenes/capturas/mailpit.png" alt="Buzón de prueba Mailpit con un correo simulado" width="720"></p>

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
2. **Otra persona** entra como **Aprobador** para revisarla y aprobarla.
3. Abrí el **buzón de prueba** y mirá el correo simulado.
4. Entrá como **Analista** y revisá los resultados.

### Para apagarlo

```powershell
pwsh -NoProfile -File pruebas/instalar-evaluador.ps1 -Accion detener
```

Los datos se conservan para la próxima vez.

---

## ¿Algo no funciona?

Escribinos a **[hooklightar@gmail.com](mailto:hooklightar@gmail.com)**.

## Para profundizar

- [Arquitectura](arquitectura.md): las piezas de la plataforma
- [Notas de la entrega](entrega-20261202.md)
- [Pruebas realizadas](PRUEBAS_REALIZADAS.md)
