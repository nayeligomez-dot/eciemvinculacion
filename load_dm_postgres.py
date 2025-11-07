# -*- coding: utf-8 -*-
"""
Loader alternativo a PostgreSQL usando SQLAlchemy + pandas
Versión corregida (manejo de vacíos seguro y sin pérdida de filas)
"""

import os
from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine, text

# ==============================
# CONFIGURACIÓN DE CONEXIÓN
# ==============================
PG_HOST = "127.0.0.1"
PG_PORT = 5433
PG_DB   = "eciemvinculacion"
PG_USER = "postgres"
PG_PASS = "131313"

ENGINE_URL = f"postgresql+psycopg2://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{PG_DB}"

BASE_DIR = Path(__file__).resolve().parent
DM_DIR   = BASE_DIR / "data_dm"

FILES = {
    "dim_alumno": DM_DIR / "dim_alumno.csv",
    "dim_carrera": DM_DIR / "dim_carrera.csv",
    "dim_rubro": DM_DIR / "dim_rubro.csv",
    "dim_empresa": DM_DIR / "dim_empresa.csv",
    "dim_tiempo": DM_DIR / "dim_tiempo.csv",
    "fact_practica": DM_DIR / "fact_practica.csv",
    "fact_evaluacion_inf": DM_DIR / "fact_evaluacion_inf.csv",
    "fact_evaluacion_jef": DM_DIR / "fact_evaluacion_jef.csv",
}


# ============================================================
# Helper: coerción numérica segura (para evitar '' → error)
# ============================================================
def coerce_keys_numeric(df, cols):
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').astype('Int64')
    return df


# ============================================================
# Helper para ejecutar SQL
# ============================================================
def run_sql(conn, sql_text: str):
    conn.execute(text(sql_text))


# ============================================================
# MAIN
# ============================================================
def main():
    # --- verificar archivos
    missing = [k for k,v in FILES.items() if not v.exists()]
    if missing:
        raise SystemExit(f"Faltan CSVs en data_dm/: {', '.join(missing)}")

    engine = create_engine(ENGINE_URL, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        print("✅ Conectado a PostgreSQL")
        run_sql(conn, "CREATE SCHEMA IF NOT EXISTS dm;")

        # ====================================================
        # CARGA DE DIMENSIONES
        # ====================================================
        dims = [
            ("dim_alumno", ["alumno_key"]),
            ("dim_carrera", ["carrera_key"]),
            ("dim_rubro", ["rubro_key"]),
            ("dim_empresa", ["empresa_key","rubro_key"]),
            ("dim_tiempo", ["tiempo_key"])
        ]

        for name, keys in dims:
            df = pd.read_csv(FILES[name])
            df = coerce_keys_numeric(df, keys)
            df.to_sql(name, engine, schema="dm", if_exists="replace", index=False)
            print(f"[OK] Cargada {name} ({len(df)} filas)")

        # ====================================================
        # CARGA DE HECHOS
        # ====================================================

        # fact_practica
        fp = pd.read_csv(FILES["fact_practica"])
        fp = coerce_keys_numeric(fp, ["alumno_key","empresa_key","carrera_key"  "tiempo_ini_key","tiempo_fin_key"])
        fp.to_sql("fact_practica", engine, schema="dm", if_exists="replace", index=False)
        print(f"[OK] Cargada fact_practica ({len(fp)} filas)")

        # fact_evaluacion_inf
        finf = pd.read_csv(FILES["fact_evaluacion_inf"])
        finf = coerce_keys_numeric(finf, ["alumno_key","tiempo_env_key","tiempo_dev_key"])
        finf.to_sql("fact_evaluacion_inf", engine, schema="dm", if_exists="replace", index=False)
        print(f"[OK] Cargada fact_evaluacion_inf ({len(finf)} filas)")

        # fact_evaluacion_jef
        fjef = pd.read_csv(FILES["fact_evaluacion_jef"])
        fjef = coerce_keys_numeric(fjef, ["alumno_key"])
        fjef.to_sql("fact_evaluacion_jef", engine, schema="dm", if_exists="replace", index=False)
        print(f"[OK] Cargada fact_evaluacion_jef ({len(fjef)} filas)")

        # ====================================================
        # CREAR ÍNDICES Y RELACIONES BÁSICAS
        # ====================================================
        run_sql(conn, """
        -- Índices en dimensiones
        CREATE INDEX IF NOT EXISTS idx_dim_alumno_rut ON dm.dim_alumno(rut_alum);
        CREATE INDEX IF NOT EXISTS idx_dim_empresa_nombre ON dm.dim_empresa(empresa_nombre);
        CREATE INDEX IF NOT EXISTS idx_dim_tiempo_fecha ON dm.dim_tiempo(fecha);

        -- Índices en hechos
        CREATE INDEX IF NOT EXISTS idx_fp_alumno ON dm.fact_practica(alumno_key);
        CREATE INDEX IF NOT EXISTS idx_fp_empresa ON dm.fact_practica(empresa_key);
        CREATE INDEX IF NOT EXISTS idx_fp_carrera ON dm.fact_practica(carrera_key);
        CREATE INDEX IF NOT EXISTS idx_fp_tini ON dm.fact_practica(tiempo_ini_key);
        CREATE INDEX IF NOT EXISTS idx_fp_tfin ON dm.fact_practica(tiempo_fin_key);

        CREATE INDEX IF NOT EXISTS idx_fi_alumno ON dm.fact_evaluacion_inf(alumno_key);
        CREATE INDEX IF NOT EXISTS idx_fi_tenv ON dm.fact_evaluacion_inf(tiempo_env_key);
        CREATE INDEX IF NOT EXISTS idx_fi_tdev ON dm.fact_evaluacion_inf(tiempo_dev_key);
        CREATE INDEX IF NOT EXISTS idx_fj_alumno ON dm.fact_evaluacion_jef(alumno_key);
        """)

        # ====================================================
        # FKs opcionales (si las columnas existen)
        # ====================================================
        run_sql(conn, """
        DO $$
        BEGIN
          -- fact_practica
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_practica' AND column_name='alumno_key') THEN
            ALTER TABLE dm.fact_practica
              ADD CONSTRAINT fk_fp_alumno FOREIGN KEY (alumno_key) REFERENCES dm.dim_alumno(alumno_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_practica' AND column_name='empresa_key') THEN
            ALTER TABLE dm.fact_practica
              ADD CONSTRAINT fk_fp_empresa FOREIGN KEY (empresa_key) REFERENCES dm.dim_empresa(empresa_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_practica' AND column_name='carrera_key') THEN
            ALTER TABLE dm.fact_practica
              ADD CONSTRAINT fk_fp_carrera FOREIGN KEY (carrera_key) REFERENCES dm.dim_carrera(carrera_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_practica' AND column_name='tiempo_ini_key') THEN
            ALTER TABLE dm.fact_practica
              ADD CONSTRAINT fk_fp_tini FOREIGN KEY (tiempo_ini_key) REFERENCES dm.dim_tiempo(tiempo_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_practica' AND column_name='tiempo_fin_key') THEN
            ALTER TABLE dm.fact_practica
              ADD CONSTRAINT fk_fp_tfin FOREIGN KEY (tiempo_fin_key) REFERENCES dm.dim_tiempo(tiempo_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;

          -- fact_evaluacion_inf
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_evaluacion_inf' AND column_name='alumno_key') THEN
            ALTER TABLE dm.fact_evaluacion_inf
              ADD CONSTRAINT fk_fi_alumno FOREIGN KEY (alumno_key) REFERENCES dm.dim_alumno(alumno_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_evaluacion_inf' AND column_name='tiempo_env_key') THEN
            ALTER TABLE dm.fact_evaluacion_inf
              ADD CONSTRAINT fk_fi_tenv FOREIGN KEY (tiempo_env_key) REFERENCES dm.dim_tiempo(tiempo_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_evaluacion_inf' AND column_name='tiempo_dev_key') THEN
            ALTER TABLE dm.fact_evaluacion_inf
              ADD CONSTRAINT fk_fi_tdev FOREIGN KEY (tiempo_dev_key) REFERENCES dm.dim_tiempo(tiempo_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;

          -- fact_evaluacion_jef
          IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='dm' AND table_name='fact_evaluacion_jef' AND column_name='alumno_key') THEN
            ALTER TABLE dm.fact_evaluacion_jef
              ADD CONSTRAINT fk_fj_alumno FOREIGN KEY (alumno_key) REFERENCES dm.dim_alumno(alumno_key) DEFERRABLE INITIALLY DEFERRED;
          END IF;
        END$$;
        """)

    print("✔ Carga completa con SQLAlchemy (sin pérdida de filas, NULL seguros).")


if __name__ == "__main__":
    main()
