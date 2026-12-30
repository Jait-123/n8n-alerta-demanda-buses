-- Esquema de planificación de buses. PostgreSQL 13 o superior.

CREATE TABLE IF NOT EXISTS rutas (
  id                 text PRIMARY KEY,
  nombre             text NOT NULL,
  capacidad          int NOT NULL CHECK (capacidad > 0),
  ciclo_min          int NOT NULL CHECK (ciclo_min > 0),            -- ida, vuelta y descanso en terminal
  tramo_critico      numeric(4,3) NOT NULL CHECK (tramo_critico > 0 AND tramo_critico <= 1), -- parte de los pasajeros que coincide en el tramo más cargado
  intervalo_max_min  int NOT NULL CHECK (intervalo_max_min > 0)     -- espera máxima aceptada entre buses
);

CREATE TABLE IF NOT EXISTS festivos (fecha date PRIMARY KEY, nombre text NOT NULL);

-- Solo los días en que la flota difiere de la habitual (buses en taller, refuerzos).
CREATE TABLE IF NOT EXISTS flota_diaria (fecha date PRIMARY KEY, disponibles int NOT NULL CHECK (disponibles >= 0));

CREATE TABLE IF NOT EXISTS demanda (
  fecha      date NOT NULL,
  ruta_id    text NOT NULL REFERENCES rutas,
  hora       int  NOT NULL CHECK (hora BETWEEN 5 AND 21),
  pasajeros  int  NOT NULL CHECK (pasajeros >= 0),
  PRIMARY KEY (fecha, ruta_id, hora)
);

CREATE TABLE IF NOT EXISTS planes (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  fecha         date NOT NULL UNIQUE,   -- un solo plan por día, aunque el flujo se ejecute dos veces
  estado        text NOT NULL CHECK (estado IN ('automatico', 'pendiente', 'aprobado', 'corregido')),
  metodo        text NOT NULL,
  flota         int NOT NULL,
  motivos       text[] NOT NULL DEFAULT '{}',
  creado_en     timestamptz NOT NULL DEFAULT now(),
  decidido_por  text,
  comentario    text,
  decidido_en   timestamptz
);

CREATE TABLE IF NOT EXISTS plan_detalle (
  plan_id           uuid NOT NULL REFERENCES planes ON DELETE CASCADE,
  ruta_id           text NOT NULL REFERENCES rutas,
  hora              int NOT NULL,
  prediccion        numeric NOT NULL,
  inferior          numeric NOT NULL,
  superior          numeric NOT NULL,
  buses_necesarios  int NOT NULL,
  buses_propuestos  int NOT NULL,       -- lo que cabe en la flota; no se modifica al corregir
  buses_finales     int,                -- vacío mientras el plan espera una decisión
  PRIMARY KEY (plan_id, ruta_id, hora)
);

CREATE TABLE IF NOT EXISTS evaluaciones (
  plan_id           uuid PRIMARY KEY REFERENCES planes ON DELETE CASCADE,
  wape              numeric NOT NULL,   -- error absoluto total / demanda total
  sesgo             numeric NOT NULL,   -- positivo: se predijo de más
  cobertura         numeric NOT NULL,   -- parte de los valores reales dentro del rango (se espera cerca de 0.80)
  horas_saturadas   int,                -- horas-ruta con más carga que capacidad; vacío si nadie decidió el plan
  evaluado_en       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS errores_flujo (
  id            bigserial PRIMARY KEY,
  flujo         text,
  ejecucion_id  text,
  nodo          text,
  mensaje       text,
  creado_en     timestamptz NOT NULL DEFAULT now()
);
