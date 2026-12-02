import random
import json
import uuid
import time
from servidor_local import get_db, init_db, limpiar_codigo

COLORES_SKIN = [
    "#e11d48",  # Rojo Carmesí
    "#16a34a",  # Verde Duende
    "#f59e0b",  # Dorado
    "#0284c7",  # Azul Hielo
    "#9333ea",  # Uva Navideña
    "#f8fafc",  # Muñeco de Nieve
]

ACCESORIOS_SKIN = ["santa", "reno", "corona", "bufanda", "ninguno"]
EXPRESIONES_SKIN = ["feliz", "cool", "tierno"]


def generar_datos_prueba(total: int = 100, limpiar_antes: bool = True):
    init_db()
    conn = get_db()

    try:
        if limpiar_antes:
            print("[*] Limpiando tabla 'participantes' en tombola_local.db...")
            with conn:
                conn.execute("DELETE FROM participantes;")
                conn.execute("DELETE FROM intentos_rechazados;")
                conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('participantes', 'intentos_rechazados');")
                print("[*] Ya esta limpia")

            time.sleep(3)

        # Obtener empleados válidos desde el area local
        empleados_validos = conn.execute(
            """
            SELECT numero_limpio, nombre
            FROM padron_empleados
            WHERE UPPER(TRIM(COALESCE(valido, '0'))) IN ('1', 'TRUE', 'SI', 'SÍ')
            ORDER BY RANDOM()
            LIMIT ?
            """,
            (total,),
        ).fetchall()

        if not empleados_validos:
            print("[!] No hay empleados válidos en 'padron_empleados'. Ejecuta primero: python cargar_padron_local.py")
            return

        print(f"[*] Insertando {len(empleados_validos)} participantes de prueba...")

        registros = []
        for idx, emp in enumerate(empleados_validos, start=1):
            num_emp = limpiar_codigo(emp["numero_limpio"])
            nombre_oficial = str(emp["nombre"]).strip()
            folio_brazalete = f"RC{idx:04d}"

            skin_json = json.dumps({
                "color": random.choice(COLORES_SKIN),
                "accesorio": random.choice(ACCESORIOS_SKIN),
                "expresion": random.choice(EXPRESIONES_SKIN),
            })

            registros.append((
                nombre_oficial,
                nombre_oficial.upper(),
                num_emp,
                folio_brazalete,
                f"test_{uuid.uuid4().hex[:12]}",
                skin_json,
                1,  # es_valido
                0,  # ganador
                0,  # descartado
            ))

        with conn:
            conn.executemany(
                """
                INSERT INTO participantes (
                    nombre, nombre_normalizado, numero_empleado, folio_brazalete,
                    fingerprint, skin, es_valido, ganador, descartado
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                registros,
            )

        print(f"\n[OK] Se insertaron {len(registros)} participantes de prueba en tombola_local.db.")
        print("[i] Primeros 5 registros listos en la urna:")
        for r in registros[:5]:
            print(f"    - Emp: {r[2]} | Folio: {r[3]} | {r[0]}")

    finally:
        conn.close()


if __name__ == "__main__":
    # Cambia total=30 por la cantidad que quieras simular (ej. 500 o 2000)
    generar_datos_prueba(total=100, limpiar_antes=True)