# ERP a medida para una distribuidora de productos ópticos

Sistema de gestión y análisis de datos desarrollado como Trabajo Final de la Maestría en Ciencia de Datos (Universidad de San Andrés). Reemplaza el trabajo manual en planillas por un sistema único que cubre compras, ventas, inventario, cuentas corrientes, pagos y reportes.

## Tecnologías

Python, Django 5.2, SQLite, Tailwind CSS, Chart.js y python-telegram-bot.

## Módulos

`users`, `core`, `materials`, `suppliers`, `customers`, `purchases`, `sales`, `inventory`, `accounting` y `reporting`. Además incluye un bot de Telegram (`telegram_bot.py`) para registrar pagos y consultar stock.

## Puesta en marcha

    python -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py runserver

El archivo `.env` con las variables de entorno (por ejemplo la `SECRET_KEY`) no se incluye en el repositorio.

## Auditoría del inventario

    python manage.py auditar_inventario

Comando de solo lectura que compara el stock almacenado con el recalculado a partir de los movimientos.
