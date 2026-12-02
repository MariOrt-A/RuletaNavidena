import re
import json
import asyncio
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
import uvicorn

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tombola_local.db"
DIST_DIR = BASE_DIR / "dist"
PIN_ADMIN = "2026RC"

suscriptores_sse: list[asyncio.Queue] = []

app = FastAPI(title="Tómbola Red Central - 100% Local")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "ngrok-skip-browser-warning"],
)


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db():
    conn = get_db()
    with conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS padron_empleados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero_empleado TEXT NOT NULL,
                numero_limpio TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                valido TEXT DEFAULT '1'
            );

            CREATE TABLE IF NOT EXISTS participantes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                nombre_normalizado TEXT NOT NULL,
                numero_empleado TEXT NOT NULL,
                folio_brazalete TEXT NOT NULL,
                fingerprint TEXT,
                skin TEXT NOT NULL,
                es_valido INTEGER DEFAULT 1,
                ganador INTEGER DEFAULT 0,
                descartado INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS intentos_rechazados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero_empleado TEXT,
                folio_brazalete TEXT,
                fingerprint TEXT,
                motivo TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

                # Dentro de init_db(), después de CREATE TABLE participantes:
            try:
                conn.execute("ALTER TABLE participantes ADD COLUMN premio TEXT DEFAULT '';")
            except sqlite3.OperationalError:
                pass  # La columna ya existe

            CREATE UNIQUE INDEX IF NOT EXISTS uq_part_emp
                ON participantes(numero_empleado) WHERE es_valido = 1;
            CREATE UNIQUE INDEX IF NOT EXISTS uq_part_folio
                ON participantes(folio_brazalete) WHERE es_valido = 1;
            """
        )
    conn.close()


def limpiar_codigo(valor: str) -> str:
    return re.sub(r"[\s\-]", "", str(valor or "").strip()).upper()


@app.on_event("startup")
def startup():
    init_db()


class RegistroPayload(BaseModel):
    p_numero_empleado: str
    p_confirmar_empleado: str
    p_folio_brazalete: str
    p_confirmar_folio: str
    p_device_hash: Optional[str] = ""
    p_skin: Dict[str, Any] = {"color": "#e11d48", "accesorio": "santa", "expresion": "feliz"}


class SorteoPayload(BaseModel):
    p_pin: str
    p_es_ganador: bool = True
    p_premio: Optional[str] = ""


def registrar_rechazo(conn, emp: str, folio: str, fp: str, motivo: str):
    with conn:
        conn.execute(
            "INSERT INTO intentos_rechazados (numero_empleado, folio_brazalete, fingerprint, motivo) VALUES (?, ?, ?, ?)",
            (emp, folio, fp, motivo),
        )


async def notificar_nuevo_participante(datos_evento: dict):
    mensaje = f"data: {json.dumps(datos_evento)}\n\n"
    for cola in list(suscriptores_sse):
        await cola.put(mensaje)


@app.get("/api/eventos")
async def stream_eventos():
    cola: asyncio.Queue = asyncio.Queue()
    suscriptores_sse.append(cola)

    async def generador():
        try:
            yield ": conectado\n\n"
            while True:
                try:
                    data = await asyncio.wait_for(cola.get(), timeout=15.0)
                    yield data
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            if cola in suscriptores_sse:
                suscriptores_sse.remove(cola)

    return StreamingResponse(
        generador(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/rpc/registrar_participante_seguro")
async def registrar_participante(payload: RegistroPayload):
    emp_limpio = limpiar_codigo(payload.p_numero_empleado)
    emp_conf_limpio = limpiar_codigo(payload.p_confirmar_empleado)
    folio_limpio = limpiar_codigo(payload.p_folio_brazalete)
    folio_conf_limpio = limpiar_codigo(payload.p_confirmar_folio)
    fp = (payload.p_device_hash or "").strip()

    if not emp_limpio or not emp_conf_limpio or not folio_limpio or not folio_conf_limpio:
        raise HTTPException(status_code=400, detail="Debes ingresar y confirmar tanto tu número de empleado como el folio.")

    if emp_limpio != emp_conf_limpio:
        raise HTTPException(status_code=400, detail="Los números de empleado no coinciden.")

    if folio_limpio != folio_conf_limpio:
        raise HTTPException(status_code=400, detail="Los folios de brazalete no coinciden.")

    conn = get_db()
    try:
        emp = conn.execute(
            "SELECT nombre, valido FROM padron_empleados WHERE numero_limpio = ?",
            (emp_limpio,),
        ).fetchone()

        if not emp:
            registrar_rechazo(conn, emp_limpio, folio_limpio, fp, "Empleado no encontrado en Red Central")
            raise HTTPException(
                status_code=400,
                detail=f"El número de empleado {emp_limpio} no está registrado en Red Central.",
            )

        if str(emp["valido"]).strip().upper() not in ("1", "TRUE", "SI", "SÍ"):
            registrar_rechazo(conn, emp_limpio, folio_limpio, fp, "Empleado no válido en Red Central")
            raise HTTPException(status_code=400, detail="Tu número de empleado no está habilitado para participar.")

        if conn.execute(
            "SELECT 1 FROM participantes WHERE numero_empleado = ? AND es_valido = 1",
            (emp_limpio,),
        ).fetchone():
            registrar_rechazo(conn, emp_limpio, folio_limpio, fp, "Empleado duplicado")
            raise HTTPException(status_code=400, detail="Este número de empleado ya cuenta con un registro activo.")

        if conn.execute(
            "SELECT 1 FROM participantes WHERE folio_brazalete = ? AND es_valido = 1",
            (folio_limpio,),
        ).fetchone():
            registrar_rechazo(conn, emp_limpio, folio_limpio, fp, "Folio duplicado")
            raise HTTPException(
                status_code=400,
                detail=f"El folio de brazalete {folio_limpio} ya fue registrado por otro participante.",
            )

        if fp and conn.execute(
            "SELECT 1 FROM participantes WHERE fingerprint = ? AND es_valido = 1",
            (fp,),
        ).fetchone():
            registrar_rechazo(conn, emp_limpio, folio_limpio, fp, "Dispositivo duplicado")
            raise HTTPException(status_code=400, detail="Ya se registró un participante desde este dispositivo.")

        nombre_oficial = str(emp["nombre"]).strip()
        with conn:
            cur = conn.execute(
                """
                INSERT INTO participantes (
                    nombre, nombre_normalizado, numero_empleado, folio_brazalete,
                    fingerprint, skin, es_valido, ganador, descartado
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, 0)
                """,
                (
                    nombre_oficial,
                    nombre_oficial.upper(),
                    emp_limpio,
                    folio_limpio,
                    fp,
                    json.dumps(payload.p_skin),
                ),
            )
            nuevo_id = cur.lastrowid

        total_actual = conn.execute(
            "SELECT COUNT(*) FROM participantes WHERE ganador = 0 AND descartado = 0 AND es_valido = 1"
        ).fetchone()[0]

        await notificar_nuevo_participante({
            "tipo": "nuevo_participante",
            "total": total_actual,
            "participante": {
                "id": nuevo_id,
                "skin": payload.p_skin,
            },
        })

        return {
            "id": nuevo_id,
            "nombre": nombre_oficial,
            "numero_empleado": emp_limpio,
            "folio_brazalete": folio_limpio,
        }
    finally:
        conn.close()


@app.post("/api/rpc/obtener_avatares_urna")
def obtener_avatares_urna():
    conn = get_db()
    try:
        total = conn.execute(
            "SELECT COUNT(*) FROM participantes WHERE ganador = 0 AND descartado = 0 AND es_valido = 1"
        ).fetchone()[0]

        filas = conn.execute(
            """
            SELECT id, skin FROM participantes
            WHERE ganador = 0 AND descartado = 0 AND es_valido = 1
            ORDER BY id DESC LIMIT 140
            """
        ).fetchall()

        avatares = [{"id": f["id"], "skin": json.loads(f["skin"])} for f in filas]
        return {"total": total, "avatares": avatares}
    finally:
        conn.close()


@app.post("/api/rpc/sortear_ganador")
def sortear_ganador(payload: SorteoPayload):
    if (payload.p_pin or "").strip() != PIN_ADMIN:
        raise HTTPException(status_code=403, detail="PIN de administrador incorrecto.")

    premio_limpio = str(payload.p_premio or "").strip()

    conn = get_db()
    try:
        with conn:
            elegido = conn.execute(
                """
                SELECT * FROM participantes
                WHERE ganador = 0 AND descartado = 0 AND es_valido = 1
                ORDER BY RANDOM() LIMIT 1
                """
            ).fetchone()

            if not elegido:
                raise HTTPException(status_code=400, detail="No quedan participantes disponibles en la caja.")

            if payload.p_es_ganador:
                conn.execute(
                    "UPDATE participantes SET ganador = 1, premio = ? WHERE id = ?",
                    (premio_limpio, elegido["id"]),
                )
            else:
                conn.execute("UPDATE participantes SET descartado = 1 WHERE id = ?", (elegido["id"],))

            restantes = conn.execute(
                "SELECT COUNT(*) FROM participantes WHERE ganador = 0 AND descartado = 0 AND es_valido = 1"
            ).fetchone()[0]

        datos = dict(elegido)
        datos["premio"] = premio_limpio if payload.p_es_ganador else ""
        datos["skin"] = json.loads(datos["skin"])
        return {
            "ganador": datos,
            "es_ganador": payload.p_es_ganador,
            "total_restantes": restantes,
        }
    finally:
        conn.close()


if DIST_DIR.exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        archivo = DIST_DIR / full_path
        if full_path and archivo.is_file():
            return FileResponse(archivo)
        return FileResponse(DIST_DIR / "index.html")


if __name__ == "__main__":
    uvicorn.run("servidor_local:app", host="0.0.0.0", port=8000, workers=1)