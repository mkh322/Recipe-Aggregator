"""Локальная утилита для первичной выдачи роли модератора/администратора."""
import argparse
from backend.database import get_db

parser=argparse.ArgumentParser(description="Изменить роль пользователя в локальной БД")
parser.add_argument("login",help="Логин существующего пользователя")
parser.add_argument("role",choices=["авторизованный клиент","модератор","администратор"])
args=parser.parse_args()
db=get_db()
try:
    cur=db.execute("UPDATE Users SET RoleName=? WHERE Login=? COLLATE NOCASE",(args.role,args.login))
    if cur.rowcount==0:raise SystemExit("Пользователь с таким логином не найден")
    db.commit();print(f"Пользователю {args.login} назначена роль: {args.role}")
finally:db.close()
