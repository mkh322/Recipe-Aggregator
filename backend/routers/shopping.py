from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from ..database import get_db
from ..auth import get_current_user
from ..schemas import ListData, AddRecipeToList

router=APIRouter(prefix="/api/shopping",tags=["Списки покупок"])
class ItemState(BaseModel):
    purchased: bool | None = None
    at_home: bool | None = None

@router.get("")
def get_lists(user=Depends(get_current_user)):
    db=get_db()
    try:
        lists=[dict(x) for x in db.execute("SELECT ShoppingListID id,ListName name,CreationDate created_at FROM ShoppingLists WHERE OwnerUserID=? ORDER BY ShoppingListID DESC",(user['UserID'],))]
        for item in lists:item['items_count']=db.execute("SELECT COUNT(*) FROM ShoppingListItems WHERE ShoppingListID=?",(item['id'],)).fetchone()[0]
        return lists
    finally:db.close()

@router.post("",status_code=201)
def create_list(data:ListData,user=Depends(get_current_user)):
    db=get_db()
    try:
        cur=db.execute("INSERT INTO ShoppingLists(ListName,OwnerUserID,CreationDate) VALUES(?,?,datetime('now'))",(data.name,user['UserID']));db.commit();return {"id":cur.lastrowid,"name":data.name}
    except Exception:db.rollback();raise HTTPException(400,"Не удалось создать список")
    finally:db.close()

@router.get("/{list_id}")
def list_detail(list_id:int,user=Depends(get_current_user)):
    db=get_db()
    try:
        row=db.execute("SELECT ShoppingListID id,ListName name,CreationDate created_at FROM ShoppingLists WHERE ShoppingListID=? AND OwnerUserID=?",(list_id,user['UserID'])).fetchone()
        if not row:raise HTTPException(404,"Список не найден")
        items=[dict(x) for x in db.execute("SELECT i.IngredientID id,i.IngredientName name,s.Quantity quantity,u.UnitName unit,s.IsPurchased purchased,s.IsAtHome at_home FROM ShoppingListItems s JOIN Ingredients i ON i.IngredientID=s.IngredientID JOIN Units u ON u.UnitID=s.UnitID WHERE s.ShoppingListID=? ORDER BY i.IngredientName",(list_id,))]
        recipes=[dict(x) for x in db.execute("SELECT r.RecipeID id,r.RecipeName name FROM ShoppingListRecipes sr JOIN Recipes r ON r.RecipeID=sr.RecipeID WHERE sr.ShoppingListID=?",(list_id,))]
        return {**dict(row),"items":items,"recipes":recipes}
    finally:db.close()

@router.post("/{list_id}/recipes")
def add_recipe(list_id:int,data:AddRecipeToList,user=Depends(get_current_user)):
    db=get_db()
    try:
        if not db.execute("SELECT 1 FROM ShoppingLists WHERE ShoppingListID=? AND OwnerUserID=?",(list_id,user['UserID'])).fetchone():raise HTTPException(404,"Список не найден")
        if not db.execute("SELECT 1 FROM Recipes WHERE RecipeID=?",(data.recipe_id,)).fetchone():raise HTTPException(404,"Рецепт не найден")
        db.execute("INSERT OR IGNORE INTO ShoppingListRecipes VALUES(?,?)",(list_id,data.recipe_id))
        # Merge identical ingredients; quantities are summed. Existing status flags are preserved.
        for x in db.execute("SELECT IngredientID,Quantity,UnitID FROM RecipeIngredients WHERE RecipeID=?",(data.recipe_id,)).fetchall():
            old=db.execute("SELECT Quantity,UnitID FROM ShoppingListItems WHERE ShoppingListID=? AND IngredientID=?",(list_id,x['IngredientID'])).fetchone()
            if old and old['UnitID']==x['UnitID']:
                db.execute("UPDATE ShoppingListItems SET Quantity=Quantity+? WHERE ShoppingListID=? AND IngredientID=?",(x['Quantity'],list_id,x['IngredientID']))
            elif old:
                # Preserve both quantities by reporting the incompatible unit rather than silently mixing units.
                raise HTTPException(400,"Для одного продукта используются разные единицы измерения")
            else:db.execute("INSERT INTO ShoppingListItems VALUES(?,?,?,?,0,0)",(list_id,x['IngredientID'],x['Quantity'],x['UnitID']))
        db.commit();return {"message":"Ингредиенты рецепта добавлены в список"}
    except HTTPException:db.rollback();raise
    except Exception:db.rollback();raise HTTPException(400,"Не удалось добавить рецепт")
    finally:db.close()

@router.patch("/{list_id}/items/{ingredient_id}")
def update_item(list_id:int,ingredient_id:int,data:ItemState,user=Depends(get_current_user)):
    db=get_db()
    try:
        if not db.execute("SELECT 1 FROM ShoppingLists WHERE ShoppingListID=? AND OwnerUserID=?",(list_id,user['UserID'])).fetchone():raise HTTPException(404,"Список не найден")
        sets=[];params=[]
        if data.purchased is not None:sets.append("IsPurchased=?");params.append(int(data.purchased))
        if data.at_home is not None:sets.append("IsAtHome=?");params.append(int(data.at_home))
        if not sets:raise HTTPException(400,"Не указано, что изменить")
        cur=db.execute(f"UPDATE ShoppingListItems SET {', '.join(sets)} WHERE ShoppingListID=? AND IngredientID=?",(*params,list_id,ingredient_id))
        if cur.rowcount==0:raise HTTPException(404,"Продукт не найден")
        db.commit();return {"message":"Позиция обновлена"}
    finally:db.close()

@router.delete("/{list_id}")
def delete_list(list_id:int,user=Depends(get_current_user)):
    db=get_db()
    try:
        if not db.execute("SELECT 1 FROM ShoppingLists WHERE ShoppingListID=? AND OwnerUserID=?",(list_id,user['UserID'])).fetchone():raise HTTPException(404,"Список не найден")
        db.execute("DELETE FROM ShoppingListItems WHERE ShoppingListID=?",(list_id,));db.execute("DELETE FROM ShoppingListRecipes WHERE ShoppingListID=?",(list_id,));db.execute("DELETE FROM ShoppingLists WHERE ShoppingListID=?",(list_id,));db.commit();return {"message":"Список удалён"}
    finally:db.close()
