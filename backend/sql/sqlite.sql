-- Локальная схема разработки. Данные разделены по владельцу, настройки живут в сессии.
CREATE TABLE IF NOT EXISTS dpis_users(
 id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password_hash TEXT, salt TEXT,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS dpis_sessions(
 token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES dpis_users(id),
 expires_at TEXT NOT NULL, settings_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS dpis_dialogs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES dpis_users(id),
 title TEXT NOT NULL DEFAULT 'Новый диалог', model_name TEXT, summary TEXT, summary_upto INTEGER DEFAULT 0,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS dpis_messages(
 id INTEGER PRIMARY KEY AUTOINCREMENT, dialog_id INTEGER NOT NULL REFERENCES dpis_dialogs(id),
 role TEXT NOT NULL CHECK(role IN ('user','assistant','system')), content TEXT,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS messages_dialog_idx ON dpis_messages(dialog_id);
CREATE INDEX IF NOT EXISTS dialogs_user_idx ON dpis_dialogs(user_id);
CREATE TABLE IF NOT EXISTS dpis_settings(skey TEXT PRIMARY KEY, sval TEXT);
