# Desarrollo local de KontaFlow SV

Guía verificada el 9 de noviembre de 2026 en CachyOS (Arch), sin `sudo` ni contenedores. Todo el entorno vive en `~/frappe-kf/`, **fuera** de este repositorio. El repositorio solo contiene la app `kontaflow_sv`.

> **Soporte oficial.** La documentación de Frappe da soporte a macOS y a Debian 13 / Ubuntu 24.04 o superior. Arch/CachyOS queda fuera de lo oficial. Los requisitos de v17 pueden cambiar mientras siga en desarrollo.

## Versiones verificadas

| Componente | Versión | Requisito documentado (develop / v17) |
| --- | --- | --- |
| Python | 3.14.9 | 3.14 |
| Node | v26.13.0 | 24 o superior |
| yarn | 1.22.22 | 1.22 o superior |
| pip | 26.3 | 25.3 o superior |
| frappe-bench | 5.31.1 | n/d |
| Frappe | 17.0.0.dev0, rama `develop`, `09f83e0` | n/d |
| ERPNext | 17.x.x-develop, rama `develop`, `0d2bc1a` | Frappe `>=17.0.0-dev,<18.0.0` |
| MariaDB | **13.0.2** (paquete de Arch) | **11.8** ⚠️ |
| Valkey (reemplaza a Redis) | 9.1.2 | Redis/Valkey 6 o superior |

⚠️ Frappe avisa al crear el sitio: «MariaDB version 13.0.2 is newer than 11.8 which is not yet tested with Frappe Framework». La instalación y las pruebas mínimas pasaron, pero la combinación no está respaldada. Si aparecen fallos de base de datos, el siguiente paso es MariaDB 11.8 en contenedor (podman), con el resto igual.

## Prerrequisitos

```bash
sudo pacman -S --needed mariadb valkey yarn
```

Python 3.14 y Node 24 o superior ya estaban en el sistema. `uv` no estaba en los repositorios, así que se instala `frappe-bench` con `pip` en un venv. `cronie` tampoco está instalado (ver «Limitaciones»).

## 1. Bench

Revisiones fijadas (las que se probaron en KF-01). `develop` avanza a diario; sin fijar, el resultado puede diferir.

| Pieza | Fijada en |
| --- | --- |
| frappe-bench | `5.31.1` |
| Frappe | `09f83e0730b29f6e35218f97328eeabdf71a1a4a` |
| ERPNext | `0d2bc1a9398eccf8003a851c01e2f2d99e594a01` |

Las revisiones se fijan **antes** de instalar: se preparan dos repositorios locales con una rama `kf-pin` en cada SHA y Bench clona desde ellos. Así nunca se instala nada desde `develop`.

```bash
(
  set -euo pipefail
  ERPNEXT_SRC=/ruta/a/KF_Workspace/erpnext   # checkout local de ERPNext; debe contener el SHA fijado
  FRAPPE_SHA=09f83e0730b29f6e35218f97328eeabdf71a1a4a
  ERPNEXT_SHA=0d2bc1a9398eccf8003a851c01e2f2d99e594a01

  mkdir -p ~/frappe-kf/tools ~/frappe-kf/pins && cd ~/frappe-kf
  python3 -m venv tools/venv
  tools/venv/bin/pip install "frappe-bench==5.31.1"
  export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
  bench --version   # 5.31.1

  # Repositorios locales fijados (rama kf-pin en la revisión exacta)
  git init -q pins/frappe
  git -C pins/frappe fetch -q --depth 1 https://github.com/frappe/frappe.git "$FRAPPE_SHA"
  git -C pins/frappe checkout -q -b kf-pin FETCH_HEAD
  git clone -q --no-checkout "$ERPNEXT_SRC" pins/erpnext
  git -C pins/erpnext checkout -q -b kf-pin "$ERPNEXT_SHA"

  bench init --frappe-path "$PWD/pins/frappe" --frappe-branch kf-pin --python python3.14 \
    --no-backups --skip-redis-config-generation kf-bench
  test "$(git -C kf-bench/apps/frappe rev-parse HEAD)" = "$FRAPPE_SHA" && echo "Frappe fijado: OK"
)
```

`--no-backups` evita el paso que programa backups en cron. Sin esa opción `bench init` termina con `FileNotFoundError: /usr/bin/crontab` si `cronie` no está instalado. Un fallo en cualquier paso detiene el bloque (`set -e`).

## 2. MariaDB de usuario (puerto 3307)

```bash
cd ~/frappe-kf && mkdir -p mariadb/data mariadb/run
mariadb-install-db --no-defaults --datadir=$PWD/mariadb/data --auth-root-authentication-method=normal
cat > mariadb/my.cnf <<CNF
[mysqld]
datadir=$PWD/mariadb/data
socket=$PWD/mariadb/run/mysqld.sock
pid-file=$PWD/mariadb/run/mysqld.pid
port=3307
bind-address=127.0.0.1
character-set-client-handshake=FALSE
character-set-server=utf8mb4
collation-server=utf8mb4_unicode_ci
[mysql]
default-character-set=utf8mb4
CNF
nohup mariadbd --defaults-file=$PWD/mariadb/my.cnf > mariadb/run/server.log 2>&1 &
mariadb -uroot -S $PWD/mariadb/run/mysqld.sock -e "
  ALTER USER 'root'@'localhost' IDENTIFIED BY 'kf_dev_root';
  CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED BY 'kf_dev_root';
  GRANT ALL ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION;
  DELETE FROM mysql.global_priv WHERE User='';
  FLUSH PRIVILEGES;"
```

Contraseñas de desarrollo ficticias, solo para esta instancia local. **Elimina los usuarios anónimos** (`DELETE ... User=''`): si no, `bench new-site` falla con `Access denied for user '_xxxx'@'localhost'`.

## 3. Valkey

```bash
export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
cd ~/frappe-kf/kf-bench
bench setup redis        # genera config/redis_cache.conf y redis_queue.conf (puertos 13000 y 11000)
for n in cache queue; do nohup valkey-server config/redis_$n.conf > logs/valkey_$n.log 2>&1 & done
valkey-cli -p 13000 ping   # PONG
valkey-cli -p 11000 ping   # PONG
```

## 4. Sitio desechable y ERPNext

```bash
(
  set -euo pipefail
  export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
  cd ~/frappe-kf/kf-bench
  bench new-site kf.localhost --db-host 127.0.0.1 --db-port 3307 \
    --db-root-username root --db-root-password kf_dev_root \
    --admin-password admin_dev_kf --no-mariadb-socket
  bench get-app erpnext ~/frappe-kf/pins/erpnext --branch kf-pin   # repo local fijado en la sección 1
  test "$(git -C apps/erpnext rev-parse HEAD)" = "0d2bc1a9398eccf8003a851c01e2f2d99e594a01" \
    || { echo "ERROR: ERPNext no está en la revisión fijada" >&2; exit 1; }
  bench --site kf.localhost install-app erpnext
)
```

`--no-mariadb-socket` está marcado como obsoleto; el reemplazo es `--mariadb-user-host-login-scope='%'`.

## 5. App `kontaflow_sv`

La app se generó con `bench new-app kontaflow_sv --no-git` (escribe solo en `kf-bench/apps/kontaflow_sv`). Los archivos se trasladaron a la raíz de este repositorio, conservando `README.md`, `docs/` y el historial. **`bench new-app` no se vuelve a ejecutar.** Para que un bench nuevo vea el repositorio se usa `bench get-app --soft-link`, que crea el enlace simbólico y **registra la app en `sites/apps.txt`**. Un `ln -s` manual con `pip install -e` no la registra y `install-app` falla con `App kontaflow_sv not in apps.txt`.

Si `apps/kontaflow_sv` ya existe como directorio (por ejemplo, uno generado por `bench new-app`), se aparta antes. Las comprobaciones detienen el bloque, con código 1, antes de instalar:

```bash
(
  set -euo pipefail
  export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
  REPO=/ruta/a/este/repositorio                 # raíz del repo, donde está pyproject.toml
  cd ~/frappe-kf/kf-bench

  # 1. Validar el repositorio antes de tocar el bench
  grep -q '^name = "kontaflow_sv"' "$REPO/pyproject.toml" \
    || { echo "ERROR: $REPO no contiene el pyproject.toml de kontaflow_sv" >&2; exit 1; }

  # 2. Apartar lo que haya en apps/kontaflow_sv (directorio o enlace anterior)
  if [ -L apps/kontaflow_sv ]; then rm apps/kontaflow_sv
  elif [ -e apps/kontaflow_sv ]; then mv apps/kontaflow_sv ~/frappe-kf/kontaflow_sv.apartado-$(date +%Y%m%d%H%M%S); fi

  # 3. Enlazar y registrar la app
  bench get-app kontaflow_sv "$REPO" --soft-link

  # 4. Comprobar el enlace; si algo falla, el bloque se detiene aquí
  [ "$(readlink -f apps/kontaflow_sv)" = "$(readlink -f "$REPO")" ] \
    || { echo "ERROR: el enlace no apunta al repositorio indicado" >&2; exit 1; }
  [ ! -e "apps/kontaflow_sv/$(basename "$REPO")" ] \
    || { echo "ERROR: hay un enlace anidado dentro de apps/kontaflow_sv" >&2; exit 1; }
  grep -qx kontaflow_sv sites/apps.txt \
    || { echo "ERROR: kontaflow_sv no está en sites/apps.txt" >&2; exit 1; }
  echo "enlace correcto"

  # 5. Instalar en el sitio (solo se llega aquí si todo lo anterior pasó)
  bench --site kf.localhost install-app kontaflow_sv
)
```

Si una comprobación falla, corrige `REPO` y vuelve a ejecutar el bloque completo: el paso 2 retira el enlace anterior.

ERPNext está declarado como dependencia en `hooks.py` (`required_apps`) y en `pyproject.toml` (`[tool.bench.frappe-dependencies]`).

## 6. Verificación

```bash
export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
cd ~/frappe-kf/kf-bench
bench --site kf.localhost list-apps
bench --site kf.localhost set-config allow_tests true
bench --site kf.localhost run-tests --app kontaflow_sv
```

Resultado obtenido:

```
frappe       17.x.x-develop (09f83e0) develop
erpnext      17.x.x-develop (0d2bc1a) develop
kontaflow_sv 0.0.1                    feature_claude

kontaflow_sv.tests.test_instalacion.TestInstalacion
   ✔ test_apps_instaladas
   ✔ test_modulo_registrado
Ran 2 tests in 0.015s — OK
```

En un bench creado con las revisiones fijadas, `list-apps` muestra `frappe 17.0.0-dev kf-pin` y `erpnext 17.0.0-dev kf-pin`, porque se instalan desde la rama local `kf-pin`; los SHA son los mismos.

## Ingesta de DTE de compra (KF-02): migración, pruebas y lint

Tras traer los DocTypes `KontaFlow DTE Compra*` hay que sincronizarlos en el sitio. `bench migrate` es la vía estándar de Frappe y no destructiva; se ejecutó en `kf.localhost`:

```bash
export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
cd ~/frappe-kf/kf-bench
bench --site kf.localhost migrate
bench --site kf.localhost run-tests --app kontaflow_sv                                   # toda la app
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_dte_compra_parser   # solo el parser, sin base de datos
```

Resultado obtenido: 82 pruebas unitarias y 63 de integración, todas OK (unos 90 s: cada clase crea sus empresas y las de concurrencia son reales).

**Cotejo con los esquemas JSON de Hacienda** (`tests/test_esquema_ccf_v3.py` y `tests/test_esquema_ccf_v4.py`, 5 pruebas cada uno): comparan caso por caso lo que opinan el esquema y el parser. Los esquemas son archivos de Hacienda que no están en el repositorio; sin su variable, esas pruebas se omiten (el resultado muestra `skipped=5` por archivo):

```bash
# v3: copia pública del esquema (el ZIP oficial no trae fe-ccf-v3)
# v4: el ZIP oficial de Hacienda; solo se lee el miembro fe-ccf-v4.json, en memoria
KF_ESQUEMA_CCF_V3=/ruta/a/fe-ccf-v3-copia-publica.json \
KF_ESQUEMAS_ZIP=/ruta/a/JSON-Schemas-Hacienda.zip \
  bench --site kf.localhost run-tests --app kontaflow_sv
```

Requiere `jsonschema` (ya instalado en el entorno del bench). El esquema debe cargarse con `Decimal` para los importes: con `float`, `multipleOf` da falsos positivos.

**Pruebas de concurrencia real** (`tests/test_ingesta_concurrente.py`): lanzan 6 procesos (`tests/trabajador_concurrente.py`), cada uno con su propia conexión y transacción, sincronizados a una hora de salida común. Para que los otros procesos vean los datos, esta clase **confirma** (commit) una empresa de prueba con nombre propio de la ejecución y la elimina al terminar (la limpieza se registra con `addClassCleanup` y confirma en un `finally`, de modo que no queda nada a medias). Si una ejecución se interrumpe sin llegar a la limpieza, quedan empresas `KF Prueba C <token>` y `KF Prueba Z <token>` con su DTE: el token las identifica como de una ejecución anterior (nunca se reutilizan) y hay que borrarlas a mano.

El choque entre dos solicitudes llega de dos formas según `innodb_snapshot_isolation` de MariaDB (activo por defecto desde 11.6, también en la 11.8 documentada). Con él activo, el error 1020 **revierte la transacción completa** del que pierde. Ambos modos están cubiertos y se verificó con mutaciones; para repetirlo en un servidor desechable:

```bash
mariadb -uroot -pkf_dev_root -h127.0.0.1 -P3307 -e "SET GLOBAL innodb_snapshot_isolation=OFF"   # modo anterior
# ... ejecutar test_ingesta_concurrente ...
mariadb -uroot -pkf_dev_root -h127.0.0.1 -P3307 -e "SET GLOBAL innodb_snapshot_isolation=ON"    # restaurar
```

Las pruebas de integración crean las empresas `KF Prueba A` y `KF Prueba B` (con NIT ficticios) y un `Warehouse Type` «Transit» que ERPNext da por existente al crear una `Company`, porque este sitio no pasó por el asistente de configuración. Todo se deshace al terminar la clase de pruebas. **Las pruebas solo borran sus propios registros**: la limpieza (`tests/limpieza.py`) exige indicar las empresas de prueba y se niega a actuar sin alcance, y los conteos se limitan a esas empresas, de modo que el sitio puede tener otros DTE sin que las pruebas los vean ni los toquen. No se usa `BootStrapTestData` de ERPNext, que modifica el sitio completo al importarse.

Lint con la configuración del `pyproject.toml` (`ruff` se instaló solo en el venv de herramientas, fuera del repo, con `~/frappe-kf/tools/venv/bin/pip install ruff`):

```bash
~/frappe-kf/tools/venv/bin/ruff check kontaflow_sv     # All checks passed
~/frappe-kf/tools/venv/bin/ruff format --check kontaflow_sv
```

`ruff format --check` marca `kontaflow_sv/hooks.py` (plantilla generada por Frappe en KF-01, sin cambios de formato en KF-02).

### Sobre `dteJson` (KF-03-1)

Algunos sistemas de facturación exportan el DTE envuelto en un objeto raíz `{"dteJson": {...}}` junto con metadatos adicionales (firma, respuesta de Hacienda, etc.). Al ingresar por `parsear_dte_compra` (todos los tipos: `03` v3/v4, `05` v4, `06` v4 y `14` v2):

- **Desenvolvimiento:** si la raíz no tiene `identificacion` y tiene `dteJson` como objeto, se procesa un solo nivel del documento interior con las mismas reglas que un DTE sin sobre y se añade al final de `advertencias`: «El DTE venía dentro de un sobre dteJson; se procesó el documento interior.». Si `dteJson` no es un objeto (texto, lista, `null`…) o si la raíz incluye `identificacion` y `dteJson` a la vez, se rechaza.
- **Sello de recepción:** se busca primero en el DTE interior (`selloRecibido`, `selloRecepcion`, `SelloRecepcion`); si no viene ahí, se toma de la raíz del sobre con las mismas claves, sin inspeccionar subobjetos (como `respuestaHacienda`).
- **Original, hash y conflictos:** `dte_original` conserva el texto recibido completo (con el sobre), `dte_sha256` es el SHA-256 de ese texto y el límite `MAX_BYTES` se aplica al texto completo. Como consecuencia, si el mismo DTE llega una vez con sobre y otra sin sobre (en cualquier orden), sus hashes difieren y la segunda ingesta se rechaza como conflicto (`DuplicateEntryError`), conservando el primer registro intacto.

## Arranque diario

En una terminal nueva `bench` **no** está en el `PATH`: vive en el venv de `~/frappe-kf/tools/venv`. MariaDB y Valkey tampoco arrancan solos tras un reinicio.

El script `arrancar-servicios.sh` (se crea una vez, **fuera** del repo) arranca solo lo que falta:
- Si MariaDB o Valkey ya responden, los **reutiliza** sin tocarlos.
- Solo borra `mysqld.pid` y `mysqld.sock` cuando el PID guardado no corresponde a un `mariadbd` vivo.
- Espera como máximo 60 s por servicio. Si alguno no responde, imprime el error con las últimas líneas de su log y termina con código 1.

```bash
cat > ~/frappe-kf/tools/arrancar-servicios.sh <<'SCRIPT'
#!/usr/bin/env bash
# Arranca MariaDB y Valkey de KontaFlow solo si no están activos.
# Sale con código 1 si alguno no responde dentro del tiempo límite.
set -u
KF=${KF:-$HOME/frappe-kf}
ESPERA=${ESPERA:-60}

mariadb_ok() { mariadb -uroot -pkf_dev_root -h127.0.0.1 -P3307 -e "select 1" >/dev/null 2>&1; }
valkey_ok() { valkey-cli -p "$1" ping 2>/dev/null | grep -q PONG; }
esperar() { # esperar "<nombre>" <comando...>
  local nombre=$1 i=0; shift
  until "$@"; do
    i=$((i + 1))
    if [ "$i" -ge "$ESPERA" ]; then echo "ERROR: $nombre no respondió en ${ESPERA}s" >&2; return 1; fi
    sleep 1
  done
  echo "$nombre: activo"
}

fallo=0

# MariaDB
pid_file=$KF/mariadb/run/mysqld.pid
if mariadb_ok; then
  echo "MariaDB: ya activo"
else
  if [ -f "$pid_file" ] && [ "$(ps -p "$(cat "$pid_file")" -o comm= 2>/dev/null)" = "mariadbd" ]; then
    echo "MariaDB: proceso vivo (pid $(cat "$pid_file")), esperando a que responda"
  else
    rm -f "$pid_file" "$KF/mariadb/run/mysqld.sock"   # restos de un apagado sin cierre limpio
    mkdir -p "$KF/mariadb/run"
    nohup mariadbd --defaults-file="$KF/mariadb/my.cnf" > "$KF/mariadb/run/server.log" 2>&1 &
  fi
  esperar MariaDB mariadb_ok || { tail -n 5 "$KF/mariadb/run/server.log" >&2; fallo=1; }
fi

# Valkey (caché y cola)
for par in cache:13000 queue:11000; do
  nombre=${par%%:*}; puerto=${par##*:}
  if valkey_ok "$puerto"; then
    echo "Valkey $nombre: ya activo"
  else
    (cd "$KF/kf-bench" && nohup valkey-server "config/redis_$nombre.conf" > "logs/valkey_$nombre.log" 2>&1 &)
    esperar "Valkey $nombre" valkey_ok "$puerto" || { tail -n 5 "$KF/kf-bench/logs/valkey_$nombre.log" >&2; fallo=1; }
  fi
done
exit "$fallo"
SCRIPT
chmod +x ~/frappe-kf/tools/arrancar-servicios.sh
```

Cada día, o tras un reinicio:

```bash
export PATH=$HOME/frappe-kf/tools/venv/bin:$PATH
bench --version   # 5.31.1
~/frappe-kf/tools/arrancar-servicios.sh || echo "Revisa los logs en ~/frappe-kf/mariadb/run/ y ~/frappe-kf/kf-bench/logs/"
cd ~/frappe-kf/kf-bench
bench start       # servidor de desarrollo (no se ejecutó en KF-01)
```

Sitio: `http://kf.localhost:8000`, usuario `Administrator`, contraseña `admin_dev_kf`. No se probó `bench start` ni el acceso web.

### Cola de trabajos en segundo plano (worker)

`bench serve` sirve la web, pero **no procesa la cola de trabajos** (RQ en Valkey, puerto 11000). Esa cola es compartida por todos los sitios del bench (`kf.localhost`, `demo.localhost`…). Frappe rechaza encolar cuando la cola pasa de su límite, que es 500 más 50 por sitio. Entonces falla cualquier guardado que encole algo, con el mensaje «Demasiados trabajos en segundo plano en cola (N)». En producción (VPS, KF-15) los workers los gestiona el supervisor y esto no ocurre.

**Qué la llena.** Cada documento borrado encola un `delete_dynamic_links`, salvo en pruebas, instalación o migración, donde se ejecuta en el momento. Por eso:
- el alta de una empresa con catálogo deja unos 200 trabajos, uno por cada cuenta por defecto de ERPNext que reemplaza el importador;
- borrar una empresa con sus transacciones deja otros tantos.

Pasó el 2026-12-16 en `demo.localhost`: a la tercera alta seguida, guardar las cuentas de enlace falló.

**Ver cuántos trabajos hay**, por sitio y método:

```bash
cd ~/frappe-kf/kf-bench/sites
../env/bin/python - <<'PY'
import frappe
from collections import Counter
from frappe.utils.background_jobs import get_queues
frappe.init(site="kf.localhost", sites_path=".")
frappe.connect()
for q in get_queues():
    jobs = q.get_jobs()
    print(q.name, len(jobs), Counter((j.kwargs or {}).get("site") for j in jobs))
PY
```

**Para una demo, o para varias altas seguidas**, levanta un worker en otra terminal, junto a `bench serve`:

```bash
cd ~/frappe-kf/kf-bench
~/frappe-kf/tools/venv/bin/bench worker
```

El worker procesa los trabajos de **todos** los sitios, también los acumulados de `kf.localhost`, que incluyen `create_contact` de usuarios de prueba. Si no quieres tocar otros sitios, ejecuta solo los de uno (en el ejemplo, `demo.localhost`) sin worker:

```bash
cd ~/frappe-kf/kf-bench/sites
../env/bin/python - <<'PY'
import frappe
from frappe.utils.background_jobs import get_queues
frappe.init(site="demo.localhost", sites_path=".")
frappe.connect()
pendientes = [(q, j) for q in get_queues() for j in q.get_jobs() if (j.kwargs or {}).get("site") == "demo.localhost"]
frappe.destroy()
for q, j in pendientes:
    q.remove(j)
    j.perform()   # cada trabajo abre y cierra su propio contexto del sitio
print(len(pendientes), "trabajos ejecutados")
PY
```

## KF-04.3 · Vista previa del Libro de Compras en Desk

Usa un sitio de desarrollo con el asistente inicial de Frappe y ERPNext completado.
Arranca los servicios, instala el reporte y abre Desk.

```bash
cd ~/frappe-kf/kf-bench
~/frappe-kf/tools/arrancar-servicios.sh
bench --site kf.localhost migrate
bench start
```

En otra terminal, abre `bench --site kf.localhost console`. Crea las empresas y los
borradores ficticios con los helpers de la suite. Conserva la consola abierta para
la limpieza. La contraseña solo se usa para el usuario temporal de esta prueba.

```python
from getpass import getpass

import frappe
from frappe.utils.password import update_password
from kontaflow_sv.ingesta.servicio import ingestar_dte_compra
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes, nc_con_importes, nd_con_importes
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B

frappe.set_user("Administrator")
fx = FixturesDePrueba()
fx.preparar()
empresa = fx.empresa("A", NIT_EMPRESA_A)
ajena = fx.empresa("B", NIT_EMPRESA_B)
usuario = fx.usuario("contador", empresa.name, "Accounts User")
update_password(usuario, getpass("Contraseña temporal: "))
dte_1 = ingestar_dte_compra(
    empresa.name,
    ccf_con_importes(1, "2026-09-01", gravada="10.11", exenta="1.02", no_suj="2.10", iva="1.20"),
)["name"]
nc = ingestar_dte_compra(
    empresa.name,
    nc_con_importes(2, fecha="2026-09-10", gravada="30.22", exenta="4.03", no_suj="3.10", iva="3.92"),
)["name"]
nd = ingestar_dte_compra(
    empresa.name,
    nd_con_importes(3, fecha="2026-09-30", gravada="5.33", exenta="0.10", iva="0.69"),
)["name"]
frappe.db.commit()
print(empresa.name, ajena.name, usuario, dte_1, nc, nd)
```

1. Entra en `http://kf.localhost:8000` con `Administrator`. Busca **Vista previa del Libro de Compras** en la barra de búsqueda de Desk. Verifica que **Empresa** y **Mes** sean obligatorios y que el mes aparezca vacío al abrir el reporte sin parámetros.
2. Selecciona la empresa A y escribe `2026-09`. Deben aparecer tres borradores de tipos **03**, **05** y **06** y una fila **Total**. **Documento relacionado** queda vacío para el CCF y muestra la referencia ficticia guardada para cada nota. El reporte muestra los importes con el signo del libro. El CCF y la nota de débito suman, y la nota de crédito resta. Comprueba el aviso de un borrador con advertencias por el IVA de `1,20` declarado en el CCF sobre una base de `10,11`. El total debe ser `-14,78` en gravadas, `-2,91` en exentas, `-1,00` en no sujetas y `-2,03` en **IVA del DTE con signo**. Los separadores dependen del idioma del sitio.
3. Abre el enlace **Borrador** de la nota de crédito. Si se muestra un panel lateral, selecciona **Abrir en página completa**. Verifica que abra `nc` con estado **Borrador** y que conserve las gravadas de `30,22` y el IVA de `3,92` en positivo. La fila **Total** debe tener vacía la columna **Borrador**.
4. Regresa al reporte, cambia el mes a `2026-10` y verifica que aparezca el mensaje «No hay borradores del Libro de Compras para la empresa y el mes indicados» con el reporte vacío.
5. Abre una sesión privada con el usuario temporal. Repite la consulta y el enlace para la empresa A. Busca la empresa B en el filtro y comprueba que no se pueda seleccionar con ese usuario.

Al terminar, cierra la sesión privada y elimina solo los datos de esta ejecución
desde la misma consola.

```python
frappe.set_user("Administrator")
fx.limpiar()
frappe.db.commit()
```

## KF-05 · Exportar a Excel el Libro de Compras

Usa un sitio de desarrollo con el asistente inicial completado. Arranca los
servicios y Desk como en KF-04.3 y usa los mismos borradores ficticios. Haz la
descarga antes de ejecutar la limpieza de esa sección.

1. Abre **Vista previa del Libro de Compras**. Selecciona la empresa de prueba, escribe `2026-09` y pulsa **Exportar libro de compras (Excel)**.
2. Abre `<empresa>_Libro de compras_2026-09_borradores.xlsx` en Excel o LibreOffice Calc y deja que se recalculen las fórmulas. Comprueba que tenga una sola hoja, **LibroCompras**, con columnas A–AE. La cabecera muestra el título en A1, la empresa en C2, **SEPTIEMBRE** en B3, **2026** en E3, el NIT en B4 y el NRC en E4. Los tres borradores ocupan las filas 8 a 10 en orden de emisión.
3. Comprueba que O suma G a N por fila. El CCF aporta `14,43`, la nota de crédito `-41,27` y la nota de débito `6,12`. La fila **TOTALES DEL PERÍODO** (11) muestra `-3,91` en G, `-14,78` en J, `-2,03` en N y `-20,72` en O. Coteja G con la suma de **Exentas** y **No sujetas** de la vista previa, J con **Gravadas** y N con **IVA del DTE con signo**.
4. En la fila 12, verifica que aparezca «Cuadra con la exportación». Cambia J8 de `10,11` a `10,12` y comprueba que J11 y O11 se recalculen y se resalten en rojo. Los valores de control en la fila 12 permanecen fijos y el estado cambia a «Editado a mano: revisa los totales». Deshaz la edición y comprueba que se restablezca el estado inicial.
5. Repite la descarga en una sesión privada con el usuario temporal limitado a la empresa A. La descarga requiere permiso **Exportar** sobre **KontaFlow DTE Compra**, permiso de lectura y acceso a la empresa. Comprueba que una empresa ajena se rechace.
6. Con la misma empresa, cambia el mes a un período vacío, como `2026-10`, y pulsa **Exportar libro de compras (Excel)**. El navegador permanece en el reporte y Desk muestra «No hay borradores del Libro de Compras para la empresa y el mes indicados».
7. Elimina los datos ficticios siguiendo la limpieza de KF-04.3.

| Columnas | Contenido exportado para los DTE 03, 05 y 06 |
| --- | --- |
| A–F | Correlativo con fórmula, fecha de emisión, código de generación con guiones, NRC, NIT y nombre del proveedor. La columna C resalta códigos duplicados dentro del detalle. |
| G–I | Suma de exentas y no sujetas internas en G. H e I quedan vacías. |
| J–M | Gravadas internas en J. K, L y M quedan vacías. |
| N–Q | IVA guardado en N, total de compras con IVA en O, IVA retenido a terceros en P y Q vacía. |
| R–V | NIT del proveedor como texto, tipo de DTE de dos caracteres, versión numérica, número de control y sello de recepción, si consta. |
| W–X | Serie y resolución de documento impreso. Ambas quedan vacías. |
| Y–AB | IVA percibido, FOVIAL (D1), COTRANS (C8) y retención de renta. AB usa `resumen.reteRenta` guardado del CCF v3. Para CCF v4 y notas v4 escribe cero porque esas versiones carecen del campo. |
| AC–AE | Monto de operación del DTE en AC, referencias relacionadas en orden de registro en AD (separadas por punto y coma, vacío para CCF) y AE vacía. |

El total en O comprende las bases y el crédito fiscal. Las compras a sujetos excluidos (Q), la retención de IVA (P), el IVA percibido (Y), las contribuciones (Z y AA) y la retención de renta (AB) tienen totales separados. AC es un dato de conciliación de cada DTE. Los importes de las notas de crédito se exportan con signo negativo.

Las fórmulas (A, O, totales y estado de control) no llevan valor en caché: un visor que no recalcula (vista protegida, previsualizador del navegador o del correo) las muestra vacías hasta habilitar la edición; Excel y LibreOffice las calculan al abrir.

G y J se exportan netas de los descuentos globales por categoría del CCF (`totalGravada − descuGravada` en J; `(totalExenta − descuExenta) + (totalNoSuj − descuNoSuj)` en G), y la vista previa muestra **Gravadas (netas)**, **Exentas (netas)** y **No sujetas (netas)** con el mismo criterio. Las notas (05 y 06) y el sujeto excluido (14) no traen descuentos globales por categoría, por lo que esos tres campos quedan en cero.

Tras actualizar a KF-05-5, ejecuta la migración para crear los tres campos en **KontaFlow DTE Compra** y rellenar los borradores tipo `03` ya existentes (parche idempotente):

```bash
bench --site kf.localhost migrate
```

| Campo del DTE (CCF 03) | Campo del borrador | Uso en vista previa y Libro de Compras A:AE |
| --- | --- | --- |
| `resumen.descuGravada` | `descu_gravada` | Se resta de `total_gravada` en **Gravadas (netas)** y columna **J**. |
| `resumen.descuExenta` | `descu_exenta` | Se resta de `total_exenta` en **Exentas (netas)** y columna **G**. |
| `resumen.descuNoSuj` | `descu_no_suj` | Se resta de `total_no_suj` en **No sujetas (netas)** y columna **G**. |

## KF-06.1 · Ingerir una nota de crédito y una nota de débito

Con los servicios de desarrollo iniciados, ejecuta `bench --site kf.localhost migrate`.
La migración de Frappe crea la tabla hija **KontaFlow DTE Compra Relacionado** y
añade campos opcionales a los DocTypes existentes.

El POST `/api/method/kontaflow_sv.api.ingestar_dte_compra` sigue recibiendo
`company` y `dte_json` (el texto JSON original). Acepta los CCF existentes y los
tipos `05` (nota de crédito) y `06` (nota de débito) v4. Para verificarlo con
datos ficticios, abre `bench --site kf.localhost console` y ejecuta:

```python
import frappe
from kontaflow_sv.api import ingestar_dte_compra
from kontaflow_sv.tests.fixtures import FixturesDePrueba, nc_con_importes, nd_con_importes
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A

frappe.set_user("Administrator")
fx = FixturesDePrueba()
try:
    fx.preparar()
    empresa = fx.empresa("A", NIT_EMPRESA_A)
    for crear_json in (nc_con_importes, nd_con_importes):
        original = crear_json()
        resultado = ingestar_dte_compra(company=empresa.name, dte_json=original)
        doc = frappe.get_doc("KontaFlow DTE Compra", resultado["name"])
        print(doc.tipo_dte, doc.version, doc.estado, doc.total_gravada, doc.iva)
        print(doc.documentos_relacionados[0].numero_documento, doc.advertencias)
        print(ingestar_dte_compra(empresa.name, original)["resultado"])
finally:
    fx.limpiar()
    frappe.db.commit()
```

Cada nota queda en **Borrador** con gravadas `100,00`, IVA declarado `12,00` y
una advertencia sobre la diferencia con el 13 %. La referencia se guarda con
tipo de documento, tipo de generación, número y fecha de emisión. El reintento
idéntico devuelve `existente`. La consulta, la vista previa y la aplicación de
signos al exportar las notas corresponden a KF-06.2.

## Limitaciones y pendientes

- MariaDB 13.0.2 no está en la matriz probada de Frappe (ver arriba).
- Falta `cronie`: no hay backups programados. No afecta a un sitio desechable.
- Verificado en un bench nuevo creado desde cero con las revisiones fijadas (instalación, sitio, ERPNext, enlace de la app y pruebas). La sección 1 se probó con los mismos comandos, ejecutados desde un script y no pegando el bloque literal, porque la guía usa las rutas definitivas `~/frappe-kf`. Ese bench de prueba se eliminó.
- Los bloques de las secciones 3 a 6 y el arranque diario se ejecutaron tal cual, con solo la ruta y el nombre del sitio sustituidos en la prueba del bench nuevo.
- No se probaron `bench start`, el workers, ni la interfaz web.
- La licencia de la app (`mit`, valor por defecto del generador) es una decisión pendiente. ERPNext y Frappe son GPL-3.0 y MIT respectivamente; confirmar antes de publicar.
- El correo de autor en `pyproject.toml` es ficticio (`dev@kontaflow.invalid`).

## KF-07 · Ingerir y revisar una factura de sujeto excluido (14 v2)

Desde el directorio del bench y con los servicios de desarrollo iniciados, ejecuta la migración
antes de ingerir o consultar DTE con esta versión de la app.

```bash
bench --site kf.localhost migrate
```

La migración agrega `emisor_tipo_documento` y `total_compra` a **KontaFlow DTE Compra** y
`compra` a **KontaFlow DTE Compra Item**. Los tres campos son opcionales en los DocTypes.
El parser exige sus valores para el tipo 14 v2.

El POST `kontaflow_sv.api.ingestar_dte_compra` conserva los parámetros `company` y `dte_json`.
Para el tipo 14 valida el NIT del **emisor del JSON** contra el Tax ID de la empresa seleccionada.
El borrador guarda el NIT, NRC y nombre de la empresa en `receptor_*`. Guarda los datos del
proveedor, que llegan en el `receptor` del JSON, en `emisor_*`. `numDocumento` va en
`emisor_nit`, `nombre` en `emisor_nombre` y `tipoDocumento` en `emisor_tipo_documento`
(13 para DUI, 36 para NIT). `emisor_nrc` queda vacío. El JSON original se conserva íntegro.

| Campo del DTE | Campo del borrador | Libro de Compras A:AE |
| --- | --- | --- |
| `cuerpoDocumento[].compra` | `items[].compra` | |
| `resumen.totalCompra` | `total_compra` | |
| `resumen.totalDescu` | `total_descuentos` | |
| `resumen.subTotal` | `sub_total` y `monto_total_operacion` | Q y AC |
| `resumen.reteRenta` | `retencion_renta` | AB |
| `resumen.totalPagar` | `total_pagar` | |
| `receptor.numDocumento`, `receptor.nombre`, `receptor.tipoDocumento` | Datos del proveedor | E, F y AE |
| `identificacion.codigoGeneracion`, `tipoDte`, `version`, `numeroControl` y sello si se recibió | Identificación del borrador | C, S, T, U y V |

Si `resumen.totalDescu` difiere en más de `0,01` de `resumen.descu` más la suma de `montoDescu`
de los ítems, se crea el borrador con el valor recibido y una advertencia que indica ambos importes.
El esquema oficial solo describe `totalDescu` como «Total de Descuentos» y falta un DTE real
verificable que confirme esa fórmula.

Además, el parser del 14 añade advertencias (sin rechazar el borrador) en estos dos casos,
a continuación de la de `resumen.totalDescu` (KF-07-2):

- **Importe de cada ítem:** si `cuerpoDocumento[numItem].compra` difiere en más de `0,01` de
  `cantidad × precioUni − montoDescu` (calculado con `Decimal` exacto, sin redondear antes de
  comparar), se advierte indicando el número de ítem, la compra recibida y el importe esperado.
- **Formato del documento del proveedor:** se guarda `receptor.numDocumento` tal como viene, sin
  normalizar, y se advierte si con `tipoDocumento` `13` (DUI) no tiene exactamente el formato
  `#########` o `########-#`, o si con `36` (NIT) no tiene exactamente el formato
  `##############` o `####-######-###-#` (solo dígitos ASCII).

Los importes del 14 se guardan sin signo negativo y suman en la salida. El subtotal de Q es el
total de los ítems menos el descuento global, antes de retener la renta. La vista previa separa
**Compras a sujetos excluidos** y **Retención de renta** en sus propias columnas. Las bases gravada,
exenta y no sujeta y el IVA quedan en cero en el borrador y la vista previa. En el XLSX, D, G:N, P
y R quedan vacías en la fila del 14. O conserva la fórmula sobre G:N y se muestra vacía en esa fila.
El pie suma Q y AB por separado y compara ambas columnas con su fila de control. Q queda fuera
del total de O. E4 toma el NRC de la empresa cuando es único para el período.

### Formulario del borrador (KF-07-1)

El formulario rotula los datos según la normalización de KF-07, igual en todos los tipos: la
sección **Proveedor y empresa** muestra a la izquierda el proveedor (`emisor_*`) y a la derecha la
empresa (`receptor_*`). En un 14 la empresa es quien emite el DTE y el proveedor es su receptor.

La tabla de ítems de un 14 muestra **Compra a sujeto excluido** en lugar de **Venta gravada**, y al
abrir una fila solo aparecen los importes que aplican al tipo. El cambio de columnas lo hace
`kontaflow_dte_compra.js` en cada `refresh`, también al pasar de un documento a otro sin recargar.
**Límite:** si una persona personalizó las columnas de la tabla (ajustes de la cuadrícula de
Frappe), se respeta su selección y el script no la cambia; el `depends_on` del ítem sigue ocultando
el valor que no aplica. Para volver a las columnas por defecto, restablece los ajustes de la
cuadrícula.

En un sitio que no pasó por el asistente de configuración, los importes de los ítems pueden
mostrarse con el símbolo de la moneda por defecto del sitio (por ejemplo `₹`), porque los campos
`Currency` no indican moneda. En un sitio configurado para El Salvador se muestran en USD.

### Recorrido en Desk con datos ficticios

1. En un sitio de desarrollo, usa una Company ficticia con Tax ID `00000000000002`. Abre
   `bench --site kf.localhost console` y ejecuta el siguiente ejemplo. Sustituye el nombre de la
   empresa por el que creaste. Para combinarlo con el recorrido de los tipos 03, 05 y 06, usa la
   misma empresa y mes y un código de generación libre.

   ```python
   from kontaflow_sv.api import ingestar_dte_compra
   from kontaflow_sv.tests.fixtures import fse_con_importes

   resultado = ingestar_dte_compra("Empresa ficticia", fse_con_importes(14007, sello="SELLO FICTICIO"))
   print(resultado)
   frappe.db.commit()
   ```
2. Repite la ingesta con el mismo texto. Debe responder `existente` con el mismo nombre.
   En Desk, abre el borrador. Debe mostrar el proveedor ficticio, DUI `00000000-1`, tipo
   `13`, compra de `100.24`, descuentos de `1.24`, subtotal de `99.11`, renta de `9.91`
   y total a pagar de `89.20`.
3. Abre **Vista previa del Libro de Compras**, selecciona la empresa y el mes `2026-09`.
   La fila del 14 muestra `99.11` en compras a sujetos excluidos, `9.91` en retención de
   renta y cero en las bases y el IVA.
4. Pulsa **Exportar libro de compras (Excel)** y abre el XLSX en una hoja de cálculo que
   recalcule las fórmulas. Comprueba Q y AC (`99.11`), AB (`9.91`), E (DUI), AE (`13`),
   S (`14`), T (`2`), U (número de control) y V (sello). Con solo este borrador, la
   fila TOTAL muestra `99.11` en Q, `9.91` en AB y cero en O. Edita Q y luego AB,
   restaurando el dato entre ediciones, y comprueba que el estado del control cambie y
   se resalte el total afectado.

## KF-08.1 · Catálogos de Hacienda

Los siete catálogos oficiales de facturación electrónica usados por la app (**CAT-002**,
**CAT-012**, **CAT-013**, **CAT-014**, **CAT-015**, **CAT-019** y **CAT-022**) van
versionados dentro del repositorio en `kontaflow_sv/catalogos/hacienda.json` y se
almacenan en el DocType **KontaFlow Catalogo Hacienda**.

### Sincronización automática

La función idempotente `kontaflow_sv.catalogos.sincronizar.sincronizar_catalogos()` está
registrada en `hooks.py` bajo `after_install` y `after_migrate`. Por tanto, los catálogos
se sincronizan automáticamente al instalar la app en un sitio nuevo y en cada
`bench --site <sitio> migrate`:

- Inserta los registros que falten con `activo = 1`.
- Actualiza `descripcion`, `departamento`, `seccion`, `notas` y `activo` si cambiaron.
- Marca `activo = 0` los registros de esos siete catálogos que ya no aparezcan en
  `hacienda.json`, sin borrarlos.

### Cómo regenerar `hacienda.json` desde el libro oficial

Si Hacienda publica una nueva versión de `Catalogos-Facturacion-Electronica-Hacienda.xlsx`,
regenera `kontaflow_sv/catalogos/hacienda.json` usando el intérprete Python del bench (que
incluye `openpyxl`) desde la raíz del repositorio:

```bash
~/frappe-kf/kf-bench/env/bin/python -m kontaflow_sv.catalogos.generar \
  /ruta/a/Catalogos-Facturacion-Electronica-Hacienda.xlsx
```

Por defecto escribe en `kontaflow_sv/catalogos/hacienda.json` leyendo la hoja `Hoja1`
(se pueden cambiar con `--salida` y `--hoja`). Tras regenerar, corre las pruebas
unitarias y `bench --site kf.localhost migrate` para sincronizar el sitio:

```bash
cd ~/frappe-kf/kf-bench
bench --site kf.localhost migrate
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_catalogos_hacienda
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_catalogos_sincronizacion
```

## KF-08.2 · Campos fiscales SV en Company, Supplier y Customer

Los datos fiscales de El Salvador se añaden como campos personalizados creados por código
(`kontaflow_sv/configuracion/campos_fiscales.py`) en **Company**, **Supplier** y **Customer**,
sin usar `fixtures` ni Customize Form. El número de NIT o DUI sigue almacenándose en el campo
estándar `tax_id` de ERPNext (no se crea un campo duplicado).

### Instalación automática

La función idempotente `kontaflow_sv.configuracion.campos_fiscales.instalar_campos_fiscales()`
está registrada en `hooks.py` bajo `after_install` y `after_migrate` (a continuación de
`sincronizar_catalogos`). Al instalar la app o ejecutar `bench --site kf.localhost migrate`,
crea o actualiza la sección colapsable **Datos fiscales SV** (`kf_seccion_fiscal`) en **Company**,
la pestaña **Datos fiscales SV** (`kf_pestana_fiscal`) en **Supplier** y **Customer**, y los seis
campos opcionales en cada uno de los tres DocTypes (eliminando de forma idempotente cualquier
Custom Field `kf_*` obsoleto de la app en esos DocTypes):

| Campo | Tipo | Catálogo / opciones | Notas |
| --- | --- | --- | --- |
| `kf_tipo_documento` | Link | `KontaFlow Catalogo Hacienda` (`CAT-022`, activos) | El número va en `tax_id`. |
| `kf_nrc` | Data | — | Se normaliza a solo dígitos (`^[0-9]{1,8}$`). |
| `kf_actividad_economica` | Link | `KontaFlow Catalogo Hacienda` (`CAT-019`, activos) | — |
| `kf_tipo_contribuyente` | Select | Vacío, Gran / Mediano / Otro contribuyente | Constante `OPCIONES_TIPO_CONTRIBUYENTE`. |
| `kf_departamento` | Link | `KontaFlow Catalogo Hacienda` (`CAT-012`, activos) | — |
| `kf_municipio` | Link | `KontaFlow Catalogo Hacienda` (`CAT-013`, activos) | `depends_on: kf_departamento`; filtrado por el departamento seleccionado. |

Ubicación en Desk:
- **Company:** sección colapsable **Datos fiscales SV** (`kf_seccion_fiscal`) tras
  `reporting_currency` en la pestaña **Detalles** (debajo de `tax_id`).
- **Supplier** y **Customer:** pestaña propia **Datos fiscales SV** (`kf_pestana_fiscal`)
  inmediatamente tras la pestaña **Impuesto** (después de `tax_withholding_group` y
  `tax_withholding_category`, respectivamente).

### Reglas de validación en el servidor

El hook `validate` (`validar_campos_fiscales_doc`) aplica las siguientes reglas en los tres
DocTypes (si ningún campo `kf_*` tiene valor, el registro se guarda sin cambios para no
afectar registros existentes):

- **Catálogo y estado activo:** cada enlace `kf_*` debe existir en `KontaFlow Catalogo Hacienda`,
  pertenecer a su catálogo esperado (`CAT-022`, `CAT-019`, `CAT-012` o `CAT-013`) y tener
  `activo = 1`.
- **Municipio y departamento:** `kf_municipio` exige `kf_departamento` y debe pertenecer al
  código del departamento seleccionado (se admite la pareja `CAT-012-00` + `CAT-013-00` para
  extranjeros). Si cambia el departamento y el municipio ya no corresponde, se rechaza.
- **NRC:** se eliminan guiones y espacios y se valida el patrón `^[0-9]{1,8}$`.
- **Formato de `tax_id`:** `tax_id` **solo se valida si hay `kf_tipo_documento`**. Cuando
  `kf_tipo_documento` es NIT (`36`) y hay `tax_id`, se valida que tenga 14 dígitos (con o sin
  guiones) o 9 dígitos (DUI homologado); cuando es DUI (`13`), 9 dígitos (con o sin guion).
  Sin `kf_tipo_documento` o con otros tipos de documento, `tax_id` no se valida y nunca se
  reescribe.

Pruebas del módulo:

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_campos_fiscales
cd ~/frappe-kf/kf-bench
bench --site kf.localhost migrate
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_campos_fiscales_integracion
```

## KF-21 · Idioma español salvadoreño (`es-SV`)

La app registra el idioma derivado **`es-SV`** («Español (El Salvador)»), basado en `es`. Frappe carga primero la traducción genérica `es` y encima los términos de `kontaflow_sv/translations/es-SV.csv`. Así se corrige la terminología contable («General Ledger» → «Libro mayor», «Balance Sheet» → «Balance general», «Journal Entry» → «Partida contable») sin afectar a quien use `es`.

- **Instalación:** `kontaflow_sv.configuracion.idioma_es_sv.instalar_idioma_es_sv()` corre en `after_install` y `after_migrate`. Crea el registro `Language` `es-SV` si falta. No cambia el idioma del sistema ni el de ningún usuario. `migrate` limpia la caché de traducciones.
- **Activarlo:** en Desk, **Mi configuración** → campo **Idioma** → «Español (El Salvador)» → guardar y recargar la página.
- **Añadir o corregir un término:**
  1. Edítalo primero en la tabla «Términos cubiertos» de [`glosario-es-SV.md`](glosario-es-SV.md).
  2. Haz el mismo cambio en `es-SV.csv`: dos columnas `texto original,traducción`, sin encabezado, en el mismo orden que el glosario.
  3. La prueba unitaria `kontaflow_sv.tests.test_traduccion_es_sv` exige que el glosario y el CSV coincidan fila por fila. Las utilidades que leen el glosario están en `kontaflow_sv/tests/glosario_es_sv.py` (solo para pruebas).

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_traduccion_es_sv
cd ~/frappe-kf/kf-bench
bench --site kf.localhost migrate
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_traduccion_es_sv_integracion
```

## KF-08.3 · Importar el catálogo de cuentas de una empresa

Cada empresa salvadoreña tiene su propio catálogo de cuentas en Excel. `kontaflow_sv/catalogo_cuentas/` lo convierte en el árbol de cuentas (`Account`) de una `Company`. Los tipos de cuenta (Por cobrar, Por pagar, Banco…) se asignan aparte, en KF-08.6.

**Formatos admitidos.** Excel `.xls` o `.xlsx`, primera hoja, con las columnas `id_cuenta` y `nombre_cuenta`. Los encabezados admiten mayúsculas y espacios. Las columnas extra (`categoria`, `nivel`, `tipo_nivel`, `naturaleza`) se ignoran.
- Un código guardado como número (`1101.0`) se normaliza a `1101`.
- Del nombre solo se quitan los espacios de los extremos.
- La madre de cada cuenta es la cuenta con el **prefijo propio más largo**. Así se aceptan niveles saltados y cuentas repetidas con ceros (`1100`, `110000`, `11000000`, `1100000000`).
- Una cuenta con hijas es de grupo; sin hijas, de detalle.

**Clases.** El tipo raíz sale del primer dígito. Por defecto: `{"1": "Asset", "2": "Liability", "3": "Equity", "4": "Expense", "5": "Income"}`. Si hay otras clases, la validación falla hasta que se indique qué hacer con ellas:
- `mapa_clases={"6": "Equity"}` para una liquidadora de resultados;
- `excluir_clases=["6", "7"]` para cuentas de orden, que ERPNext no maneja. Las excluidas salen en `resumen.clases_excluidas`.

**Vista previa e importación.** El método es `kontaflow_sv.api.importar_catalogo_cuentas` (POST). Recibe `company`, `file_url` (un `File` ya subido), `mapa_clases`, `excluir_clases` y `confirmar`.
- **Requisitos:** solo el rol **Accounts Manager**, igual que el importador de ERPNext; `System Manager` sin ese rol se rechaza. Además, permiso de escritura sobre la empresa y que la empresa no tenga partidas en el mayor.
- **`confirmar=0` (por defecto):** devuelve `valido`, `resumen`, `errores` (todos, con número de fila) y `muestra` (20 cuentas con su madre), **sin escribir nada**.
- **`confirmar=1`:** si el archivo es válido, borra el catálogo anterior y crea el nuevo.
  - **Qué se borra:** el catálogo anterior y lo que depende de él: plantillas de impuestos de venta, compra y por artículo (`Item Tax Template`, que ERPNext crea con cada empresa de El Salvador), cuentas de terceros y de modos de pago, y las cuentas por defecto de la empresa.
  - **Si algo falla:** todo se deshace con un savepoint y el catálogo anterior queda intacto. Si una de esas configuraciones está en uso (p. ej. un artículo usa la plantilla), el mensaje en español dice cuál.
  - **Para quién es:** el importador es para **empresas nuevas**.

```python
# bench --site kf.localhost console
from kontaflow_sv.api import importar_catalogo_cuentas
previa = importar_catalogo_cuentas(company="Mi Empresa", file_url="/private/files/catalogo.xls",
                                   mapa_clases={"6": "Equity"}, confirmar=0)
print(previa["valido"], previa["errores"], previa["resumen"])
importar_catalogo_cuentas(company="Mi Empresa", file_url="/private/files/catalogo.xls",
                          mapa_clases={"6": "Equity"}, confirmar=1)
```

Pruebas:

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_catalogo_cuentas
cd ~/frappe-kf/kf-bench
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_catalogo_cuentas_integracion
```

## KF-08.6 · Cuentas de enlace por empresa

Tras importar el catálogo (KF-08.3), las cuentas por defecto de la empresa quedan vacías. Las cuentas de enlace dicen qué cuenta del catálogo cumple cada papel: Proveedores, Clientes, Banco, Caja chica, Ventas, IVA crédito y débito, retenciones, pago a cuenta, Inventario, Costo de venta y «Gastos por clasificar». La tabla de papeles está en `kontaflow_sv/configuracion/cuentas_enlace.py`.

**Dónde se ven.** Los papeles que ERPNext ya tiene usan sus campos de «Default Accounts» (y de Stock). Los propios están en la sección colapsable **«Cuentas SV (KontaFlow)»** de la pestaña **Accounts** de la empresa. Se instalan solos en cada `migrate`, y la limpieza de campos obsoletos de KF-08.2 no los toca porque ambos usan el registro único `configuracion/registro_campos.py`.

**Validación al guardar la empresa** (solo de los papeles nuevos o cambiados): la cuenta es de la misma empresa, de detalle, activa y del tipo raíz del papel; si ya tiene un `account_type` distinto, se rechaza. Una cuenta no puede cumplir dos papeles, salvo IVA débito a contribuyentes y a consumidor final. Al guardar, la cuenta recibe el `account_type` del papel si no tenía.

**Propuesta y aplicación.** Requieren el rol **Accounts Manager** y permiso de escritura sobre la empresa. La propuesta solo elige cuando hay un único candidato; si hay varios, los lista y no propone ninguno.

```python
# bench --site kf.localhost console
from kontaflow_sv.api import proponer_cuentas_enlace, aplicar_cuentas_enlace
res = proponer_cuentas_enlace("Mi Empresa")   # solo lectura: propuesta, actuales, obligatorios_faltantes
cuentas = {"proveedores": "210201 - PROVEEDORES - ME", "banco": "110301 - BANCO X - ME"}
aplicar_cuentas_enlace("Mi Empresa", cuentas, confirmar=0)   # valida sin escribir
aplicar_cuentas_enlace("Mi Empresa", cuentas, confirmar=1)   # guarda todo o nada
```

Pruebas:

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_cuentas_enlace
cd ~/frappe-kf/kf-bench
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_cuentas_enlace_integracion
```

## KF-08.7 · Crear la cuenta «IVA crédito fiscal» si falta

Algunos catálogos no traen la cuenta **IVA crédito fiscal** (por ejemplo, solo tienen «Impuestos por recuperar» como cuenta de detalle, que no es el crédito fiscal). El método `kontaflow_sv.api.crear_cuenta_iva_credito` (POST; rol **Accounts Manager** y permiso de escritura sobre la empresa) la crea de una de las dos formas válidas (ver el [glosario](glosario-es-SV.md)):
- `forma="mayor"`: bajo el grupo del activo corriente, con el primer código libre entre `1106` y `1107`, con la longitud de las hermanas. Un código se considera ocupado también si existe con ceros de relleno (`1106` = `110600`).
- `forma="subcuenta"`: dentro de un grupo «Pagos anticipados» o «Impuestos por recuperar», con el siguiente código libre **dentro del rango de ese grupo**. `madre` es obligatoria y debe ser una de las opciones. Si esas cuentas existen solo como detalle, no se ofrecen ni se convierten en grupo.

Con `confirmar=0` devuelve las opciones y los avisos sin escribir; nunca elige sola si hay varias. Con `confirmar=1` crea la cuenta (detalle, Activo, tipo `Tax`) y, con `asignar=1` (por defecto), la asigna a `kf_cuenta_iva_credito` pasando por la validación de KF-08.6; si algo falla, no queda nada creado. Si la cuenta ya existe, no crea otra e informa la asignada.

```python
# bench --site kf.localhost console
from kontaflow_sv.api import crear_cuenta_iva_credito
crear_cuenta_iva_credito("Mi Empresa", forma="mayor", confirmar=0)          # opciones y avisos
crear_cuenta_iva_credito("Mi Empresa", forma="mayor", confirmar=1)          # crea y asigna
```

Pruebas:

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_crear_cuenta_iva
cd ~/frappe-kf/kf-bench
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_crear_cuenta_iva_integracion
```

## KF-08.4 · Plantillas de impuestos SV por empresa

Después de asignar las cuentas de enlace de la empresa (KF-08.6), `instalar_impuestos_sv` crea las categorías de impuesto globales y las plantillas de artículo, compra y venta de esa empresa. Cada fila toma su cuenta de un papel de KF-08.6; si falta un papel, la plantilla se omite e informa del campo de `Company` que falta. Solo `Accounts Manager` con permiso de escritura en la empresa.

```bash
cd ~/frappe-kf/kf-bench
bench --site kf.localhost execute kontaflow_sv.configuracion.impuestos_sv.instalar_impuestos_sv --kwargs "{'company': '<Empresa>', 'confirmar': 0}"   # vista previa
bench --site kf.localhost execute kontaflow_sv.configuracion.impuestos_sv.instalar_impuestos_sv --kwargs "{'company': '<Empresa>', 'confirmar': 1}"   # aplicar
```

Las plantillas de KontaFlow llevan la marca oculta `kf_plantilla_kontaflow`. Repetir la instalación actualiza solo las plantillas marcadas y activas, y nunca toca las ajenas ni las deshabilitadas. En venta, la retención del 1 % es una fila `On Net Total` con tasa `-1` sobre la cuenta del papel `iva_retenido`.

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_impuestos_sv
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_impuestos_sv_integracion
```

## KF-08.5a · Configuración SV del sitio, sin pasar por el asistente

Los sitios de KontaFlow no pasan por el asistente de ERPNext. `configurar_sitio_sv` aplica de forma idempotente la configuración base del sitio y marca el asistente como completado (Desk deja de redirigir a `setup-wizard`):

- **Sitio:** El Salvador, idioma `es-SV` (o `es` si aún no existe), `America/El_Salvador`, fecha `dd-mm-yyyy`, USD con 2 decimales y **redondeo comercial**.
- **Totales:** total redondeado desactivado e IVA sin redondeo por fila (regla del auditor: una partida descuadrada se rechaza, no se cuadra sola).
- **Datos base de ERPNext:** grupos, territorios y unidades de medida. Quedan con sus nombres en inglés («All Item Groups»), porque ERPNext no los traduce al crearlos.
- **Listas y modos de pago:** listas de precios `Standard Buying` y `Standard Selling` en USD, y modos de pago `Banco` y `Caja chica`, todavía sin cuentas (las asigna el alta de cada empresa).
- **Años fiscales:** de enero a diciembre, desde el año anterior al actual, sin empresas asignadas, así que valen para todas. Los siguientes los crea ERPNext a diario (`auto_create_fiscal_year`).
- **Zona horaria de los usuarios:** pasa a `America/El_Salvador` en los que tenían la de instalación (`Asia/Kolkata`) o ninguna.

No se ejecuta en `after_install` ni en `after_migrate`, para no pisar ajustes manuales. Solo `System Manager` o `Administrator`:

```bash
cd ~/frappe-kf/kf-bench
bench --site <sitio> execute kontaflow_sv.configuracion.sitio_sv.configurar_sitio_sv --kwargs "{'confirmar': 0}"   # vista previa, no escribe
bench --site <sitio> execute kontaflow_sv.configuracion.sitio_sv.configurar_sitio_sv --kwargs "{'confirmar': 1}"   # aplicar
bench --site <sitio> execute kontaflow_sv.configuracion.sitio_sv.configurar_sitio_sv --kwargs "{'confirmar': 1, 'anio_inicial': 2024}"
```

También por API: `POST /api/method/kontaflow_sv.api.configurar_sitio_sv`. Lo que ya existe y es distinto (una lista de precios en otra moneda, un modo de pago de otro tipo, un año fiscal traslapado o asignado a empresas) se omite con su motivo y no se cambia. Si algo falla, el savepoint revierte todo y el asistente no se marca. Una segunda ejecución devuelve `estado: "sin cambios"`. `kf.localhost` quedó configurado así el 2026-12-07.

```bash
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_sitio_sv
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_sitio_sv_integracion
```

## KF-08.5b · Alta de una empresa SV por API

El sitio debe estar configurado antes con `configurar_sitio_sv` (KF-08.5a). El alta se hace en este orden, y `estado_alta_empresa` dice en cada momento qué paso sigue y qué método de la API lo resuelve:

1. **Crear la empresa:** `crear_empresa_sv(datos, confirmar)`, solo `System Manager`.
   - `datos` lleva `company_name`, `abbr` (opcional), `tax_id`, los campos fiscales `kf_*` de KF-08.2 y `lleva_inventario` (0 por defecto).
   - Fija El Salvador, USD y el catálogo estándar de ERPNext, que el paso 2 reemplaza.
   - El inventario perpetuo queda desactivado salvo que `lleva_inventario = 1`.
   - Si `Global Defaults.default_company` está vacío, lo fija en la nueva empresa.
2. **Importar el catálogo:** `importar_catalogo_cuentas` (KF-08.3). Al terminar con éxito fija la marca oculta `Company.kf_catalogo_importado_en`. Las empresas importadas antes de KF-08.5b, o creadas de otra forma (p. ej., la de `demo.localhost`), no la tienen, y el estado las verá con el catálogo pendiente.
3. **Cuentas de enlace:** `proponer_cuentas_enlace` y `aplicar_cuentas_enlace` (KF-08.6).
4. **IVA crédito fiscal:** `crear_cuenta_iva_credito` (KF-08.7), si el catálogo no la tiene.
5. **Cuentas operativas:** `aplicar_cuentas_operativas(company, cuenta_redondeo=None, confirmar)`, para `Accounts Manager` con escritura en la empresa.
   - **Cuenta de redondeo:** la indicada; si no hay, la actual si es válida; si tampoco, la del papel «Gastos por clasificar». «Redondeo» y «Gastos por clasificar» pueden compartir cuenta. La cuenta existe porque ERPNext la exige para guardar facturas, pero no debe recibir movimientos: una partida descuadrada se rechaza (KF-10).
   - **Centro de costo de redondeo:** el actual o el principal de la empresa.
   - **Modos de pago:** `Banco` y `Caja chica` quedan enlazados a los papeles `banco` y `caja_chica`. Se eliminan las filas de esta empresa que apunten a cuentas que ya no existen, en cualquier modo de pago.
6. **Impuestos:** `instalar_impuestos_sv` (KF-08.4). Las plantillas omitidas por papeles opcionales salen como advertencias y no impiden completar el alta.
7. **Año fiscal:** lo crea `configurar_sitio_sv`. El paso comprueba que haya uno vigente para la empresa.

```bash
cd ~/frappe-kf/kf-bench
bench --site kf.localhost execute kontaflow_sv.configuracion.alta_empresa.estado_alta_empresa --kwargs "{'company': '<Empresa>'}"
~/frappe-kf/kf-bench/env/bin/python -m unittest -v kontaflow_sv.tests.test_alta_empresa
bench --site kf.localhost run-tests --app kontaflow_sv --module kontaflow_sv.tests.test_alta_empresa_integracion
```

La prueba de integración recorre el alta completa de una empresa ficticia hasta `completa = True`. Al final guarda en borrador, sin enviarla, una factura de compra de 100,00 con `Compras gravadas SV`, con total 113,00.

## KF-08.5c · Página «Alta de empresa SV» en Desk

El alta de KF-08.5b se hace sin consola desde la página **Alta de empresa SV** (`/app/alta-empresa-sv`). La pueden abrir `System Manager` y `Accounts Manager`. Hace falta haber ejecutado antes `bench migrate`, que instala la página.

- **Cabecera:**
  - el selector **Empresa**;
  - **Nueva empresa**, solo para `System Manager`;
  - **Actualizar**.
  - La empresa elegida queda en la dirección (`?company=...`).
- **Columna izquierda:** los 7 pasos con su estado (verde si está hecho, naranja si está pendiente, gris si está bloqueado) y el avance. Un paso bloqueado no se abre; uno hecho sí, para revisarlo o volver a aplicarlo.
- **Panel derecho:** el paso elegido. Cada paso tiene **Vista previa**, que no escribe, y **Aplicar**, **Importar** o **Crear**, que piden confirmación. Los errores del servidor se muestran tal cual.

Pasos:
1. **Empresa:** «Nueva empresa» abre un diálogo con el nombre, la abreviatura, el NIT/DUI, los datos fiscales SV y «Lleva inventario». Con una empresa elegida, el panel muestra sus datos y un enlace a su formulario.
2. **Catálogo:**
   - Se sube el Excel como archivo privado.
   - La vista previa muestra un selector por clase del archivo: Activo, Pasivo, Capital, Gastos, Ingresos o Excluir. Las clases 1 a 5 traen su tipo por defecto; una clase sin tipo (p. ej. la 6) hay que asignarla o excluirla.
   - «Importar» reemplaza el catálogo de la empresa.
3. **Cuentas de enlace:** una tabla con todos los papeles, con los obligatorios marcados con `*`. Cada cuenta se elige con un buscador filtrado por empresa, cuentas de detalle y tipo raíz. Si el papel aún no tiene cuenta, se precarga la propuesta automática, marcada como «propuesto».
4. **IVA crédito:** «Usar una cuenta existente» lleva al paso 3. «Crear la cuenta» la crea como mayor (1106/1107) o como subcuenta de una cuenta de grupo, y la asigna.
5. **Cuentas operativas:** la cuenta de redondeo es opcional; vacía, se usa la actual o «Gastos por clasificar». La vista previa muestra también el centro de costo, `Banco`, `Caja chica` y las filas colgantes que se eliminarán.
6. **Impuestos:** la vista previa lista las plantillas que se crean, se actualizan, quedan igual o se omiten, con su motivo.
7. **Año fiscal:** solo informa. Si está pendiente, el administrador debe ejecutar `configurar_sitio_sv`.

Mientras el alta no esté completa, el formulario de la empresa muestra arriba el aviso **«Alta SV: N de 7 pasos · Continuar»**, que abre la página con la empresa ya elegida.

Para probar la página en local, `bench serve --port 8000` basta. Los errores de `socket.io` en la consola del navegador son normales, porque ese servidor no levanta socket.io. Para dar de alta varias empresas seguidas hace falta además un worker o vaciar la cola del sitio: cada alta con catálogo encola unos 200 trabajos (ver «Cola de trabajos en segundo plano (worker)» en «Arranque diario»).
