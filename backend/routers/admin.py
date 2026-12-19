from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from ..database import get_db
from ..auth import require_roles

router=APIRouter(prefix="/api/admin",tags=["Управление"])
class ProductData(BaseModel): name:str=Field(min_length=1,max_length=100); category:str|None=None
@router.get("/users")
def users(user=Depends(require_roles("администратор"))):
 db=get_db()
 try:return [dict(x) for x in db.execute("SELECT UserID id,Login login,Email email,RoleName role FROM Users ORDER BY UserID")]
 finally:db.close()
@router.get("/ingredients")
def ingredients(user=Depends(require_roles("администратор","модератор"))):
 db=get_db()
 try:return [dict(x) for x in db.execute("SELECT IngredientID id,IngredientName name,ProductCategoryName category FROM Ingredients ORDER BY IngredientName")]
 finally:db.close()
@router.post("/ingredients",status_code=201)
def add_ingredient(data:ProductData,user=Depends(require_roles("администратор","модератор"))):
 db=get_db()
 try:
  db.execute("INSERT INTO Ingredients(IngredientName,ProductCategoryName) VALUES(?,?)",(data.name,data.category));db.commit();return {"message":"Продукт добавлен"}
 except Exception:db.rollback();raise HTTPException(400,"Продукт уже существует или данные некорректны")
 finally:db.close()
@router.delete("/ingredients/{ingredient_id}")
def remove_ingredient(ingredient_id:int,user=Depends(require_roles("администратор","модератор"))):
 db=get_db()
 try:
  cur=db.execute("DELETE FROM Ingredients WHERE IngredientID=?",(ingredient_id,))
  if cur.rowcount==0:raise HTTPException(404,"Продукт не найден")
  db.commit();return {"message":"Продукт удалён"}
 except HTTPException:raise
 except Exception:db.rollback();raise HTTPException(400,"Нельзя удалить продукт, который используется в рецептах или списках")
 finally:db.close()

@router.put("/ingredients/{ingredient_id}")
def edit_ingredient(ingredient_id:int,data:ProductData,user=Depends(require_roles("администратор","модератор"))):
 db=get_db()
 try:
  cur=db.execute("UPDATE Ingredients SET IngredientName=?,ProductCategoryName=? WHERE IngredientID=?",(data.name,data.category,ingredient_id))
  if cur.rowcount==0:raise HTTPException(404,"Продукт не найден")
  db.commit();return {"message":"Продукт обновлён"}
 except HTTPException:raise
 except Exception:db.rollback();raise HTTPException(400,"Не удалось обновить продукт")
 finally:db.close()

class RoleData(BaseModel):
 role:str
@router.patch("/users/{user_id}/role")
def change_role(user_id:int,data:RoleData,user=Depends(require_roles("администратор"))):
 allowed={"авторизованный клиент","модератор","администратор"}
 if data.role not in allowed:raise HTTPException(400,"Недопустимая роль")
 db=get_db()
 try:
  cur=db.execute("UPDATE Users SET RoleName=? WHERE UserID=?",(data.role,user_id))
  if cur.rowcount==0:raise HTTPException(404,"Пользователь не найден")
  db.commit();return {"message":"Роль пользователя обновлена"}
 except HTTPException:raise
 finally:db.close()
