# Acceso para la evaluación

La guía operativa está en [Guía de evaluadores](../GUIA_EVALUADORES.md).

Hay dos caminos: acceso al sitio del VPS cuando finalicen el despliegue y el ingreso con Google, y una instalación local segura con cuentas ficticias y Mailpit.

La instalación local de evaluación debe usar Docker Compose con el proyecto `hooklight-pruebas`, su propia base y sus propios volúmenes. No utiliza el PostgreSQL ni el n8n de la instalación habitual. El esquema objetivo incluye la migración 116. No usar los paquetes anteriores de estructura 115.

Las salidas de prueba y las guías privadas de cuentas se generan localmente y permanecen fuera de Git.
