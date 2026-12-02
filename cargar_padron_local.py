import csv
from servidor_local import get_db, init_db, limpiar_codigo

def importar_csv(ruta_csv="padron.csv"):
    init_db()
    conn = get_db()
    insertados = 0
    with open(ruta_csv, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        with conn:
            conn.execute("DELETE FROM padron_empleados;")
            for row in reader:
                num_raw = str(row.get("numero_empleado", "")).strip()
                nombre = str(row.get("nombre", "")).strip()
                valido = str(row.get("valido", "1")).strip()
                num_limpio = limpiar_codigo(num_raw)
                if num_limpio and nombre:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO padron_empleados (numero_empleado, numero_limpio, nombre, valido)
                        VALUES (?, ?, ?, ?)
                        """,
                        (num_raw, num_limpio, nombre, valido),
                    )
                    insertados += 1
    conn.close()
    print(f"[OK] Se cargaron {insertados} empleados en tombola_local.db")

if __name__ == "__main__":
    importar_csv("padron.csv")