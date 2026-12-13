"""Создание таблиц в пустой схеме Oracle. Для обновления см. sql/upgrade_sessions.sql."""
import argparse

from app.core import config, db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", required=True, help="Создать схему Oracle")
    parser.parse_args()
    if config.DB_DRIVER != "oracle":
        raise SystemExit("Для этого скрипта требуется DB_DRIVER=oracle")
    sql = (config.ROOT / "sql/oracle.sql").read_text(encoding="utf-8")
    # Файл содержит только простые операторы DDL без процедур и строк с разделителями.
    ddl = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    db.init_pool()
    try:
        if db.query_one("SELECT object_name FROM user_objects WHERE SUBSTR(object_name,1,5)='DPIS_'"):
            raise SystemExit("Найдены объекты DPIS_. Проверьте схему и необходимые миграции.")
        for statement in ddl.split(";"):
            if statement.strip():
                db.execute(statement.strip())
                print("Создан объект", statement.split()[2])
    finally:
        db.close_pool()


if __name__ == "__main__":
    main()
