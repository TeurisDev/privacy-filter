<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/banner-dark.svg">
  <img src="docs/img/banner-light.svg" width="100%" alt="Privacy Filter. Quita los datos personales antes de que lleguen a una IA">
</picture>

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![Modelo](https://img.shields.io/badge/modelo-openai%2Fprivacy--filter-FFD21E?style=flat-square&logo=huggingface&logoColor=black)
![OWASP LLM Top 10](https://img.shields.io/badge/OWASP-LLM02_%C2%B7_LLM10-000000?style=flat-square&logo=owasp&logoColor=white)

Proyecto del Máster en Ciberseguridad (Campus Internacional de Ciberseguridad – ENIIT y UCAM, con Telefónica Tech).

![Texto original y texto anonimizado con tokens](docs/img/captura-1-anonimizado.png)

## Qué hace

Cada vez que alguien pega un correo en un chatbot decide, casi siempre sin darse cuenta, qué datos salen de su perímetro. Privacy Filter se ejecuta en tu servidor y detecta los datos personales antes de que eso pase.

- **Detección por capas:** el modelo abierto [`openai/privacy-filter`](https://huggingface.co/openai/privacy-filter) más reglas para identificadores españoles validadas con su dígito de control: DNI/NIE, IBAN (mod 97), tarjetas (Luhn), NSS, CIF, teléfono y matrícula.
- **Dos salidas:** etiquetas (`[PERSONA]`, `[EMAIL]`…) para copiar y usar, o tokens (`[PERSONA_1]`, `[EMAIL_1]`…) con una tabla que permite **restaurar los datos** en la respuesta de la IA.
- **Sin persistencia:** el servidor no guarda ni registra textos, y la tabla de tokens solo vive en la memoria de la pestaña.
- **Acceso controlado:** login con Google mediante oauth2-proxy y una lista de emails autorizados.

## Cómo funciona

```mermaid
sequenceDiagram
    actor U as Usuario
    participant N as Navegador
    participant P as oauth2-proxy
    participant A as API (FastAPI)
    U->>N: Pega un texto con datos personales
    N->>P: POST /api/detect
    P->>A: Solo si el email está en la lista
    A->>A: Modelo por trozos + reglas españolas
    A-->>N: Posiciones y tipos (no guarda nada)
    N->>N: Sustituye por tokens y guarda la tabla en memoria
    U->>N: Copia el texto con tokens a la IA y pega su respuesta
    N->>N: Restaura los datos reales en la respuesta
```

El servidor **solo detecta**: devuelve posiciones y tipos. La sustitución por tokens, la tabla y la restauración se hacen en el navegador, así que los datos reales nunca salen de la pestaña ni se guardan en el servidor.

![Restauración de la respuesta de la IA y tabla de tokens](docs/img/captura-2-tokens-restaurar.png)

*Los datos de las capturas son ficticios.*

## Lo que aprendí rompiéndolo

| Problema | Qué pasaba | Solución |
|---|---|---|
| El modelo solo no basta | Entrenado sobre todo en inglés: en 78 comprobaciones en español dejó escapar 9 datos (nombres cortos con tilde, un NIE, una matrícula) | Reglas con dígito de control y una lista de nombres de respaldo: 0 escapes |
| Sumar detectores no siempre suma | Analizar también una copia sin tildes recuperaba algún nombre, pero se inventaba otros ("Nacio", "Movil") | Quitarla y cubrir ese hueco con la lista de nombres |
| La disponibilidad también es seguridad | Un texto de ~15 páginas subía la memoria por encima de 8 GB y el sistema mataba el proceso (OWASP LLM10, Unbounded Consumption) | Analizar por trozos solapados: pico fijo de 3,26 GB incluso con 100.000 caracteres |

La batería de pruebas creció con los fallos que iba encontrando, así que no es un benchmark: con textos nuevos habrá errores y el resultado lo revisa siempre una persona. Y es **seudonimización, no anonimización**: el contexto puede seguir identificando a alguien, así que reduce el riesgo de OWASP LLM02 (Sensitive Information Disclosure), pero no lo elimina.

Cómo funciona por dentro y cómo modificarlo: [docs/DOCUMENTACION_TECNICA.md](docs/DOCUMENTACION_TECNICA.md).

## Contenido

- [Arrancar en local](#arrancar-en-local)
- [Requisitos](#requisitos)
- [Despliegue en un VPS Linux con Nginx](#despliegue-en-un-vps-linux-con-nginx)
- [Diferencias en Rocky/RHEL](#diferencias-en-rockyrhel)

## Arrancar en local

```bash
pip install -r requirements.txt
python -m uvicorn app:app --port 8000 --no-access-log
```

Abre http://localhost:8000. El primer arranque descarga el modelo (~3 GB) de Hugging Face; los siguientes lo cargan de la caché.

Pruebas:
- `python pii_es.py`: reglas regex y lista de nombres, sin modelo.
- `python test_detect.py`: batería de textos en español contra el servidor en marcha. Añade un caso cada vez que encuentres un fallo.

## Requisitos

Funciona en CPU. Un email o una página tarda ~5 s, y el máximo de 50.000 caracteres (~25 páginas), ~1,5 minutos.

- **Disco:** la imagen Docker ocupa 4,1 GB.
- **RAM:** ~3,3 GB fijos (app 3,26 GB + login 7 MB), sin importar cuántas consultas ni de qué tamaño. Hay que dejar 4 GB libres para el servicio.
- `docker stats` muestra solo ~0,7 GB porque no cuenta los pesos del modelo, que están mapeados desde el disco; la cifra real es el `VmRSS` del proceso.

## Despliegue en un VPS Linux con Nginx

Los pasos son para Ubuntu/Debian. En Rocky, Alma o RHEL solo cambian los comandos del paso 3 y del 6: están en [Diferencias en Rocky/RHEL](#diferencias-en-rockyrhel).

```
Internet → Nginx (HTTPS, subdominio) → oauth2-proxy :4180 (login Google + lista de emails) → app :8000
```

oauth2-proxy y la app son dos contenedores Docker. El 4180 solo escucha en `127.0.0.1` y la app no publica ningún puerto, así que no se puede llegar a ella sin pasar por el login. La web que ya sirve Nginx no se toca: se añade un `server` nuevo para el subdominio.

En los comandos, cambia `privacy.tuempresa.es` por tu subdominio.

### 1. DNS

Crea un registro `A` de `privacy.tuempresa.es` apuntando a la IP del VPS.

### 2. Credenciales de Google (una vez, gratis)

En https://console.cloud.google.com:

1. Crea un proyecto, por ejemplo "Privacy Filter".
2. **APIs y servicios → Pantalla de consentimiento de OAuth**: tipo **Externo**, con nombre de la app y email de soporte. Los permisos básicos (email y perfil) no necesitan verificación de Google. Publica la app ("En producción"): quién entra lo decide `emails.txt`, no Google.
3. **Credenciales → Crear credenciales → ID de cliente de OAuth** → tipo **Aplicación web**.
   - URI de redireccionamiento autorizado: `https://privacy.tuempresa.es/oauth2/callback`
4. Guarda el **ID de cliente** y el **secreto**.

### 3. Docker

Con el repositorio oficial de Docker (en Debian, cambia `ubuntu` por `debian` en las dos URLs):

```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo systemctl enable --now docker
```

### 4. Subir el proyecto y configurarlo

Desde tu PC, en la carpeta del proyecto, crea la carpeta de destino y copia los ficheros:

```bash
ssh usuario@IP_DEL_VPS "mkdir -p /tmp/privacy-filter"
```

```bash
scp -r app.py pii_es.py requirements.txt static Dockerfile .dockerignore docker-compose.yml .env.example emails.txt.example deploy usuario@IP_DEL_VPS:/tmp/privacy-filter
```

En el VPS:

```bash
sudo mv /tmp/privacy-filter /opt/privacy-filter && cd /opt/privacy-filter
sudo cp .env.example .env && sudo cp emails.txt.example emails.txt
openssl rand -base64 32 | tr -- '+/' '-_'
sudo nano .env
sudo nano emails.txt
sudo chmod 600 .env
```

- En `.env`: el ID y el secreto de Google, el resultado de `openssl` como `OAUTH2_PROXY_COOKIE_SECRET` y tu subdominio en `OAUTH2_PROXY_REDIRECT_URL`.
- En `emails.txt`: un email por línea con quién puede entrar.

### 5. Arrancar

```bash
sudo docker compose up -d --build
sudo docker compose logs -f app
```

La primera vez tarda unos minutos porque descarga torch y el modelo. Cuando el log diga `Application startup complete`, ya está; sal con Ctrl+C. Los contenedores se reinician solos si se reinicia el servidor.

### 6. Nginx + HTTPS

```bash
sudo cp deploy/nginx-privacy.conf /etc/nginx/conf.d/privacy.conf
sudo sed -i 's/privacy.tuempresa.es/TU_SUBDOMINIO/' /etc/nginx/conf.d/privacy.conf
sudo nginx -t && sudo systemctl reload nginx
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d TU_SUBDOMINIO
```

certbot obtiene el certificado, configura HTTPS y la renovación automática. Si usas `ufw`, abre la web con `sudo ufw allow 'Nginx Full'`; el 4180 no hace falta abrirlo, porque solo escucha en `127.0.0.1`.

### 7. Probar

Abre `https://privacy.tuempresa.es`:
- Con un email de la lista: entra a la página.
- Con otro email: error 403.

### Mantenimiento

| Qué | Cómo (en `/opt/privacy-filter`) |
|---|---|
| Dar o quitar acceso | edita `emails.txt` y `sudo docker compose restart oauth2-proxy` |
| Actualizar el código | sube los ficheros nuevos y `sudo docker compose up -d --build` |
| Ver si funciona | `sudo docker compose ps` |
| Ver errores | `sudo docker compose logs --tail 50 app` |

### Diferencias en Rocky/RHEL

**Paso 3**, Docker con `dnf`. `--allowerasing` sustituye el podman/buildah que traen estas distribuciones, que choca con Docker:

```bash
sudo dnf -y install dnf-plugins-core
sudo dnf config-manager --add-repo https://download.docker.com/linux/rhel/docker-ce.repo
sudo dnf -y install docker-ce docker-ce-cli containerd.io docker-compose-plugin --allowerasing
sudo systemctl enable --now docker
```

**Paso 6**, SELinux y certbot desde EPEL. Sin `setsebool`, Nginx no puede reenviar al puerto 4180 y da error 502:

```bash
sudo setsebool -P httpd_can_network_connect 1
sudo dnf -y install epel-release && sudo dnf -y install certbot python3-certbot-nginx
```

El cortafuegos es `firewalld`: `sudo firewall-cmd --permanent --add-service={http,https} && sudo firewall-cmd --reload`.
