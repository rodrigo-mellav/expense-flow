# ExpenseFlow

**Una aplicación web responsiva para seguimiento de gastos personales, presupuestos y metas de ahorro.**

ExpenseFlow es una herramienta de gestión financiera basada en Django diseñada para ayudar a los usuarios a registrar sus gastos, establecer y monitorear presupuestos, y mantener metas de ahorro. La aplicación presenta un panel intuitivo, análisis completos con gráficos y un diseño responsivo que funciona perfectamente en dispositivos de escritorio y móviles.

## Características

- **Seguimiento de Gastos**: Registra y categoriza gastos con descripciones detalladas; al crear uno, la fecha se precarga con la fecha local de Django y sigue siendo editable
- **Panel Financiero**: Resume gastos, presupuesto, metas y movimientos próximos; incluye una proyección de cierre que compara el mes actual con el anterior hasta el mismo día
- **Gastos Recientes por Categoría**: Agrupa los últimos movimientos por tipo y muestra cantidad y subtotal del grupo
- **Carruseles del Panel**: Metas de ahorro, próximos gastos y gastos automáticos muestran un elemento a la vez; las flechas aparecen cuando hay varios
- **Sugerencias de Categoría**: Recomienda categorías con un modelo scikit-learn por usuario y reglas en español como respaldo; respeta la selección manual
- **Gastos Recurrentes**: Genera ocurrencias faltantes de forma idempotente y sugiere recurrencia mensual para suscripciones y servicios básicos
- **Gestión de Recurrencias**: Permite omitir una ocurrencia o cancelar desde el mes seleccionado, conservando el historial y ofreciendo una opción breve para deshacer
- **Gestión de Presupuesto**: Establece presupuestos mensuales y monitorea el progreso de gastos contra tus objetivos
- **Metas de Ahorro**: Crea y rastrea objetivos de ahorro personalizados con visualización de progreso
- **Organización por Categorías**: La vista de gastos agrupa los movimientos en carpetas desplegables; las categorías coincidentes se expanden al buscar o filtrar
- **Gráficos y Visualizaciones**: Incluye distribución por categoría, evolución de los últimos 12 meses y ritmo acumulado diario frente al ritmo lineal del presupuesto
- **Reportes**: Filtra gastos y descárgalos en PDF o XLSX
- **Autenticación de Usuarios**: Sistema seguro de registro e inicio de sesión
- **Diseño Responsivo**: Interfaz bento adaptable a móviles y escritorio, con un encabezado hero compartido en el Panel y las vistas secundarias
- **Tema Oscuro/Claro**: Cambia entre modos oscuro y claro para una visualización cómoda
- **Persistencia de Datos**: SQLite3 para almacenamiento local

## Stack Tecnológico

- **Backend**: Django 5.1.1
- **Base de Datos**: SQLite3
- **Frontend**: HTML5, CSS3, JavaScript
- **Estilos**: Bootstrap 5, CSS personalizado
- **Iconos**: Material Design Icons (MDI)
- **Gráficos**: Chart.js
- **Clasificación**: scikit-learn y joblib
- **Exportaciones**: ReportLab (PDF) y openpyxl (XLSX)
- **Lenguaje**: Python 3

## Instalación

### Requisitos Previos

- Python 3.10 o superior
- pip (gestor de paquetes de Python)
- git

### Instrucciones de Configuración

1. **Clonar el repositorio**
   ```bash
   git clone https://github.com/rodrigo-mellav/expense-flow.git
   cd expense-flow
   ```

2. **Crear el entorno virtual e instalar dependencias**

   PowerShell en Windows:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. **Preparar la base de datos**
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   ```

   `db.sqlite3` no se versiona por privacidad y para mantener limpio el repositorio. Cada entorno genera su propia base de datos local al ejecutar las migraciones.

4. **Crear el acceso e iniciar el servidor**
   ```powershell
   .\.venv\Scripts\python.exe manage.py createsuperuser
   .\.venv\Scripts\python.exe manage.py runserver
   ```

   También puedes iniciar el servidor y registrarte desde la interfaz en `http://127.0.0.1:8000/register/`.

### Sugerencias automáticas de categoría

Las sugerencias combinan un modelo de scikit-learn entrenado con los gastos del usuario y reglas de palabras clave en español. Si hay pocos datos o baja confianza, se usan las reglas; las reglas explícitas de comida evitan que una predicción `Otro` clasifique artículos como pan, fideos o frutas como otros. Los artefactos se guardan por usuario en `.artifacts/category_models/`, excluido de Git. El formulario consulta al escribir y al salir del campo, sin reemplazar una selección manual.

Para ejecutar toda la suite en Windows:

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## Arquitectura

El proyecto conserva una separación ligera por responsabilidades:

1. `core/urls.py` dirige las solicitudes a las vistas de `core/views.py`.
2. Las vistas autentican la solicitud, consultan los modelos y preparan el contexto de las plantillas.
3. `core/services/` contiene cálculos y procesos reutilizables que no necesitan persistirse como modelos.
4. `core/templates/core/` presenta los datos; `core/static/core/assets/` contiene estilos y JavaScript.

Servicios destacados:

- `projection.py`: funciones puras con `Decimal` para proyección de fin de mes, comparación contra el mes anterior y corte de fechas en meses más cortos.
- `charts.py`: construye la serie diaria acumulada y el ritmo lineal esperado del presupuesto. La vista excluye gastos posteriores a la fecha local antes de generar la serie y la entrega al template mediante `json_script`; no requiere un endpoint ni una tabla adicional.
- `recurring.py`, `calendar.py`, `categorizer.py`, `reports.py` y `exporters.py`: concentran respectivamente la generación de recurrencias, los datos del calendario, la sugerencia de categoría y la preparación/exportación de reportes.
- `core/management/commands/seed_projection_history.py`: carga datos de ejemplo de forma idempotente para probar la proyección, aislados por usuario.

El encabezado compartido `ef-page-hero` y los carruseles del Panel se implementan en las plantillas y `redesign.css`. El JavaScript del Panel inicializa el mismo carrusel para metas y movimientos próximos; Chart.js dibuja los gráficos y actualiza sus colores al cambiar entre tema claro y oscuro.

## Uso

### Panel de Control
- Visualiza gasto total, presupuesto mensual, metas y movimientos próximos
- Consulta la proyección de fin de mes y la comparación con el mes anterior al mismo corte
- Revisa los últimos gastos agrupados por categoría, con cantidad y subtotal de los elementos mostrados
- Navega metas, próximos gastos y gastos automáticos con flechas cuando hay más de un elemento
- Acceso rápido a todas las características principales

### Gastos
- **Agregar Gasto**: Crea gastos con categoría, monto, fecha y descripción; la fecha inicial es la fecha local de Django
- **Ver Todo**: Examina los gastos en grupos desplegables por categoría, con subtotal y cantidad de movimientos
- **Filtrar**: Filtra por categoría, mes o busca por palabras clave
- Las carpetas que coinciden con una búsqueda o categoría seleccionada se expanden automáticamente; las filas adicionales se pueden desplegar dentro de cada categoría
- **Editar/Eliminar**: Modifica o elimina registros de gastos

### Calendario y recurrencias
- Las reglas recurrentes pueden ser diarias, semanales o mensuales; se sugieren recurrencias mensuales para suscripciones y servicios básicos.
- Las ocurrencias faltantes se generan de forma idempotente al consultar vistas que sincronizan recurrencias, como el panel, la lista, el calendario y las exportaciones.
- Editar una ocurrencia modifica solo el gasto de ese mes.
- **Quitar solo este mes** omite la ocurrencia seleccionada; **cancelar desde este mes** detiene las siguientes. Ambas acciones conservan el historial y se pueden deshacer durante 10 segundos.

### Presupuesto
- Establece tu límite de presupuesto mensual
- Realiza seguimiento del progreso de gastos contra tu presupuesto
- Indicador visual que muestra el porcentaje de utilización del presupuesto

### Metas de Ahorro
- Crea múltiples objetivos de ahorro con nombres y montos personalizados
- Establece fechas límite opcionales
- Agrega emojis personalizados a tus metas
- Monitorea el progreso hacia cada meta
- En el Panel se muestra una meta a la vez; usa las flechas para recorrer las demás

### Análisis
- **Por Categoría**: Gráfico circular que muestra la distribución de gastos entre categorías
- **Evolución mensual**: Gráfico de barras con los últimos 12 meses en orden cronológico
- **Ritmo acumulado vs. presupuesto mensual**: Compara el gasto acumulado día a día, hasta la fecha local, con el ritmo lineal necesario para alcanzar el presupuesto. Los gastos futuros no alteran la serie; si no hay presupuesto configurado, se muestra el acumulado sin la línea de referencia
- Descarga reportes filtrados en PDF o XLSX

### Tema
- Haz clic en el botón de alternancia de tema para cambiar entre modos oscuro y claro
- Tu preferencia se guarda automáticamente

### Datos de ejemplo para la proyección

El comando crea un presupuesto mensual de $550.000 solo si el usuario aún no tiene uno y carga gastos de ejemplo para septiembre, octubre y noviembre de 2026. Puedes ejecutarlo así:

```powershell
.\.venv\Scripts\python.exe manage.py seed_projection_history
.\.venv\Scripts\python.exe manage.py seed_projection_history --username otro_usuario
.\.venv\Scripts\python.exe manage.py seed_projection_history --username demo --reset
```

La opción `--username` usa `demo` por defecto. `--reset` elimina únicamente los gastos identificados como creados por este seed para el usuario seleccionado y luego los vuelve a generar; no borra sus otros movimientos ni reemplaza un presupuesto existente.

## Estructura del Proyecto

```text
expense-flow/
├── core/
│   ├── management/commands/   # Comandos de administración, incluido seed_projection_history
│   ├── migrations/            # Migraciones de la base de datos
│   ├── services/              # Proyección, gráficos, recurrencias, calendario y reportes
│   ├── static/core/assets/    # CSS, JavaScript, iconos e imágenes
│   ├── templates/core/        # Panel y vistas de la aplicación
│   ├── models.py              # Gastos, recurrencias, presupuesto y metas de ahorro
│   ├── views.py               # Vistas, endpoints y preparación de contexto
│   ├── forms.py               # Formularios
│   ├── tests.py               # Pruebas de servicios, vistas y comandos
│   └── urls.py                # Rutas de la aplicación
├── miweb/                     # Configuración del proyecto Django
├── manage.py                  # Script de gestión de Django
├── requirements.txt           # Dependencias del proyecto
└── README.md                  # Este archivo
```

## Modelos

### Gasto (Expense)
- Pertenece a un usuario e incluye título, monto, categoría fija, fecha y descripción opcional.
- Puede actuar como regla recurrente diaria, semanal o mensual; cada ocurrencia enlaza a su regla mediante `recurrence_parent`.

### Acción de Recurrencia (RecurrenceAction)
- Registra omisiones de una ocurrencia o cancelaciones desde una fecha efectiva, junto con un token de deshacer temporal.
- Las acciones ocultan ocurrencias de las vistas activas y reportes; no borran los movimientos históricos.

### Presupuesto (Budget)
- Presupuesto mensual asociado uno a uno con el usuario.

### Meta de Ahorro (SavingGoal)
- Asociada a un usuario, con título, monto objetivo, monto ahorrado, fecha límite opcional y emoji.

## Autenticación

- Registro de usuarios y autenticación por sesiones de Django.
- Las vistas de gastos, gráficos, reportes y sugerencias requieren iniciar sesión.

## Endpoints API

Endpoints JSON para gráficos, protegidos por autenticación:

- `GET /api/expenses-by-category/` - Totales por categoría para los gráficos.
- `GET /api/expenses-by-month/` - Totales mensuales de los últimos 12 meses.
- `POST /expenses/suggest-category/` - Recibe `title` y `description`; devuelve categoría, confianza, origen de la sugerencia y si conviene una recurrencia mensual.

Acciones autenticadas de recurrencia:

- `POST /expenses/<id>/recurrence-action/` - Omite una ocurrencia o cancela desde el mes seleccionado.
- `POST /expenses/recurrences/undo/` - Deshace una acción dentro de la ventana de 10 segundos.

Exportaciones autenticadas:

- `GET /reports/export/pdf/`
- `GET /reports/export/xlsx/`

## Contribución

Este es un proyecto personal de portafolio. Para mejoras o reportes de errores, siéntete libre de abrir un issue o enviar un pull request.

## Licencia

Este proyecto se proporciona tal cual para fines educativos y de portafolio.

## Autor

Creado como un proyecto personal de portafolio para demostrar capacidades de desarrollo web full-stack con Django, diseño responsivo y gestión de datos financieros.

## Mejoras Futuras


- Soporte multi-moneda
- Sincronización en la nube


---

**Nota**: El proyecto está configurado para desarrollo local con SQLite3. Antes de desplegarlo, configura correctamente los secretos, `DEBUG`, `ALLOWED_HOSTS` y la base de datos para producción.
