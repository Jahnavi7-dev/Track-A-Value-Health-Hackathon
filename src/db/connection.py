
import os
import psycopg


def get_connection():
    """
    Create and return a PostgreSQL database connection.
    """

    database_url = os.getenv(
        "DATABASE_URL",
        "postgresql://claims:claims@localhost:5432/claims"
    )

    try:
        conn = psycopg.connect(database_url)
        return conn

    except psycopg.Error as error:
        print("Database connection failed:", error)
        raise
