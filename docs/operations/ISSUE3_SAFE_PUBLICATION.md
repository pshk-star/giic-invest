# GIIC: publicación segura y nuevas ejecuciones desde Issue #3

Estado comprobado el 20/11/2026. **No hay autorización técnica de publicación todavía.** Se han hecho solo lecturas, copias locales y pruebas. No se han alterado Cloudflare, GitHub settings, producción, referencias remotas o secretos.

## Resultado de la comprobación

- GitHub permite leer repositorio/Issue #3 y publicar comentarios. Se verificó escritura en [el comentario de estado](https://github.com/pshk-star/giic-invest/issues/3#issuecomment-7044324376).
- `69819ae` tiene check **Cloudflare Pages success**. Cuenta `04292a03625781830e24113f88c94aca`, proyecto `giic-invest`, deployment `3cb3ae31-93e3-422d-b86f-1a7cc6067463`. Una lista GitHub Deployments vacía no demuestra ausencia de despliegues.
- Se inspeccionaron 53 workflows en `main` (`5c4f6e3`). No se encontraron menciones directas de `issues`/`issue_comment`, Cloudflare/Wrangler o deploy hooks. Esta inspección textual no descarta scripts indirectos ni integraciones externas.
- Los GET de configuración de permisos Actions y de webhooks devolvieron **403 Resource not accessible by integration**. El permiso de usuario `admin:true` en metadata no otorga esos alcances a la credencial concreta.
- Solo se detectó `GH_TOKEN`; no token Cloudflare. El estado del entorno no declara bindings de secretos persistentes ni una configuración de entorno reutilizable (`source_config_id:null`). No debe asumirse que una nueva máquina heredará el acceso de esta sesión.
- El preflight local devuelve `blocked`, sin código subido. El siguiente acceso que falta es lectura de configuración Cloudflare, no permiso para desplegar.

## Preservación: comprobada, sin subir código

Se creó un bundle **con historia completa** hasta exactamente:

`7ea5e97517cf74bbcfd56f5a7a7d2971643ba36b`

Ref conservada: `feat/financial-ledger-filings`. Se clonó ese bundle en un directorio temporal vacío **sin acceso a GitHub**, se verificó el HEAD exacto y se ejecutó `git fsck`. Tree:

`970e176bde6bee610a453e6d99a3b432838d81f5`

Bundle `giic-through-7ea5e97.bundle`, SHA-256:

`17ff1cd5b3c53663680baf7117597fb7ac3ca096cdeff18f592f7afb5133bed8`

Archivo de snapshot `giic-through-7ea5e97.tar.gz`, SHA-256:

`288dc9e3197b68621bd213ae6479877fa52fc88befd71810fd29844aeafaeada`

Artefactos locales: `/workspace/output/giic-safe-publication/`. No son enlaces accesibles desde GitHub y no se presentan como código ya publicado. Se conservan además los incrementos locales posteriores; no se reescribe `7ea5e97`.

Recuperación en otra sesión con el archivo adjunto o filesystem persistente:

```bash
git bundle verify /ruta/giic-through-7ea5e97.bundle
git clone --branch feat/financial-ledger-filings /ruta/giic-through-7ea5e97.bundle giic-recovered
git -C giic-recovered rev-parse HEAD
```

Un clone nuevo de GitHub por sí solo **no contiene estos commits locales**. El Issue coordina tareas; no transporta objetos Git ni arranca Codex automáticamente.

## Comprobación necesaria antes de publicar

1. Un operador habilita `CLOUDFLARE_PAGES_READ_TOKEN` mediante almacenamiento seguro de secretos, o ejecuta el preflight fuera del agente y comparte solo su salida filtrada. Permiso mínimo: **Account → Cloudflare Pages → Read**, limitado a la cuenta indicada. Si se proporciona account ID no hace falta permiso adicional para descubrir cuentas. No se requiere Pages Edit, DNS Edit, Global API Key ni tokens de despliegue. No pegar credenciales en Issue/chat/commits.
2. Ejecutar desde la raíz del repo:

```bash
python scripts/cloudflare_publication_preflight.py --account 04292a03625781830e24113f88c94aca --repository pshk-star/giic-invest --branch codex/publish-7ea5e97 --output /tmp/giic-pages-preflight.json
```

   Solo ejecuta GET. Filtra la salida: jamás publica `deployment_configs`, `env_vars` ni valores de secretos. Enumera los proyectos de la cuenta vinculados al repo. `pages_only_verified` comprueba exclusivamente esos proyectos, **no** concede autorización global de push. `custom` se remite a revisión explícita de patrones; no se adivina su precedencia.
3. Verificar que la rama objetivo no es la rama de producción de ningún proyecto conectado y que las reglas excluyen sus despliegues preview. El estado más fácil de comprobar es **Preview deployments = None**, manteniendo intactos los controles y la rama de producción. Si hay que cambiar reglas de previews o integraciones, pedir una decisión explícita del usuario; no se cambian en esta sesión.
4. Revisar también otras cuentas/proyectos Cloudflare conectados, Workers Builds, webhooks y workflows que llamen servicios indirectamente. Hace falta un acceso GitHub de lectura adecuado para webhooks/configuración, o una verificación del propietario. Los permisos de desarrollo no deben ampliarse automáticamente a escritura administrativa. No publicar URLs de webhook con queries/tokens; basta host/eventos/estado y conclusión.
5. Registrar en Issue #3 evidencia filtrada y fechada, controles revisados, rama exacta y referencias `main`/PR #2 antes de cualquier escritura. Una ausencia de checks, un `push --dry-run` o un PR draft no comprueban que Cloudflare sea seguro.

La documentación de Cloudflare confirma pushes automáticos y controles por rama:
- https://developers.cloudflare.com/pages/configuration/git-integration/
- https://developers.cloudflare.com/pages/configuration/git-integration/github-integration/
- https://developers.cloudflare.com/api/resources/pages/index.html

Los prefijos `[CF-Pages-Skip]` y `[skip ci]` están documentados para omitir ciertos builds. Son una defensa adicional, no prueba de la configuración o de otros hooks. `7ea5e97` no se reescribe para añadirlos. Si se desea un wrapper vacío después de la verificación, debe conservar el SHA original como antecesor y declararse expresamente.

### Publicación posterior, únicamente tras comprobación positiva

Publicar solo la ref nueva acordada, conservando el SHA original; no `--all`, no force push, no actualización de `main` o PR #2:

```bash
# NO EJECUTAR antes de cerrar los pasos de verificación anteriores.
git push origin 7ea5e97517cf74bbcfd56f5a7a7d2971643ba36b:refs/heads/codex/publish-7ea5e97
```

Después, comprobar por lecturas que `main` y PR #2 conservan sus SHA y no apareció un deployment. Esa comprobación posterior no sustituye al preflight. Un PR de revisión puede abrirse draft con base `fix/codex-financial-integrity` para conservar la dependencia de PR #2; su apertura también debe quedar cubierta por los controles de previews. No se hace merge ni deploy.

## Configuración para nuevas ejecuciones

### Camino disponible hoy, sin servicio nuevo de pago

Usar una sesión Codex existente, el mismo workspace persistente o el bundle adjunto, y el prompt de `docs/operations/CODEX_ISSUE3_TASK.md`. La sesión puede leer Issue #3, desarrollar, probar, crear commits locales y comentar resultados ahora. La subida de código sigue bloqueada. No se necesita credencial Cloudflare de escritura ni secretos de inversión.

**Acceso GitHub del agente:** repositorio concreto; Metadata Read, Contents Read e Issues Read/Write. Después de verificar la publicación, añadir Contents Write para ramas de desarrollo y Pull requests Write para borradores si el flujo los necesita. Actions Read/Checks Read ayudan a consultar CI. No se exige Administration Write ni Secrets Write. Lecturas de webhooks/ajustes pueden requerir Webhooks Read o permisos administrativos Read según el endpoint; la credencial actual falla en esas consultas y debe verificarse, no inferirse por el rol del usuario.

**Entorno reproducible:** Linux, Git/GitHub CLI, Python y dependencias de `backend/requirements.txt`, Node + `npm ci` en frontend, `pdftotext`, Playwright/Chromium. SQLite y JWT locales para el recorrido real. Red para GitHub y fuentes oficiales: `data.sec.gov`, `www.sec.gov`, `nvidianews.nvidia.com`, `investor.tsmc.com`, `www.investor.asml.com`; registries Python/npm si se instalan dependencias. Cloudflare API solo durante el preflight autorizado de lectura.

**Pruebas:** `PYTHONPATH=backend python -m pytest backend/tests -q -rs`, `npm --prefix frontend test`, `npm --prefix frontend run build`; después el flujo API/SQLite/navegador de la entrega correspondiente. Reportar los skips e integraciones simuladas. No inyectar service-role de Supabase, credenciales productivas, hooks de deploy ni claves de proveedores de pago al entorno de pruebas.

### Activador de ejecuciones: pendiente de configurar, no implícito en GitHub

La instalación local inspeccionada dispone de `codex exec` (versión `0.167.0-alpha.4`). No se ha lanzado otro modelo ni configurado un scheduler. Una ejecución en otro runner necesita autenticación Codex propia ya autorizada; el login de ChatGPT/GitHub del usuario no se exporta ni se copia como archivo de secretos.

Opciones:

- Sesiones/tareas programadas de Codex si la cuenta ya dispone de esa función y permite vincular este repositorio/entorno. Verificar disponibilidad y límites en la cuenta; no se da por habilitada.
- Un runner confiable ya disponible que invoque Codex CLI, con autenticación admitida por su plan existente, sobre un worktree aislado. No se instala un servicio ni se ejecuta generación en esta entrega. Ejemplo de invocación para ese runner, después de configurar identidad y límites:

```bash
codex exec --sandbox workspace-write --cd /ruta/worktree --output-last-message /ruta/resultados/ultima-entrega.md - < /ruta/CODEX_ISSUE3_TASK.md
```

Una integración GitHub Actions con API de un modelo puede implicar cargos y requiere autorización de costos, runner y secretos; no se propone como alternativa gratuita ni se activa. Las revisiones programadas de ChatGPT no demuestran que Codex se ejecute solo.

**Evitar bucles:** un ejecutor por repo, worktree separado y cola/concurrencia; activar solo un comando explícito de un actor permitido, por ejemplo `/codex-run issue-3 <id-unico>`, y deduplicar comment ID/run ID. Los comentarios de estado de Codex no son activadores. Dos agentes pueden comentar con el mismo usuario GitHub; no basta filtrar solo el nombre del actor. Fijar límites de tiempo/consumo y registrar inicio/resultado; no lanzar otro job por cada respuesta.

### Bloqueos que requieren decisión/acceso

1. Lectura Cloudflare o exportación filtrada de Branch control; hoy ausente.
2. Comprobación de webhooks/integraciones/ajustes que la credencial GitHub actual no puede leer.
3. Elección de un ejecutor Codex y su autenticación/persistencia/activador; hoy no hay scheduler Codex configurado.
4. Si el runner es efímero, publicar de forma segura el stack o adjuntar el bundle; no puede recuperar commits inéditos desde `main` ni desde el texto del Issue.

El desarrollo local y los comentarios pueden continuar mientras se resuelven esos puntos. La activación de producción permanece fuera de alcance.
