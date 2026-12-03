import sqlite3
from pathlib import Path

DATA = Path(__file__).parent / "data"

V1 = [
    "CREATE TABLE employees (id INTEGER PRIMARY KEY, emp_name VARCHAR(50) NOT NULL, salary REAL, legacy_code TEXT)",
    "CREATE TABLE departments (id INTEGER PRIMARY KEY, title TEXT)",
]
V2 = [
    "CREATE TABLE employees (id INTEGER PRIMARY KEY, employee_name VARCHAR(100) NOT NULL, salary TEXT, hired DATE)",
    "CREATE TABLE offices (id INTEGER PRIMARY KEY, city TEXT)",
]


def build(name: str, statements: list[str]) -> None:
    path = DATA / name
    path.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    for statement in statements:
        conn.execute(statement)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    build("hr_v1.db", V1)
    build("hr_v2.db", V2)
    print(f"Sample data written to {DATA}")
