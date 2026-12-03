PRAGMA foreign_keys = ON;
CREATE TABLE Operator (
 operator_code TEXT NOT NULL PRIMARY KEY,
 name_tc TEXT NOT NULL, name_sc TEXT NOT NULL, name_en TEXT NOT NULL,
 description TEXT
);
CREATE TABLE Route (
 route_id INTEGER NOT NULL PRIMARY KEY,
 source_company_code TEXT NOT NULL,
 route_name_tc TEXT NOT NULL, route_name_sc TEXT NOT NULL, route_name_en TEXT NOT NULL,
 route_type INTEGER NOT NULL, service_mode TEXT, special_type INTEGER, journey_time INTEGER,
 start_name_tc TEXT NOT NULL, start_name_sc TEXT NOT NULL, start_name_en TEXT NOT NULL,
 end_name_tc TEXT NOT NULL, end_name_sc TEXT NOT NULL, end_name_en TEXT NOT NULL,
 full_fare REAL CHECK(full_fare >= 0),
 hyperlink_tc TEXT, hyperlink_sc TEXT, hyperlink_en TEXT, last_update_date TEXT
);
CREATE TABLE Stop (
 stop_id INTEGER NOT NULL PRIMARY KEY, stop_type INTEGER NOT NULL,
 x REAL, y REAL, last_update_date TEXT
);
CREATE TABLE RouteStop (
 route_id INTEGER NOT NULL REFERENCES Route(route_id) ON DELETE RESTRICT,
 route_seq INTEGER NOT NULL CHECK(route_seq > 0),
 stop_seq INTEGER NOT NULL CHECK(stop_seq > 0),
 stop_id INTEGER NOT NULL REFERENCES Stop(stop_id) ON DELETE RESTRICT,
 stop_pick_drop INTEGER,
 stop_name_tc TEXT NOT NULL, stop_name_sc TEXT NOT NULL, stop_name_en TEXT NOT NULL,
 last_update_date TEXT,
 PRIMARY KEY(route_id, route_seq, stop_seq)
);
CREATE TABLE RouteOperator (
 route_id INTEGER NOT NULL REFERENCES Route(route_id) ON DELETE RESTRICT,
 operator_code TEXT NOT NULL REFERENCES Operator(operator_code) ON DELETE RESTRICT,
 PRIMARY KEY(route_id, operator_code)
);
CREATE INDEX idx_routestop_stop_id ON RouteStop(stop_id);
CREATE INDEX idx_route_name_en ON Route(route_name_en);
CREATE INDEX idx_routeoperator_operator ON RouteOperator(operator_code, route_id);
CREATE VIEW StopName AS
 SELECT DISTINCT stop_id, stop_name_tc, stop_name_sc, stop_name_en FROM RouteStop;
