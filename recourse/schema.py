from pathlib import Path


def create(conn):
    conn.execute(Path(__file__).with_name("schema.sql").read_text())
