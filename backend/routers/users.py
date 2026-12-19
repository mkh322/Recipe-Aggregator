from fastapi import APIRouter, HTTPException, Depends
from datetime import datetime, timezone
from ..database import get_db
from ..schemas import RegisterData, LoginData
from ..auth import hash_password, verify_password, create_token, get_current_user

router = APIRouter(prefix="/api", tags=["Пользователи"])

@router.post("/register", status_code=201)
def register(data: RegisterData):
    db=get_db()
    try:
        if db.execute("SELECT 1 FROM Users WHERE Login=? OR Email=?", (data.login,data.email)).fetchone():
            raise HTTPException(400,"Логин или электронная почта уже заняты")
        cur=db.execute("INSERT INTO Users(Login,Email,PasswordHash,LastName,FirstName,MiddleName,RoleName,RegistrationDate) VALUES(?,?,?,?,?,?,?,?)",(data.login,data.email,hash_password(data.password),data.last_name,data.first_name,data.middle_name,"авторизованный клиент",datetime.now(timezone.utc).isoformat()))
        db.commit(); uid=cur.lastrowid
        user=dict(db.execute("SELECT UserID,Login,Email,LastName,FirstName,MiddleName,RoleName,RegistrationDate FROM Users WHERE UserID=?",(uid,)).fetchone())
        return {"access_token":create_token(uid),"token_type":"bearer","user":user}
    except HTTPException: raise
    except Exception as e:
        db.rollback(); raise HTTPException(400,"Не удалось создать пользователя")
    finally: db.close()

@router.post("/login")
def login(data: LoginData):
    db=get_db()
    try:
        row=db.execute("SELECT * FROM Users WHERE Login=? COLLATE NOCASE",(data.login,)).fetchone()
        if not row or not verify_password(data.password,row["PasswordHash"]):
            raise HTTPException(401,"Неверный логин или пароль")
        user={k:row[k] for k in ("UserID","Login","Email","LastName","FirstName","MiddleName","RoleName","RegistrationDate")}
        return {"access_token":create_token(row["UserID"]),"token_type":"bearer","user":user}
    finally: db.close()

@router.get("/me")
def me(user=Depends(get_current_user)): return user
