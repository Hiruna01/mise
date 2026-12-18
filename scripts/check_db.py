import os

import psycopg
from dotenv import load_dotenv

load_dotenv()
url = os.environ["DATABASE_URL"]

# connecting to the Postgresql, and creating a cursor
# (cursor is a object the allow to execute sql queries and retrive their results )
with psycopg.connect(url) as conn, conn.cursor() as cur:
    # Retriving Postgresql version
    cur.execute("select version()")
    version = cur.fetchone()[0]

    # Retriving installed Postgrsql extensions
    cur.execute("select extname from pg_extension")
    extensions = cur.fetchall()

    print(version)
    print(extensions)