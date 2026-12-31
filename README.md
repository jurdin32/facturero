# Facturero

Facturación electrónica del SRI para el Ecuador, con contabilidad, caja, inventario,
tienda en línea y reportes. Cada comprobante se firma, se envía y se consulta al
Servicio de Rentas Internas; lo que el SRI devuelve se enseña tal cual, con su motivo,
en la ficha del comprobante.

El funcionamiento completo, por procesos y con diagramas, está en
[`static/docs/sistema.html`](static/docs/sistema.html); la contabilidad, pieza por pieza, en
[`static/docs/contabilidad.html`](static/docs/contabilidad.html).

Está hecho con **Django 6** y se apoya en dos paquetes de la casa:

| Paquete | Para qué |
|---|---|
| [`factec`](https://github.com/jurdin32/factec) | Firma XAdES, envío y autorización en el SRI, modelos de los comprobantes, RIDE. |
| [`personalize_options`](https://github.com/jurdin32/personalize_options) | Roles y permisos de lectura/escritura por opción, con sus propias tablas. |
| [`conta_ec`](https://github.com/jurdin32/conta_ec) | Contabilidad: plan de cuentas, asientos, libros, estados financieros, compras, anexos del SRI (ATS y RDEP), con sus tablas y sus ajustes. |

## Qué trae

- **Facturar**: la hoja de factura, con el catálogo de productos, el cliente traído del
  catasto del SRI y el cálculo de IVA, descuentos y totales.
- **Los demás comprobantes**: notas de crédito y de débito, liquidaciones de compra,
  guías de remisión y comprobantes de retención (los códigos de retención salen del
  catálogo del SRI que se carga en la base).
- **Catálogo e inventario**: clientes, productos y servicios, conductores, vehículos,
  existencias y kardex. Los productos se crean o editan en un modal con el asistente
  de tres pasos y también se pueden cargar en lote desde una plantilla Excel con
  columnas obligatorias en rojo.
- **Tienda en línea**: el catálogo público en la raíz del dominio —lo privado vive
  detrás de `/panel_usuario/`— con buscador, ofertas,
  listados con filtros, lo más vendido y una ficha por producto —galería, precio con
  IVA, características, opiniones con estrellas y «Comprar ahora»—, carrito en la
  sesión y pedidos sin crear cuenta, con **seguimiento por número y correo**. Desde la
  ficha se le **pregunta al vendedor** y se deja la **reseña**; las respuestas y las
  opiniones se moderan antes de publicarse, en sus apartados del menú. La **descripción
  larga** se escribe con RichTextEditor —títulos, negritas, listas, tablas y enlaces—.
  Las categorías se crean desde la
  aplicación y los pedidos se revisan y se pasan a factura desde «Pedidos de la
  tienda». El **carrito** cambia las cantidades y los totales en el acto, sin botón de
  actualizar. La cabecera lleva el **logo de la empresa** —el que se sube en la
  configuración del SRI—, no el de la aplicación. Se publica desde la pantalla del
  producto, sin darlo de alta dos veces; lo que no se publica se sigue facturando
  igual.
- **Caja del turno**: apertura, ingresos y egresos, cierre con **desglose de billetes y
  monedas** y **acta de cierre en PDF**. Sin caja abierta no se factura.
- **Supervisión de la caja** (aparte, con su propio permiso): revisión de los cuadres
  cerrados —**aprobar** o **dejar observado**, con quién y cuándo— y **vales de caja**
  para cobrar los faltantes.
- **Contabilidad**: plan de cuentas, asientos, libro diario y mayor, balance de
  comprobación, estado de resultados, estado de situación financiera, flujos y
  patrimonio, y los anexos del SRI (ATS, REOC y RDEP). Está explicada pieza por
  pieza, con diagramas, en [`static/docs/contabilidad.html`](static/docs/contabilidad.html).
- **Reportes y estadísticas**: 17 reportes de ventas, comprobantes, compras,
  contabilidad e inventario, con búsqueda en el índice, filtros de categoría y de período
  (día, semana, mes, trimestre, año, rango y todo el historial), atajos de período,
  reportes relacionados y salidas en **pantalla, PDF y Excel**, siempre con el logo del
  emisor o, si no hay, el de Factiz. Incluye ventas por usuario. El período inicial, el
  resumen y el gráfico se configuran en los ajustes.
- **Multitienda**: cada tienda tiene su dirección en el dominio
  (`dominio.com/compuventas`), su catálogo y sus pedidos, su usuario **administrador**
  y su porcentaje de ganancia. El administrador de la tienda crea y corrige sus propios
  usuarios desde «Mi tienda → Usuarios», sin tocar cuentas de otras tiendas.
- **Control monetario**: un panel para el dueño de la plataforma con todos los
  movimientos de dinero, las ventas de cada tienda y la **ganancia por venta
  concretada**. El porcentaje se fija por tienda o de forma general y queda guardado en
  cada venta el porcentaje vigente; los pedidos confirmados y las facturas autorizadas
  generan su movimiento una sola vez.
- **Reputación de la tienda**: se calcula con las reseñas aprobadas de sus productos
  (promedio, distribución por estrellas, puntaje de 0 a 100 y nivel). Se enseña en la
  vitrina pública cuando hay el mínimo de reseñas configurado y en el panel de cada
  tienda.
- **Interfaz parametrizada**: color de marca, color del lateral, redondeo, ancho,
  densidad y nombre de la aplicación se cambian desde «Ajustes de la aplicación» y se
  aplican con variables CSS, sin tocar código ni reiniciar. Cada tienda puede tener
  además su color de acento en la vitrina.
- **Manual del sistema** dentro de la aplicación, con las capturas de cada pantalla.
- **Usuarios, roles y permisos**: se crean desde la aplicación (no hace falta el admin),
  con permisos agrupados por **categorías**; los botones que escriben se esconden a quien
  solo puede leer.
## Puesta en marcha

Hace falta **Python 3.12 o superior** y una base de datos (viene con SQLite).

```bash
git clone https://github.com/jurdin32/facturero.git
cd facturero
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Los tres paquetes de la casa, desde sus repositorios:
pip install "factec @ git+https://github.com/jurdin32/factec.git@v1.13.1" \
            "personalize_options @ git+https://github.com/jurdin32/personalize_options.git@v1.2.3" \
            "conta_ec @ git+https://github.com/jurdin32/conta_ec.git@1a7eba0"

python manage.py migrate
python manage.py cargar_codigos_retencion     # el catálogo de retenciones del SRI
python manage.py createsuperuser
python manage.py runserver   # sirve HTTP y WebSocket (Daphne) para el chat en tiempo real
```

Después, en la aplicación:

1. **Configuración del SRI**: el asistente de cuatro pasos (emisor, ambiente y
   secuenciales, certificado `.p12` y comprobación).
2. **Roles y permisos**: cree los roles que hagan falta y márqueles sus opciones.
3. **Usuarios y sus roles**: dé de alta a la gente y asígnele su rol.
4. **Caja del turno**: abra la caja antes de la primera factura.

## Configuración: la base, no `settings.py`

`settings.py` sólo lleva lo que es de Django (aplicaciones, middleware, plantillas,
base de datos, estáticos, zona horaria). Lo que se puede cambiar sin tocar código
—el modo de los permisos, el bloqueo de la pantalla, el ambiente del SRI, si se
descuenta el inventario, si se contabiliza al autorizar— vive en la tabla de
**ajustes**:

- cada paquete y cada aplicación **declara** los suyos en su `AppConfig.ready()`
  (`personalize_options.ajustes`);
- al terminar `migrate` la señal `post_migrate` los **siembra** con su valor de
  serie, sin pisar lo que ya esté puesto: basta con añadir el paquete a
  `INSTALLED_APPS` y migrar;
- cada paquete se lleva **su propia tabla** de ajustes (`sri_fe_ajustedelsri`,
  `conta_ec_ajustedelacontabilidad`) y su entrada en el admin; los paquetes no
  dependen unos de otros para guardar su configuración;
- de la declaración viene todo menos el **valor**: la clave, el tipo, el grupo y
  para qué sirve se refrescan al migrar, así que no se escriben a mano;
- se cambian desde el **admin** (Seguridad → Ajustes, Facturación electrónica →
  Ajustes del SRI, Contabilidad → Ajustes de la contabilidad) y valen al momento,
  sin reiniciar.

```python
# inventario/apps.py
def ready(self):
    from personalize_options.ajustes import AjusteDeSerie, registrar
    registrar(AjusteDeSerie("inventario_descontar_al_facturar", "si", tipo="booleano"))
```

```python
# en cualquier parte del código
from personalize_options import ajustes
ajustes.booleano("inventario_descontar_al_facturar")   # lee de la base
```

No hay archivos `.env` ni variables de entorno: el mismo código y la misma base
sirven en local y en el servidor. La clave que cifra la contraseña del certificado
es un ajuste de sólo lectura (`sri_clave_cifrado`), que se guarda pero no se enseña
ni se edita.

## Multitienda y control monetario

Cada tienda vive en `dominio.com/<dirección>/` (por ejemplo, `dominio.com/compuventas/`)
y la tienda principal sigue saliendo en la raíz. Se crean desde
**Sistema → Control monetario → Tiendas**, con su usuario administrador y su porcentaje
de ganancia:

- el superadministrador genera en **Control monetario → Tiendas → Enlaces de registro**
  un enlace único y exclusivo con el **RUC** del vendedor; al abrirlo, el vendedor
  registra su tienda y crea su primer usuario, que queda como **administrador de su
  tienda** (no como superusuario) con control de la aplicación salvo el monitoreo de la
  plataforma, la creación de tiendas y la seguridad global;
- el administrador de la tienda entra por **Mi tienda**, configura su vitrina y crea
  sus usuarios en «Usuarios de mi tienda»; las cuentas quedan vinculadas únicamente a
  esa tienda y un RUC solo puede tener una tienda;
- **Control monetario** es exclusivo del superadministrador: muestra ventas, egresos,
  ganancia por tienda y el histórico de movimientos, y permite cargar ingresos, egresos
  y ajustes manuales;
- la ganancia se calcula al registrar cada venta con el porcentaje de la tienda o, si
  no tiene uno propio, con el porcentaje general editable desde el mismo panel;
- la reputación de cada tienda sale de sus reseñas aprobadas y se controla con los
  ajustes `reputacion_mostrar_en_vitrina` y `reputacion_minimo_resenas`.

## Permisos

Los roles viven en la base y se administran desde la aplicación. El modo se cambia
en el ajuste `modo`: «abierto» deja pasar a quien no tenga rol —para montar la
seguridad— y «cerrado» sólo permite lo que los roles digan (es como viene esta
instalación). `superusuarios_todo` decide si los superusuarios pueden todo sin rol.

En las plantillas, los controles de escritura se esconden así:

```django
{% load personalize_options %}
{% puede_escribir "clientes" as puede_escribir %}
{% if puede_escribir %}<a class="button primary" href="…">Nuevo cliente</a>{% endif %}
```

## Pruebas

```bash
python manage.py test
```

Son **522 pruebas**: los comprobantes de punta a punta, la caja y su acta, la
supervisión de los cuadres y los vales, la contabilidad del paquete `conta_ec`,
los reportes en sus tres salidas, los períodos, los permisos y el menú, la tienda
con sus pedidos, preguntas, reseñas y el texto enriquecido.

Todos los **PDF** —los reportes, el acta de cierre y los vales— salen de
**plantillas HTML** y de la hoja de estilo de imprenta `static/css/papel.css`,
convertidas con WeasyPrint (`facturero/papel.py`). Así lo impreso y lo que se ve
en pantalla se escribe una sola vez.

## En producción

- `deploy/systemd/` trae los servicios del worker, el reloj de Celery y Flower. Los
  tres arrancan con `DJANGO_SETTINGS_MODULE=facturero.settings_prod`, el mismo que la
  web: si apuntaran a `facturero.settings` (el de desarrollo) el worker firmaría
  contra otra base, la de SQLite. Los secretos del SRI viven en la tabla de ajustes
  (se cambian desde el admin, cifrados los que lo son), no en un archivo de entorno.
- `facturero.settings_prod` **no está en el repositorio**: vive en el servidor, con
  `DEBUG=False`, su `SECRET_KEY`, `ALLOWED_HOSTS`, los orígenes de confianza, las
  cookies seguras y PostgreSQL. Hay una copia en `~/respaldos/` de la máquina.
- La web se sirve con **Apache y mod_wsgi** sobre el entorno virtual del proyecto:
  un `wsgi.py` pequeño, fuera del repositorio, apunta a `facturero.settings_prod`, y
  Apache sirve `/static/` (lo que deja `collectstatic`) y `/media/`. Con PostgreSQL
  hace falta el driver `psycopg`, que viene en `requirements.txt`.
- WeasyPrint necesita las bibliotecas **Pango** del sistema: en macOS
  `brew install pango`, en Debian/Ubuntu `apt install libpango-1.0-0 libpangoft2-1.0-0`.
- El certificado del emisor y la contraseña se guardan cifrados en la base; el archivo
  `.p12`, la base y la carpeta `media/` **no van al repositorio** (están en `.gitignore`).
- Los estáticos se sirven con `collectstatic`; en desarrollo los sirve Django.

## Lo que el sistema no hace

La tienda no cobra en línea: deja el pedido y la forma de pago se acuerda con el
cliente. Tampoco emite la factura sola: la arma desde el pedido y la emisión se revisa
y se confirma en la pantalla de facturar.

No inventa datos fiscales: los códigos de retención, las tarifas de IVA y los
documentos son los que publica el SRI. Si el SRI devuelve un error, el sistema lo
muestra con su identificador y su texto para que se corrija; no lo disimula.
