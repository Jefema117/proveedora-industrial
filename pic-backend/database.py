

import sqlite3
from pathlib import Path

# La base de datos se guarda dentro de pic-backend.
DATABASE_PATH = Path(__file__).resolve().parent / "cotizaciones.db"


def obtener_conexion():
    """Abre una conexión con SQLite y activa las claves foráneas."""
    conexion = sqlite3.connect(DATABASE_PATH)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def inicializar_base_datos():
    """Crea las tablas de cotizaciones e inventario si no existen."""

    with obtener_conexion() as conexion:

        # ==========================================
        # COTIZACIONES EXISTENTES
        # ==========================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS solicitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                folio TEXT NOT NULL UNIQUE,
                fecha_solicitud TEXT NOT NULL,
                cliente TEXT NOT NULL,
                empresa TEXT NOT NULL DEFAULT '',
                correo TEXT NOT NULL,
                telefono TEXT NOT NULL,
                tipo_solicitud TEXT NOT NULL,
                requiere_calibracion INTEGER NOT NULL DEFAULT 0,
                observaciones TEXT NOT NULL DEFAULT '',
                estado TEXT NOT NULL DEFAULT 'Pendiente de revisión humana'
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS productos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                solicitud_id INTEGER NOT NULL,
                descripcion TEXT NOT NULL,
                cantidad REAL NOT NULL CHECK (cantidad > 0),
                unidad TEXT NOT NULL,
                FOREIGN KEY (solicitud_id)
                    REFERENCES solicitudes(id)
                    ON DELETE CASCADE
            )
        """)

        # ==========================================
        # INVENTARIO: CATÁLOGO DE PRODUCTOS
        # ==========================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS inventario_productos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL UNIQUE,
                codigo_barras TEXT UNIQUE,
                nombre TEXT NOT NULL,
                descripcion TEXT NOT NULL DEFAULT '',
                categoria TEXT NOT NULL DEFAULT '',
                marca TEXT NOT NULL DEFAULT '',
                unidad TEXT NOT NULL DEFAULT 'pieza',
                stock_minimo REAL NOT NULL DEFAULT 0
                    CHECK (stock_minimo >= 0),
                activo INTEGER NOT NULL DEFAULT 1
                    CHECK (activo IN (0, 1)),
                fecha_creacion TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime'))
            )
        """)

        # ==========================================
        # INVENTARIO: UBICACIONES
        # ==========================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS inventario_ubicaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE,
                descripcion TEXT NOT NULL DEFAULT '',
                activa INTEGER NOT NULL DEFAULT 1
                    CHECK (activa IN (0, 1))
            )
        """)

        # ==========================================
        # INVENTARIO: EXISTENCIAS POR UBICACIÓN
        # ==========================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS inventario_existencias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                producto_id INTEGER NOT NULL,
                ubicacion_id INTEGER NOT NULL,
                cantidad REAL NOT NULL DEFAULT 0
                    CHECK (cantidad >= 0),
                ultima_actualizacion TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime')),

                UNIQUE (producto_id, ubicacion_id),

                FOREIGN KEY (producto_id)
                    REFERENCES inventario_productos(id),

                FOREIGN KEY (ubicacion_id)
                    REFERENCES inventario_ubicaciones(id)
            )
        """)

        # ==========================================
        # INVENTARIO: HISTORIAL DE MOVIMIENTOS
        # ==========================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS inventario_movimientos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                folio TEXT NOT NULL UNIQUE,
                producto_id INTEGER NOT NULL,
                ubicacion_id INTEGER NOT NULL,
                tipo TEXT NOT NULL
                    CHECK (tipo IN ('ENTRADA', 'SALIDA', 'AJUSTE')),
                cantidad REAL NOT NULL
                    CHECK (cantidad > 0),
                fecha TEXT NOT NULL DEFAULT
                    (datetime('now', 'localtime')),
                responsable TEXT NOT NULL DEFAULT '',
                referencia TEXT NOT NULL DEFAULT '',
                observaciones TEXT NOT NULL DEFAULT '',

                FOREIGN KEY (producto_id)
                    REFERENCES inventario_productos(id),

                FOREIGN KEY (ubicacion_id)
                    REFERENCES inventario_ubicaciones(id)
            )
        """)

        # ==========================================
        # ÍNDICES PARA CONSULTAS MÁS EFICIENTES
        # ==========================================

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_inventario_mov_producto
            ON inventario_movimientos(producto_id, fecha)
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_inventario_mov_ubicacion
            ON inventario_movimientos(ubicacion_id, fecha)
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_inventario_producto_nombre
            ON inventario_productos(nombre)
        """)
