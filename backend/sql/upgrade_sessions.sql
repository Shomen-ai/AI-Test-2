-- Только для существующей Oracle 11g без столбца SETTINGS_JSON. Новые установки используют oracle.sql.
ALTER TABLE dpis_sessions ADD (settings_json CLOB);
