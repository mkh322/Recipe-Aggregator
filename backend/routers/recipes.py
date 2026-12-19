from fastapi import APIRouter, Depends, HTTPException, Query
from ..database import get_db
from ..auth import get_current_user
from ..schemas import RecipeData, ReviewData

router=APIRouter(prefix="/api/recipes",tags=["Рецепты"])

def recipe_query(db, where="", params=(), limit=20, offset=0, user_id=None):
    sql=f'''SELECT r.RecipeID id,r.RecipeName name,r.CategoryName category,r.Description description,r.PhotoURL photo_url,r.CookingTimeMinutes cooking_time,r.Servings servings,u.Login author,
    COALESCE(rr.AverageRating,0) rating,COALESCE(rr.ReviewCount,0) review_count,
    CASE WHEN ? IS NULL THEN 0 WHEN EXISTS(SELECT 1 FROM UserFavorites f WHERE f.UserID=? AND f.RecipeID=r.RecipeID) THEN 1 ELSE 0 END is_favorite
    FROM Recipes r JOIN Users u ON u.UserID=r.AuthorUserID LEFT JOIN RecipeRatings rr ON rr.RecipeID=r.RecipeID {where}
    ORDER BY r.RecipeID DESC LIMIT ? OFFSET ?'''
    return [dict(x) for x in db.execute(sql,(user_id,user_id,*params,limit,offset)).fetchall()]

@router.get("")
def list_recipes(q:str="",category:str="",tag:str="",sort:str="new",page:int=Query(1,ge=1)):
    db=get_db()
    try:
        uid=None
        # Optional token is handled by frontend; public catalog remains available to guests.
        clauses=[]; params=[]
        if q: clauses.append("(r.RecipeName LIKE ? OR r.Description LIKE ? OR EXISTS(SELECT 1 FROM RecipeIngredients ri JOIN Ingredients i ON i.IngredientID=ri.IngredientID WHERE ri.RecipeID=r.RecipeID AND i.IngredientName LIKE ?))"); params += [f"%{q}%"]*3
        if category: clauses.append("r.CategoryName=?"); params.append(category)
        if tag: clauses.append("EXISTS(SELECT 1 FROM RecipeTags rt JOIN Tags t ON t.TagID=rt.TagID WHERE rt.RecipeID=r.RecipeID AND t.TagName=?)"); params.append(tag)
        where="WHERE "+" AND ".join(clauses) if clauses else ""
        order={"new":"r.RecipeID DESC","name":"r.RecipeName COLLATE NOCASE","rating":"rating DESC","time":"r.CookingTimeMinutes ASC"}.get(sort,"r.RecipeID DESC")
        sql=f'''SELECT r.RecipeID id,r.RecipeName name,r.CategoryName category,r.Description description,r.PhotoURL photo_url,r.CookingTimeMinutes cooking_time,r.Servings servings,u.Login author,COALESCE(rr.AverageRating,0) rating,COALESCE(rr.ReviewCount,0) review_count FROM Recipes r JOIN Users u ON u.UserID=r.AuthorUserID LEFT JOIN RecipeRatings rr ON rr.RecipeID=r.RecipeID {where} ORDER BY {order} LIMIT 20 OFFSET ?'''
        items=[dict(x) for x in db.execute(sql,(*params,(page-1)*20)).fetchall()]
        total=db.execute(f"SELECT COUNT(*) FROM Recipes r {where}",params).fetchone()[0]
        return {"items":items,"page":page,"per_page":20,"total":total,"pages":(total+19)//20}
    finally: db.close()

@router.get("/meta")
def recipe_meta():
    db=get_db()
    try:return {"categories":[x[0] for x in db.execute("SELECT DISTINCT CategoryName FROM Recipes ORDER BY CategoryName")],"tags":[x[0] for x in db.execute("SELECT TagName FROM Tags ORDER BY TagName")],"units":[dict(x) for x in db.execute("SELECT UnitID id,UnitName name FROM Units ORDER BY UnitName")]}
    finally:db.close()

@router.get("/{recipe_id}")
def get_recipe(recipe_id:int):
    db=get_db()
    try:
        r=db.execute("SELECT r.RecipeID id,r.RecipeName name,r.CategoryName category,r.Description description,r.PhotoURL photo_url,r.CookingTimeMinutes cooking_time,r.Servings servings,u.Login author,COALESCE(rr.AverageRating,0) rating,COALESCE(rr.ReviewCount,0) review_count FROM Recipes r JOIN Users u ON u.UserID=r.AuthorUserID LEFT JOIN RecipeRatings rr ON rr.RecipeID=r.RecipeID WHERE r.RecipeID=?",(recipe_id,)).fetchone()
        if not r: raise HTTPException(404,"Рецепт не найден")
        ingredients=[dict(x) for x in db.execute("SELECT i.IngredientID id,i.IngredientName name,ri.Quantity quantity,u.UnitName unit FROM RecipeIngredients ri JOIN Ingredients i ON i.IngredientID=ri.IngredientID JOIN Units u ON u.UnitID=ri.UnitID WHERE ri.RecipeID=?",(recipe_id,))]
        steps=[x[0] for x in db.execute("SELECT StepText FROM RecipeSteps WHERE RecipeID=? ORDER BY StepNumber",(recipe_id,))]
        tags=[x[0] for x in db.execute("SELECT t.TagName FROM RecipeTags rt JOIN Tags t ON t.TagID=rt.TagID WHERE rt.RecipeID=?",(recipe_id,))]
        reviews=[dict(x) for x in db.execute("SELECT v.Rating rating,v.ReviewText text,v.ReviewDate date,u.Login author FROM Reviews v JOIN Users u ON u.UserID=v.UserID WHERE v.RecipeID=? ORDER BY v.ReviewID DESC",(recipe_id,))]
        return {**dict(r),"ingredients":ingredients,"steps":steps,"tags":tags,"reviews":reviews}
    finally:db.close()

@router.post("",status_code=201)
def create_recipe(data:RecipeData,user=Depends(get_current_user)):
    db=get_db()
    try:
        cur=db.execute("INSERT INTO Recipes(RecipeName,AuthorUserID,CategoryName,Description,PhotoURL,CookingTimeMinutes,Servings) VALUES(?,?,?,?,?,?,?)",(data.name,user["UserID"],data.category,data.description,data.photo_url,data.cooking_time,data.servings)); rid=cur.lastrowid
        save_details(db,rid,data); db.commit(); return {"id":rid,"message":"Рецепт создан"}
    except HTTPException:raise
    except Exception as e:db.rollback(); raise HTTPException(400,"Не удалось сохранить рецепт. Проверьте данные.")
    finally:db.close()

def save_details(db,rid,data):
    for ing in data.ingredients:
        db.execute("INSERT OR IGNORE INTO Ingredients(IngredientName) VALUES(?)",(ing.name.strip(),))
        iid=db.execute("SELECT IngredientID FROM Ingredients WHERE IngredientName=?",(ing.name.strip(),)).fetchone()[0]
        db.execute("INSERT OR IGNORE INTO Units(UnitName) VALUES(?)",(ing.unit.strip(),))
        unit=db.execute("SELECT UnitID FROM Units WHERE UnitName=?",(ing.unit.strip(),)).fetchone()[0]
        db.execute("INSERT INTO RecipeIngredients VALUES(?,?,?,?)",(rid,iid,ing.quantity,unit))
    for i,step in enumerate(data.steps,1):
        if step.strip():db.execute("INSERT INTO RecipeSteps VALUES(?,?,?)",(rid,i,step.strip()))
    for tag in data.tags:
        db.execute("INSERT OR IGNORE INTO Tags(TagName) VALUES(?)",(tag.strip(),))
        tid=db.execute("SELECT TagID FROM Tags WHERE TagName=?",(tag.strip(),)).fetchone()[0]
        db.execute("INSERT OR IGNORE INTO RecipeTags VALUES(?,?)",(rid,tid))

@router.put("/{recipe_id}")
def update_recipe(recipe_id:int,data:RecipeData,user=Depends(get_current_user)):
    db=get_db()
    try:
        old=db.execute("SELECT AuthorUserID FROM Recipes WHERE RecipeID=?",(recipe_id,)).fetchone()
        if not old:raise HTTPException(404,"Рецепт не найден")
        if user["RoleName"]=="авторизованный клиент" and old[0]!=user["UserID"]:raise HTTPException(403,"Нельзя редактировать чужой рецепт")
        db.execute("UPDATE Recipes SET RecipeName=?,CategoryName=?,Description=?,PhotoURL=?,CookingTimeMinutes=?,Servings=? WHERE RecipeID=?",(data.name,data.category,data.description,data.photo_url,data.cooking_time,data.servings,recipe_id))
        db.execute("DELETE FROM RecipeIngredients WHERE RecipeID=?",(recipe_id,));db.execute("DELETE FROM RecipeSteps WHERE RecipeID=?",(recipe_id,));db.execute("DELETE FROM RecipeTags WHERE RecipeID=?",(recipe_id,));save_details(db,recipe_id,data);db.commit();return {"message":"Рецепт обновлён"}
    except HTTPException:raise
    except Exception:db.rollback();raise HTTPException(400,"Не удалось обновить рецепт")
    finally:db.close()

@router.delete("/{recipe_id}")
def delete_recipe(recipe_id:int,user=Depends(get_current_user)):
    db=get_db()
    try:
        old=db.execute("SELECT AuthorUserID FROM Recipes WHERE RecipeID=?",(recipe_id,)).fetchone()
        if not old:raise HTTPException(404,"Рецепт не найден")
        if user["RoleName"]=="авторизованный клиент" and old[0]!=user["UserID"]:raise HTTPException(403,"Нельзя удалить чужой рецепт")
        for table in ("RecipeIngredients","RecipeSteps","RecipeTags","Reviews","UserFavorites","ShoppingListRecipes"):db.execute(f"DELETE FROM {table} WHERE RecipeID=?",(recipe_id,))
        db.execute("DELETE FROM Recipes WHERE RecipeID=?",(recipe_id,));db.commit();return {"message":"Рецепт удалён"}
    except HTTPException:raise
    finally:db.close()

@router.post("/{recipe_id}/favorite")
def favorite(recipe_id:int,user=Depends(get_current_user)):
    db=get_db()
    try:
        if not db.execute("SELECT 1 FROM Recipes WHERE RecipeID=?",(recipe_id,)).fetchone():raise HTTPException(404,"Рецепт не найден")
        exists=db.execute("SELECT 1 FROM UserFavorites WHERE UserID=? AND RecipeID=?",(user["UserID"],recipe_id)).fetchone()
        if exists:db.execute("DELETE FROM UserFavorites WHERE UserID=? AND RecipeID=?",(user["UserID"],recipe_id)); saved=False
        else:db.execute("INSERT INTO UserFavorites VALUES(?,?)",(user["UserID"],recipe_id));saved=True
        db.commit();return {"is_favorite":saved}
    finally:db.close()

@router.post("/{recipe_id}/reviews",status_code=201)
def add_review(recipe_id:int,data:ReviewData,user=Depends(get_current_user)):
    db=get_db()
    try:
        if not db.execute("SELECT 1 FROM Recipes WHERE RecipeID=?",(recipe_id,)).fetchone():raise HTTPException(404,"Рецепт не найден")
        # Один пользователь может оставить только один отзыв на один рецепт.
        exists = db.execute("SELECT 1 FROM Reviews WHERE RecipeID=? AND UserID=?",(recipe_id,user["UserID"])).fetchone()
        if exists:
            raise HTTPException(409,"Вы уже оставляли отзыв на этот рецепт")
        db.execute("INSERT INTO Reviews(RecipeID,UserID,Rating,ReviewText,ReviewDate) VALUES(?,?,?,?,datetime('now'))",(recipe_id,user["UserID"],data.rating,data.text));db.commit();return {"message":"Отзыв добавлен"}
    except HTTPException:raise
    except Exception:db.rollback();raise HTTPException(400,"Не удалось добавить отзыв")
    finally:db.close()
