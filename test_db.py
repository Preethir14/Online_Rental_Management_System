
import mysql.connector
from config import Config

try:
    connection = mysql.connector.connect(
        host=Config.DB_HOST,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME
    )

    print("MYSQL CONNECTION SUCCESSFUL!")

    cursor = connection.cursor()
    cursor.execute("SHOW TABLES")

    print("Available Tables:")
    for table in cursor.fetchall():
        print(table[0])

    cursor.close()
    connection.close()

except mysql.connector.Error as error:
    print("MYSQL CONNECTION FAILED!")
    print(error)
