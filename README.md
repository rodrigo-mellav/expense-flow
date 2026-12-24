# ExpenseFlow

**Una aplicación web responsiva para seguimiento de gastos personales, presupuestos y metas de ahorro.**

ExpenseFlow es una herramienta de gestión financiera basada en Django diseñada para ayudar a los usuarios a registrar sus gastos, establecer y monitorear presupuestos, y mantener metas de ahorro. La aplicación presenta un panel intuitivo, análisis completos con gráficos y un diseño responsivo que funciona perfectamente en dispositivos de escritorio y móviles.

## Características

- **Seguimiento de Gastos**: Registra y categoriza gastos con descripciones detalladas; al crear uno, la fecha se precarga con la fecha local de Django y sigue siendo editable
- **Análisis del Panel**: Visualiza resumen de gastos, tendencias mensuales y desglose por categorías de un vistazo
- **Sugerencias de Categoría**: Recomienda categorías con un modelo scikit-learn por usuario y reglas en español como respaldo; respeta la selección manual
- **Gastos Recurrentes**: Genera ocurrencias faltantes de forma idempotente y sugiere recurrencia mensual para suscripciones y servicios básicos
- **Gestión de Recurrencias**: Permite omitir una ocurrencia o cancelar desde el mes seleccionado, conservando el historial y ofreciendo una opción breve para deshacer
- **Gestión de Presupuesto**: Establece presupuestos mensuales y monitorea el progreso de gastos contra tus objetivos
- **Metas de Ahorro**: Crea y rastrea objetivos de ahorro personalizados con visualización de progreso
- **Organización por Categorías**: Organiza gastos en categorías predefinidas (Alimentación, Transporte, Entretenimiento, Juegos, Suscripciones, Educación, Otros)
- **Gráficos y Visualizaciones**: Gráficos interactivos que muestran distribución de gastos y tendencias históricas
- **Reportes**: Filtra gastos y descárgalos en PDF o XLSX
- **Autenticación de Usuarios**: Sistema seguro de registro e inicio de sesión
- **Diseño Responsivo**: Funciona perfectamente en dispositivos de escritorio, tablet y móviles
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

2. **Crear el entorno virtual, instalar dependencias y preparar la base de datos**

   PowerShell en Windows:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install --upgrade pip
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe manage.py migrate
   ```

   macOS/Linux:
   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install --upgrade pip
   .venv/bin/python -m pip install -r requirements.txt
   .venv/bin/python manage.py migrate
   ```

3. **Iniciar el servidor de desarrollo**

   PowerShell:
   ```powershell
   .\.venv\Scripts\python.exe manage.py runserver
   ```

   macOS/Linux:
   ```bash
   .venv/bin/python manage.py runserver
   ```

4. Abre `http://127.0.0.1:8000/` y crea una cuenta desde la aplicación. Para acceder al admin, crea una cuenta con `createsuperuser`.

### Sugerencias automáticas de categoría

Las sugerencias combinan un modelo de scikit-learn entrenado con los gastos del usuario y reglas de palabras clave en español. Si hay pocos datos o baja confianza, se usan las reglas; las reglas explícitas de comida evitan que una predicción `Otro` clasifique artículos como pan, fideos o frutas como otros. Los artefactos se guardan por usuario en `.artifacts/category_models/`, excluido de Git. El formulario consulta al escribir y al salir del campo, sin reemplazar una selección manual.

Para ejecutar toda la suite en Windows:

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## Uso

### Panel de Control
- Visualiza tu gasto total, gastos mensuales y metas de ahorro activas
- Ve transacciones recientes y estado del presupuesto
- Acceso rápido a todas las características principales

### Gastos
- **Agregar Gasto**: Crea gastos con categoría, monto, fecha y descripción; la fecha inicial es la fecha local de Django
- **Ver Todo**: Examina todos los gastos con opciones de filtrado
- **Filtrar**: Filtra por categoría, mes o busca por palabras clave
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

### Análisis
- **Por Categoría**: Gráfico circular que muestra la distribución de gastos entre categorías
- **Tendencias Mensuales**: Gráfico de barras que muestra patrones de gasto en los últimos 12 meses
- Descarga reportes filtrados en PDF o XLSX

### Tema
- Haz clic en el botón de alternancia de tema para cambiar entre modos oscuro y claro
- Tu preferencia se guarda automáticamente

## Estructura del Proyecto

```
expense-flow/
├── core/                      # Aplicación principal de Django
│   ├── models.py              # Gastos, recurrencias, presupuesto y metas de ahorro
│   ├── views.py               # Vistas, endpoints y exportaciones
│   ├── forms.py               # Formularios de gastos, reportes, presupuesto y metas
│   ├── urls.py                # Rutas de la aplicación
│   ├── migrations/            # Migraciones de la base de datos
│   ├── services/              # Categorización, recurrencias, calendario y reportes
│   ├── templates/             # Plantillas HTML
│   └── static/core/assets/    # CSS, JavaScript, iconos e imágenes
├── miweb/                     # Configuración del proyecto Django
│   ├── settings.py           # Configuración del proyecto
│   ├── urls.py               # Configuración principal de URLs
│   ├── wsgi.py               # Configuración WSGI
│   └── asgi.py               # Configuración ASGI
├── manage.py                 # Script de gestión de Django
├── requirements.txt          # Dependencias del proyecto
└── README.md                 # Este archivo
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
