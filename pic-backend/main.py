

from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo
import sqlite3

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, EmailStr

from database import obtener_conexion, inicializar_base_datos


# =========================================================
# CONFIGURACIÓN DE LA APLICACIÓN
# =========================================================

app = FastAPI(
    title="Proveedora Industrial y Calderas",
    description=(
        "Sistema interno de cotizaciones e inventario. "
        "El inventario no está conectado a la página pública."
    ),
    version="1.1.0",
)

ZONA_HORARIA = ZoneInfo("America/Mexico_City")


def fecha_actual():
    return datetime.now(ZONA_HORARIA).isoformat()


def generar_folio(prefijo: str) -> str:
    ahora = datetime.now(ZONA_HORARIA)
    return f"{prefijo}-{ahora:%Y%m%d}-{uuid4().hex[:8].upper()}"


# =========================================================
# MODELOS DE COTIZACIONES EXISTENTES
# =========================================================

class Producto(BaseModel):
    descripcion: str = Field(min_length=1, max_length=500)
    cantidad: float = Field(gt=0)
    unidad: str = Field(min_length=1, max_length=100)


class SolicitudCotizacion(BaseModel):
    cliente: str = Field(min_length=1, max_length=150)
    empresa: str = Field(default="", max_length=200)
    correo: EmailStr
    telefono: str = Field(min_length=7, max_length=30)
    tipo_solicitud: str = Field(min_length=1, max_length=100)
    productos: list[Producto] = Field(min_length=1, max_length=100)
    requiere_calibracion: bool = False
    observaciones: str = Field(default="", max_length=3000)


# =========================================================
# MODELOS DEL INVENTARIO
# =========================================================

class NuevoProductoInventario(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    codigo_barras: str | None = Field(default=None, max_length=100)
    nombre: str = Field(min_length=1, max_length=200)
    descripcion: str = Field(default="", max_length=1000)
    categoria: str = Field(default="", max_length=100)
    marca: str = Field(default="", max_length=100)
    unidad: str = Field(default="pieza", min_length=1, max_length=50)
    stock_minimo: float = Field(default=0, ge=0)


class ActualizarProductoInventario(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    descripcion: str | None = Field(default=None, max_length=1000)
    categoria: str | None = Field(default=None, max_length=100)
    marca: str | None = Field(default=None, max_length=100)
    unidad: str | None = Field(default=None, min_length=1, max_length=50)
    stock_minimo: float | None = Field(default=None, ge=0)


class NuevaUbicacion(BaseModel):
    nombre: str = Field(min_length=1, max_length=150)
    descripcion: str = Field(default="", max_length=500)


class NuevoMovimientoInventario(BaseModel):
    producto_id: int = Field(gt=0)
    ubicacion_id: int = Field(gt=0)
    tipo: str
    cantidad: float = Field(gt=0)
    responsable: str = Field(default="", max_length=150)
    referencia: str = Field(default="", max_length=200)
    observaciones: str = Field(default="", max_length=1000)


# =========================================================
# INICIALIZACIÓN
# =========================================================

@app.on_event("startup")
def iniciar_aplicacion():
    inicializar_base_datos()


# =========================================================
# ESTADO DE LA APLICACIÓN
# =========================================================

@app.get("/")
def inicio():
    return {
        "mensaje": "Proveedora Industrial y Calderas",
        "estado": "Aplicación funcionando",
        "modulos": ["cotizaciones", "inventario"],
    }


@app.get("/salud")
def comprobar_salud():
    return {"estado": "correcto"}


# =========================================================
# COTIZACIONES: CREAR SOLICITUD
# =========================================================

@app.post("/solicitudes-cotizacion", status_code=201)
def crear_solicitud(solicitud: SolicitudCotizacion):
    fecha = fecha_actual()

    with obtener_conexion() as conexion:
        for _ in range(5):
            folio = generar_folio("PIC")

            existente = conexion.execute(
                "SELECT 1 FROM solicitudes WHERE folio = ?",
                (folio,),
            ).fetchone()

            if existente is None:
                break
        else:
            raise HTTPException(
                status_code=500,
                detail="No fue posible generar un folio único.",
            )

        cursor = conexion.execute(
            """
            INSERT INTO solicitudes (
                folio, fecha_solicitud, cliente, empresa, correo,
                telefono, tipo_solicitud, requiere_calibracion,
                observaciones, estado
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                folio,
                fecha,
                solicitud.cliente,
                solicitud.empresa,
                str(solicitud.correo),
                solicitud.telefono,
                solicitud.tipo_solicitud,
                int(solicitud.requiere_calibracion),
                solicitud.observaciones,
                "Pendiente de revisión humana",
            ),
        )

        solicitud_id = cursor.lastrowid

        for producto in solicitud.productos:
            conexion.execute(
                """
                INSERT INTO productos (
                    solicitud_id, descripcion, cantidad, unidad
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    solicitud_id,
                    producto.descripcion,
                    producto.cantidad,
                    producto.unidad,
                ),
            )

        conexion.commit()

    return {
        "mensaje": "Solicitud guardada correctamente",
        "folio": folio,
        "fecha_solicitud": fecha,
        "estado": "Pendiente de revisión humana",
        "solicitud": solicitud.model_dump(mode="json"),
    }


# =========================================================
# COTIZACIONES: CONSULTAR SOLICITUD
# =========================================================

@app.get("/solicitudes-cotizacion/{folio}")
def consultar_solicitud(folio: str):
    with obtener_conexion() as conexion:
        solicitud = conexion.execute(
            "SELECT * FROM solicitudes WHERE folio = ?",
            (folio,),
        ).fetchone()

        if solicitud is None:
            raise HTTPException(
                status_code=404,
                detail="No se encontró la solicitud.",
            )

        productos = conexion.execute(
            """
            SELECT descripcion, cantidad, unidad
            FROM productos
            WHERE solicitud_id = ?
            ORDER BY id
            """,
            (solicitud["id"],),
        ).fetchall()

    resultado = dict(solicitud)
    resultado["requiere_calibracion"] = bool(
        resultado["requiere_calibracion"]
    )
    resultado["productos"] = [dict(p) for p in productos]

    return resultado


# =========================================================
# INVENTARIO: REGISTRAR PRODUCTO
# =========================================================

@app.post("/inventario/productos", status_code=201)
def crear_producto_inventario(producto: NuevoProductoInventario):
    datos = producto.model_dump()

    datos["sku"] = datos["sku"].strip()
    datos["nombre"] = datos["nombre"].strip()

    if not datos["sku"] or not datos["nombre"]:
        raise HTTPException(
            status_code=422,
            detail="El SKU y el nombre son obligatorios.",
        )

    if datos["codigo_barras"] is not None:
        datos["codigo_barras"] = (
            datos["codigo_barras"].strip() or None
        )

    with obtener_conexion() as conexion:
        try:
            cursor = conexion.execute(
                """
                INSERT INTO inventario_productos (
                    sku, codigo_barras, nombre, descripcion,
                    categoria, marca, unidad, stock_minimo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datos["sku"],
                    datos["codigo_barras"],
                    datos["nombre"],
                    datos["descripcion"],
                    datos["categoria"],
                    datos["marca"],
                    datos["unidad"],
                    datos["stock_minimo"],
                ),
            )

            producto_id = cursor.lastrowid
            conexion.commit()

        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="El SKU o código de barras ya existe.",
            )

    return {
        "mensaje": "Producto registrado correctamente.",
        "id": producto_id,
        **datos,
    }


# =========================================================
# INVENTARIO: LISTAR PRODUCTOS Y STOCK TOTAL
# =========================================================

@app.get("/inventario/productos")
def listar_productos_inventario(
    buscar: str | None = None,
):
    with obtener_conexion() as conexion:
        consulta = """
            SELECT
                p.id, p.sku, p.codigo_barras, p.nombre,
                p.descripcion, p.categoria, p.marca, p.unidad,
                p.stock_minimo, p.fecha_creacion,
                COALESCE(SUM(e.cantidad), 0) AS stock_total
            FROM inventario_productos p
            LEFT JOIN inventario_existencias e
                ON e.producto_id = p.id
            WHERE p.activo = 1
        """

        parametros = []

        if buscar:
            termino = f"%{buscar.strip()}%"
            consulta += """
                AND (
                    p.nombre LIKE ?
                    OR p.sku LIKE ?
                    OR p.codigo_barras LIKE ?
                    OR p.categoria LIKE ?
                    OR p.marca LIKE ?
                )
            """
            parametros.extend([termino] * 5)

        consulta += " GROUP BY p.id ORDER BY p.nombre"

        filas = conexion.execute(
            consulta,
            parametros,
        ).fetchall()

    return [dict(fila) for fila in filas]


# =========================================================
# INVENTARIO: CONSULTAR UN PRODUCTO
# =========================================================

@app.get("/inventario/productos/{producto_id}")
def consultar_producto_inventario(producto_id: int):
    with obtener_conexion() as conexion:
        producto = conexion.execute(
            """
            SELECT *
            FROM inventario_productos
            WHERE id = ? AND activo = 1
            """,
            (producto_id,),
        ).fetchone()

        if producto is None:
            raise HTTPException(
                status_code=404,
                detail="Producto no encontrado.",
            )

        existencias = conexion.execute(
            """
            SELECT
                e.ubicacion_id,
                u.nombre AS ubicacion,
                e.cantidad,
                e.ultima_actualizacion
            FROM inventario_existencias e
            JOIN inventario_ubicaciones u
                ON u.id = e.ubicacion_id
            WHERE e.producto_id = ?
            ORDER BY u.nombre
            """,
            (producto_id,),
        ).fetchall()

    return {
        "producto": dict(producto),
        "existencias": [dict(e) for e in existencias],
    }


# =========================================================
# INVENTARIO: ACTUALIZAR DATOS DEL PRODUCTO
# =========================================================

@app.patch("/inventario/productos/{producto_id}")
def actualizar_producto_inventario(
    producto_id: int,
    cambios: ActualizarProductoInventario,
):
    datos = cambios.model_dump(exclude_unset=True)

    if not datos:
        raise HTTPException(
            status_code=400,
            detail="No se recibieron campos para actualizar.",
        )

    for campo, valor in datos.items():
        if isinstance(valor, str):
            datos[campo] = valor.strip()

            if campo in ("nombre", "unidad") and not datos[campo]:
                raise HTTPException(
                    status_code=422,
                    detail=f"El campo {campo} no puede quedar vacío.",
                )

    columnas_permitidas = {
        "nombre", "descripcion", "categoria",
        "marca", "unidad", "stock_minimo",
    }

    asignaciones = []
    parametros = []

    for campo, valor in datos.items():
        if campo not in columnas_permitidas:
            continue

        asignaciones.append(f"{campo} = ?")
        parametros.append(valor)

    parametros.append(producto_id)

    with obtener_conexion() as conexion:
        try:
            cursor = conexion.execute(
                f"""
                UPDATE inventario_productos
                SET {", ".join(asignaciones)}
                WHERE id = ? AND activo = 1
                """,
                parametros,
            )

            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=404,
                    detail="Producto no encontrado o inactivo.",
                )

            conexion.commit()

        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="No fue posible actualizar el producto.",
            )

    return {"mensaje": "Producto actualizado correctamente."}


# =========================================================
# INVENTARIO: DESACTIVAR PRODUCTO
# =========================================================

@app.delete("/inventario/productos/{producto_id}")
def desactivar_producto_inventario(producto_id: int):
    with obtener_conexion() as conexion:
        cursor = conexion.execute(
            """
            UPDATE inventario_productos
            SET activo = 0
            WHERE id = ? AND activo = 1
            """,
            (producto_id,),
        )

        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Producto no encontrado o ya inactivo.",
            )

        conexion.commit()

    return {
        "mensaje": "Producto desactivado. Su historial se conserva."
    }


# =========================================================
# INVENTARIO: CREAR UBICACIÓN
# =========================================================

@app.post("/inventario/ubicaciones", status_code=201)
def crear_ubicacion(ubicacion: NuevaUbicacion):
    nombre = ubicacion.nombre.strip()

    if not nombre:
        raise HTTPException(
            status_code=422,
            detail="El nombre de la ubicación es obligatorio.",
        )

    with obtener_conexion() as conexion:
        try:
            cursor = conexion.execute(
                """
                INSERT INTO inventario_ubicaciones (
                    nombre, descripcion
                )
                VALUES (?, ?)
                """,
                (nombre, ubicacion.descripcion.strip()),
            )

            ubicacion_id = cursor.lastrowid
            conexion.commit()

        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="Ya existe una ubicación con ese nombre.",
            )

    return {
        "mensaje": "Ubicación registrada correctamente.",
        "id": ubicacion_id,
        "nombre": nombre,
    }


# =========================================================
# INVENTARIO: LISTAR UBICACIONES
# =========================================================

@app.get("/inventario/ubicaciones")
def listar_ubicaciones():
    with obtener_conexion() as conexion:
        filas = conexion.execute(
            """
            SELECT id, nombre, descripcion
            FROM inventario_ubicaciones
            WHERE activa = 1
            ORDER BY nombre
            """
        ).fetchall()

    return [dict(fila) for fila in filas]


# =========================================================
# INVENTARIO: REGISTRAR MOVIMIENTOS
# =========================================================

@app.post("/inventario/movimientos", status_code=201)
def registrar_movimiento(
    movimiento: NuevoMovimientoInventario,
):
    tipo = movimiento.tipo.strip().upper()

    if tipo not in ("ENTRADA", "SALIDA", "AJUSTE"):
        raise HTTPException(
            status_code=422,
            detail="El tipo debe ser ENTRADA, SALIDA o AJUSTE.",
        )

    ahora = fecha_actual()
    folio = generar_folio("INV")

    with obtener_conexion() as conexion:
        # BEGIN IMMEDIATE evita que dos escrituras simultáneas
        # calculen el stock con el mismo valor anterior.
        conexion.execute("BEGIN IMMEDIATE")

        producto = conexion.execute(
            """
            SELECT id
            FROM inventario_productos
            WHERE id = ? AND activo = 1
            """,
            (movimiento.producto_id,),
        ).fetchone()

        ubicacion = conexion.execute(
            """
            SELECT id
            FROM inventario_ubicaciones
            WHERE id = ? AND activa = 1
            """,
            (movimiento.ubicacion_id,),
        ).fetchone()

        if producto is None or ubicacion is None:
            raise HTTPException(
                status_code=404,
                detail="Producto o ubicación inexistente o inactivo.",
            )

        existencia = conexion.execute(
            """
            SELECT cantidad
            FROM inventario_existencias
            WHERE producto_id = ? AND ubicacion_id = ?
            """,
            (movimiento.producto_id, movimiento.ubicacion_id),
        ).fetchone()

        stock_anterior = (
            existencia["cantidad"] if existencia else 0.0
        )

        if tipo == "ENTRADA":
            stock_nuevo = stock_anterior + movimiento.cantidad

        elif tipo == "SALIDA":
            if movimiento.cantidad > stock_anterior:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Stock insuficiente. "
                        f"Existencia actual: {stock_anterior}."
                    ),
                )

            stock_nuevo = stock_anterior - movimiento.cantidad

        else:
            # AJUSTE significa establecer el conteo físico actual.
            # La cantidad enviada es la nueva existencia absoluta.
            stock_nuevo = movimiento.cantidad

        conexion.execute(
            """
            INSERT INTO inventario_existencias (
                producto_id, ubicacion_id, cantidad,
                ultima_actualizacion
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(producto_id, ubicacion_id)
            DO UPDATE SET
                cantidad = excluded.cantidad,
                ultima_actualizacion = excluded.ultima_actualizacion
            """,
            (
                movimiento.producto_id,
                movimiento.ubicacion_id,
                stock_nuevo,
                ahora,
            ),
        )

        conexion.execute(
            """
            INSERT INTO inventario_movimientos (
                folio, producto_id, ubicacion_id, tipo,
                cantidad, fecha, responsable, referencia,
                observaciones
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                folio,
                movimiento.producto_id,
                movimiento.ubicacion_id,
                tipo,
                movimiento.cantidad,
                ahora,
                movimiento.responsable.strip(),
                movimiento.referencia.strip(),
                movimiento.observaciones.strip(),
            ),
        )

        conexion.commit()

    return {
        "mensaje": "Movimiento registrado correctamente.",
        "folio": folio,
        "tipo": tipo,
        "stock_anterior": stock_anterior,
        "stock_actual": stock_nuevo,
    }


# =========================================================
# INVENTARIO: CONSULTAR EXISTENCIAS
# =========================================================

@app.get("/inventario/existencias")
def consultar_existencias(
    producto_id: int | None = Query(default=None, gt=0),
    ubicacion_id: int | None = Query(default=None, gt=0),
    solo_bajo_minimo: bool = False,
):
    consulta = """
        SELECT
            p.id AS producto_id,
            p.sku,
            p.codigo_barras,
            p.nombre AS producto,
            p.unidad,
            p.stock_minimo,
            u.id AS ubicacion_id,
            u.nombre AS ubicacion,
            e.cantidad AS existencia,
            CASE
                WHEN e.cantidad <= p.stock_minimo THEN 1
                ELSE 0
            END AS requiere_reabastecimiento
        FROM inventario_existencias e
        JOIN inventario_productos p
            ON p.id = e.producto_id
        JOIN inventario_ubicaciones u
            ON u.id = e.ubicacion_id
        WHERE p.activo = 1 AND u.activa = 1
    """

    parametros = []

    if producto_id is not None:
        consulta += " AND p.id = ?"
        parametros.append(producto_id)

    if ubicacion_id is not None:
        consulta += " AND u.id = ?"
        parametros.append(ubicacion_id)

    if solo_bajo_minimo:
        consulta += " AND e.cantidad <= p.stock_minimo"

    consulta += " ORDER BY p.nombre, u.nombre"

    with obtener_conexion() as conexion:
        filas = conexion.execute(
            consulta,
            parametros,
        ).fetchall()

    return [dict(fila) for fila in filas]


# =========================================================
# INVENTARIO: HISTORIAL DE MOVIMIENTOS
# =========================================================

@app.get("/inventario/movimientos")
def consultar_movimientos(
    limite: int = Query(default=100, ge=1, le=500),
    producto_id: int | None = Query(default=None, gt=0),
):
    consulta = """
        SELECT
            m.id,
            m.folio,
            m.fecha,
            m.tipo,
            m.cantidad,
            m.responsable,
            m.referencia,
            m.observaciones,
            p.id AS producto_id,
            p.sku,
            p.nombre AS producto,
            u.id AS ubicacion_id,
            u.nombre AS ubicacion
        FROM inventario_movimientos m
        JOIN inventario_productos p
            ON p.id = m.producto_id
        JOIN inventario_ubicaciones u
            ON u.id = m.ubicacion_id
    """

    parametros = []

    if producto_id is not None:
        consulta += " WHERE m.producto_id = ?"
        parametros.append(producto_id)

    consulta += " ORDER BY m.id DESC LIMIT ?"
    parametros.append(limite)

    with obtener_conexion() as conexion:
        filas = conexion.execute(
            consulta,
            parametros,
        ).fetchall()

    return [dict(fila) for fila in filas]
