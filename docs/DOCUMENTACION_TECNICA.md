# Privacy Filter — Documentación técnica

Este documento explica cómo funciona el servicio por dentro y cómo modificarlo. La instalación y el despliegue están en el [README](../README.md); la guía para empleados es un documento aparte.

## 1. Qué hace

Recibe un texto, devuelve la lista de datos personales que contiene (posición, tipo, origen) y la página web construye a partir de ella el texto anonimizado. El servidor **solo detecta**: la sustitución por etiquetas o tokens, la tabla y la restauración se hacen en el navegador.

## 2. Arquitectura

```
Navegador ──HTTPS──▶ Nginx (host) ──▶ oauth2-proxy :4180 ──▶ app :8000 (FastAPI + modelo)
                     subdominio,       login Google,           detección,
                     certificado       lista de emails         sin estado
```

| Pieza | Dónde | Responsabilidad |
|---|---|---|
| Nginx | host del VPS | TLS (certbot), subdominio, `client_max_body_size 2m` |
| oauth2-proxy `v7.6.0` | contenedor | Login con Google, autoriza solo los emails de `emails.txt`, cookie de sesión de 168 h |
| app | contenedor | `POST /api/detect` y la página `GET /` |
| Navegador | `static/index.html` | Modos, colores, recuento, tabla de tokens, restauración |

El puerto 4180 solo escucha en `127.0.0.1` y la app no publica ningún puerto: toda petición pasa por el login.

## 3. Ficheros

| Fichero | Contenido |
|---|---|
| `app.py` | API, carga del modelo, post-procesado de lo que devuelve el modelo, fusión de detecciones |
| `pii_es.py` | Reglas regex españolas con dígito de control y lista de nombres de respaldo. `python pii_es.py` ejecuta sus pruebas |
| `static/index.html` | Interfaz completa (HTML + CSS + JS sin dependencias ni compilación) |
| `test_detect.py` | Batería de textos en español contra un servidor en marcha |
| `requirements.txt` | Versiones **fijadas**: la batería está validada con ellas |
| `Dockerfile` | Imagen con torch CPU y el modelo dentro (4,1 GB); arranca sin internet (`HF_HUB_OFFLINE=1`) |
| `docker-compose.yml` | app + oauth2-proxy |
| `deploy/nginx-privacy.conf` | Bloque `server` para el Nginx del host |
| `.env.example`, `emails.txt.example` | Plantillas de credenciales de Google y de la lista de acceso |

## 4. API

`POST /api/detect`

```json
{"text": "Soy Laura Martínez, DNI 12345678Z"}
```

Respuesta:

```json
{"entities": [
  {"start": 4, "end": 18, "type": "PERSONA", "text": "Laura Martínez", "score": 1.0, "source": "model"},
  {"start": 24, "end": 33, "type": "DNI_NIE", "text": "12345678Z", "score": 1.0, "source": "regex"}
]}
```

- `start`/`end`: posiciones de carácter en el texto original, ordenadas y sin solapes.
- `source`: `model` (el modelo de IA), `regex` (regla con validación) o `lista` (lista de nombres).
- Errores: `413` si el texto supera `MAX_CHARS` (50.000 caracteres). Un texto vacío devuelve `[]`.

## 5. Cómo se detecta

El modelo [`openai/privacy-filter`](https://huggingface.co/openai/privacy-filter) (Apache 2.0, 1.500 M de parámetros, 50 M activos por token) es un clasificador de tokens entrenado sobre todo en inglés. Sobre su salida se aplican estas capas:

1. **Una pasada del modelo** sobre el texto original, **por trozos** (`chunks`) de 2.000 caracteres solapados 400. Va por trozos porque la atención del modelo se calcula en modo *eager*, con memoria al cuadrado de la longitud: sin trozos, 30.000 caracteres pasaban de 8 GB y el sistema mataba el proceso. El modelo solo mira ~128 tokens a cada lado (`sliding_window`), así que el solape le da el mismo contexto. Cada trozo solo aporta lo que empieza en su zona propia, sin huecos ni duplicados; `test_detect.py` lo comprueba con un texto de ~13.000 caracteres. Se probó a sumar una segunda pasada sobre una copia sin tildes: recuperaba algún nombre ("Lucía"), pero tomaba por nombres palabras como "Nacio" o "Movil". Esos nombres ya los cubre la lista del punto 5, así que se descartó.
2. **Limpieza de cada fragmento** (`model_entities`):
   - se descartan los fragmentos con menos del 50 % de confianza, y los de una sola letra que no se unen a otro trozo (la "N" de "Nació");
   - se amplía cada fragmento a la palabra completa ("Bego" → "Begoña"), para que no quede ningún trozo a la vista;
   - se unen fragmentos contiguos del mismo tipo en la misma línea (nunca a través de un salto de línea);
   - en nombres, se quitan las palabras en minúscula de los extremos ("Marta Gil llame" → "Marta Gil").
3. **Filtro de falsos positivos** (`keep`):
   - cantidades con unidad ("3-5 días", "20 %", "15 €");
   - cuentas o teléfonos rotulados como referencia ("pedido nº …", "Factura …", "el número de pedido es …");
   - siglas de ≤ 4 letras en mayúscula tomadas por nombres (PD, CEO, RRHH);
   - cifras sueltas de menos de 4 dígitos.
4. **Reglas españolas** (`pii_es.detect`): DNI/NIE (letra de control), IBAN (módulo 97), tarjeta (Luhn), NSS (módulo 97), CIF, teléfono, email y matrícula. Un número con la letra o el dígito de control incorrecto no se marca.
5. **Lista de nombres** (`pii_es.NAMES`): 184 nombres españoles comunes, solo con mayúscula inicial, más los apellidos que les sigan. Excluye los que son también palabras corrientes (rosa, pilar, victoria, ángel…). Es el último recurso para nombres sueltos que el modelo no ve ("Inés").
6. **Fusión** (`merge`): en un solape gana la regla validada, luego el modelo y luego la lista; a igual origen, el fragmento más largo.

Tipos de dato y categorías de la interfaz:

| Categoría (color) | Tipos |
|---|---|
| Persona | `PERSONA` |
| Contacto | `EMAIL`, `TELEFONO`, `DIRECCION`, `URL` |
| Documento | `DNI_NIE`, `NSS`, `CIF`, `MATRICULA` |
| Financiero | `IBAN`, `TARJETA`, `CUENTA` |
| Fecha | `FECHA` |
| Credencial | `SECRETO` |

Los tokens conservan el tipo concreto (`[EMAIL_1]`, no `[CONTACTO_1]`) para que la IA sepa qué es cada cosa. La agrupación está en `CATEGORIES`, al principio del `<script>` de `index.html`.

## 6. Calidad medida

Batería `test_detect.py` (78 comprobaciones; la tabla es de cuando tenía 63: datos que deben marcarse con su tipo, y datos que no deben marcarse):

| Configuración | Sin detectar | Tipo erróneo | Falsos positivos |
|---|---|---|---|
| Modelo solo, sin capas (59 comprobaciones de entonces) | 8 | 6 | 2 |
| Sistema completo, Windows | 0 | 0 | 0 |
| Sistema completo, Docker (Linux) | 0 | 0 | 0 |

Parte de la batería se escribió a partir de los fallos encontrados, así que sobre textos nuevos el resultado no será perfecto.

### Rendimiento y memoria

Medido en Docker Desktop (12 CPU, 6 hilos de torch), con el modelo ya en caliente:

| Texto | Tiempo | RAM del proceso (VmRSS, pico) |
|---|---|---|
| 500 caracteres | 3 s | 3,26 GB |
| 2.000 caracteres (~1 página) | 5 s | 3,26 GB |
| 10.000 caracteres | 19 s | 3,26 GB |
| 30.000 caracteres | 60 s | 3,26 GB |
| 50.000 caracteres (máximo, `MAX_CHARS`) | ~95 s (estimado) | 3,26 GB |

- **La RAM no depende del número de consultas ni del tamaño del texto.** 100 consultas seguidas la dejaron entre 3.233 y 3.248 MB, sin fuga.
- Tras arrancar ocupa ~0,7 GB, y sube hasta ~3,2 GB conforme las consultas usan los 128 expertos del modelo, que se leen del disco la primera vez. Por eso las primeras consultas tras un reinicio son más lentas.
- `docker stats` muestra ~0,7 GB aunque el proceso use 3,2 GB: no cuenta los pesos mapeados desde el disco. Para la cifra real: `docker compose exec app grep VmRSS /proc/1/status`.
- oauth2-proxy: ~7 MB.
- Las peticiones van de una en una (`model_lock`): si dos personas analizan a la vez, la segunda espera a la primera.
- Tiempos de espera del camino: Nginx `proxy_read_timeout 300s` y oauth2-proxy `OAUTH2_PROXY_UPSTREAM_TIMEOUT: 300s`; por defecto, oauth2-proxy corta a los 30 s. `MAX_CHARS` está en 50.000 para quedar holgadamente por debajo.

## 7. Privacidad y seguridad

- El texto no se escribe a disco ni a ningún log: uvicorn corre con `--no-access-log` y la app no registra cuerpos. oauth2-proxy registra cada petición (email, ruta, hora), nunca el contenido.
- El modelo corre dentro del contenedor; no se llama a ningún servicio externo (`HF_HUB_OFFLINE=1`).
- La tabla token → dato real vive solo en una variable JavaScript de la pestaña (sin `localStorage` ni `sessionStorage`): desaparece al cerrar o recargar.
- La página se sirve con `Cache-Control: no-cache` para que una actualización llegue a todo el mundo.
- El acceso se controla por email exacto en `emails.txt`; oauth2-proxy vigila el fichero y aplica los cambios.
- Las peticiones al modelo pasan de una en una (`model_lock`), porque el pipeline de transformers no garantiza ser seguro con varias a la vez.

## 8. Cómo modificarlo

**Ante cualquier fallo de detección**, primero se añade el caso a `CASES` en `test_detect.py` (texto, lo que debe marcarse, lo que no) y después se corrige. Así no vuelve a aparecer.

| Quiero… | Dónde |
|---|---|
| Que no se marque un tipo de referencia interna (p. ej. "OT-12345") | Añadir la palabra a `REFERENCE` en `app.py`, o un patrón en `keep` |
| Detectar un identificador nuevo | Nueva entrada en `RULES` de `pii_es.py` (tipo, patrón, validador o `None`) y su tipo en `CATEGORIES` de `index.html` |
| Añadir o quitar un nombre de respaldo | `NAMES` en `pii_es.py` (sin tildes, en minúscula) |
| Cambiar colores o categorías | `CATEGORIES` en `static/index.html` |
| Cambiar el tamaño máximo de texto | `MAX_CHARS` en `app.py`, `client_max_body_size` en Nginx y, si los textos tardan más de 300 s, los dos tiempos de espera de la sección 6 |

Comprobar antes de desplegar:

```bash
python pii_es.py
python -m uvicorn app:app --port 8000 --no-access-log
python test_detect.py
```

El último comando se ejecuta en otra terminal mientras el servidor está en marcha. Para validar contra la imagen Docker, arráncala con un puerto temporal (`docker run --rm -p 127.0.0.1:8001:8000 privacy-filter-app`) y ejecuta `python test_detect.py http://localhost:8001`.

**Actualizar torch o transformers**: cambiar las versiones en `requirements.txt` (torch también en el `Dockerfile`) y volver a pasar la batería. Una versión distinta puede cambiar los resultados en los casos dudosos.

## 9. Limitaciones conocidas

- No detecta información confidencial que no sea personal (precios, estrategia, datos internos).
- Los nombres en minúscula, los apodos y los nombres poco comunes que no están en la lista pueden escaparse.
- Los nombres de empresa no son una categoría del modelo: a veces salen como persona y a veces no.
- Una persona identificable por contexto ("el director de la sucursal de Teruel") no se detecta.
- La restauración solo reconoce tokens escritos exactamente igual (`[PERSONA_1]`); si la IA los reescribe, no se restauran.
- Para corregir errores del propio modelo en su raíz habría que ajustarlo con textos propios (`opf train` del [repositorio oficial](https://github.com/openai/privacy-filter)), lo que requiere un conjunto de textos etiquetados.
