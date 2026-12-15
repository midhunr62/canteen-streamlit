import os, pymysql
from urllib.parse import urlparse, unquote
def connect():
    u=urlparse(os.environ.get("DATABASE_URL","mysql://canteen:canteen@127.0.0.1:3306/canteen"))
    ca=os.environ.get("DB_SSL_CA")
    return pymysql.connect(host=u.hostname,port=u.port or 3306,user=unquote(u.username),password=unquote(u.password or ""),
        database=u.path[1:],autocommit=True,cursorclass=pymysql.cursors.DictCursor,ssl={"ca":ca} if ca else None)
def q(sql,args=()):
    c=connect()
    try:
        with c.cursor() as k:
            k.execute(sql,args); return k.fetchall() if k.description else k.lastrowid
    finally: c.close()
