# Publicar y mantener la aplicación web

La aplicación es el servidor `app/servidor.py` (solo Python, sin dependencias). Para que cualquiera la use con un enlace, se aloja en **Render**, plan gratuito. El archivo [`render.yaml`](../render.yaml) ya lo deja configurado.

> **Antes de abrirla al público:** las condiciones de uso de Darwinex (1.2.2 y 3.5) y de FX Blue Labs (5–6) no permiten integrar sus datos en un servicio público sin permiso previo por escrito. Pide ese permiso antes de compartir el enlace de forma abierta.

## Publicar (una sola vez, unos 10 minutos)

1. Crea una cuenta gratuita en <https://render.com> (con GitHub o con correo). **No hace falta tarjeta.**
2. En el panel: **New → Blueprint**.
3. Elige el repositorio `instrumentos-darwinex-para-strategyquant-x` y la rama que quieras publicar (normalmente `main`).
4. Render lee `render.yaml` y propone el servicio `instrumentos-sqx` en el plan **Free**. Pulsa **Apply**.
5. Espera a que el estado sea **Live** (1–3 minutos). El enlace público es del tipo `https://instrumentos-sqx.onrender.com` (si el nombre está cogido, Render añade unas letras).
6. Comprueba:
   - `https://…onrender.com/api/salud` → `{"ok": true, …}`
   - `https://…onrender.com/` → escribe `EURUSD` → **Obtener datos** → **Descargar PDF**.

## Actualizar

`autoDeploy` está desactivado a propósito: un cambio en GitHub **no** se publica solo.

- Para publicar la última versión: panel de Render → servicio → **Manual Deploy → Deploy latest commit**.
- Para volver atrás: **Events** → elige un despliegue anterior → **Rollback**.

## Mantener

| Qué | Dónde |
|---|---|
| ¿Está viva? | `/api/salud` (Render la comprueba sola) |
| Errores y consultas | panel → servicio → **Logs** |
| Consumo | panel → **Billing / Usage** |
| Pausar el servicio | panel → servicio → **Settings → Suspend** |
| Quitarlo del todo | **Settings → Delete Web Service** |

Si una fuente de datos cambia (Darwinex, BCE), la app muestra el error y no inventa valores. Se arregla en el código, se pasa la batería de pruebas (`python3 -m unittest discover -s app/tests`) y se vuelve a desplegar.

## Costes y límites (plan Free)

- **0 €.** Sin tarjeta, Render no puede cobrar: si se supera algún límite, suspende el servicio hasta el mes siguiente.
- 750 horas al mes (suficiente para un servicio encendido todo el mes).
- Se **duerme tras 15 minutos** sin visitas; la primera visita después tarda **~1 minuto** en despertar. Luego va normal.
- 512 MB de memoria y 5 GB de tráfico de salida al mes (cada consulta con PDF son unos 60 KB).
- Si algún día hace falta que no se duerma: plan **Starter**, desde **7 $/mes**. Solo se contrata desde el panel, nunca desde este repositorio.

## Protecciones incluidas

- Máximo 20 consultas por minuto por visitante y 120 entre todos, para no sobrecargar las fuentes.
- La IP del visitante se lee de `X-Forwarded-For` solo detrás del proxy de Render (`ISQX_PROXY=1` / `RENDER=true`).
- HTTPS obligatorio (HSTS), política de contenido estricta y sin claves ni secretos: la app no necesita ninguno.

## Probar en local como en Render

```bash
PORT=8000 RENDER=true python3 app/servidor.py
```
