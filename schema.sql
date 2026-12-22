-- Схема БД проекта OpenSky Flight Tracker (PostgreSQL 13+).
-- Скрипт идемпотентный: повторный запуск не ломает существующие таблицы.

-- Страны, над воздушными пространствами которых мы следим.
CREATE TABLE IF NOT EXISTS countries (
    id             SERIAL PRIMARY KEY,
    name           VARCHAR(100)  NOT NULL UNIQUE,  -- название страны, например "Germany"
    code           CHAR(2)       NOT NULL UNIQUE,  -- код ISO 3166-1 alpha-2, например "DE"
    latitude       NUMERIC(9, 6) NOT NULL,         -- центр страны (по данным Nominatim)
    longitude      NUMERIC(9, 6) NOT NULL,
    min_latitude   NUMERIC(9, 6) NOT NULL,         -- bounding box, по которому запрашиваем OpenSky
    max_latitude   NUMERIC(9, 6) NOT NULL,
    min_longitude  NUMERIC(9, 6) NOT NULL,
    max_longitude  NUMERIC(9, 6) NOT NULL,
    updated_at     TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Самолеты в воздухе из последнего снимка OpenSky.
CREATE TABLE IF NOT EXISTS aeroplanes (
    id               BIGSERIAL PRIMARY KEY,
    icao24           VARCHAR(6)    NOT NULL UNIQUE,  -- уникальный адрес транспондера, например "3c6444"
    callsign         VARCHAR(16),                    -- позывной рейса, например "DLH9AB"; может быть пустым
    origin_country   VARCHAR(100),                   -- страна регистрации борта (поле OpenSky)
    country_id       INTEGER       NOT NULL
                     REFERENCES countries (id) ON DELETE CASCADE,  -- над какой страной летит самолет
    longitude        NUMERIC(9, 6),
    latitude         NUMERIC(9, 6),
    baro_altitude_m  NUMERIC(9, 2),                  -- барометрическая высота, метры
    velocity_ms      NUMERIC(7, 2),                  -- скорость относительно земли, м/с
    last_contact     TIMESTAMPTZ,                    -- время последнего сигнала от борта
    fetched_at       TIMESTAMPTZ   NOT NULL DEFAULT now()  -- когда записан снимок
);

CREATE INDEX IF NOT EXISTS idx_aeroplanes_country_id ON aeroplanes (country_id);
