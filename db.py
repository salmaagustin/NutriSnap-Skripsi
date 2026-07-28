import mysql.connector

db = mysql.connector.connect(
    host="localhost",
    user="nutrisnap",
    password="NutriSnap123!",
    database="nutrisnap_db"
)
cursor = db.cursor(dictionary=True)
