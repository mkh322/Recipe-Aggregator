from fastapi import APIRouter, Depends
from ..database import get_db
from ..auth import get_current_user

router=APIRouter(prefix="/api/profile",tags=["Личный кабинет"])
@router.get("")
def profile(user=Depends(get_current_user)):
    db=get_db();uid=user['UserID']
    try:
        recipes=[dict(x) for x in db.execute("SELECT RecipeID id,RecipeName name,CategoryName category FROM Recipes WHERE AuthorUserID=? ORDER BY RecipeID DESC",(uid,))]
        favorites=[dict(x) for x in db.execute("SELECT r.RecipeID id,r.RecipeName name,r.CategoryName category FROM UserFavorites f JOIN Recipes r ON r.RecipeID=f.RecipeID WHERE f.UserID=?",(uid,))]
        reviews=[dict(x) for x in db.execute("SELECT v.ReviewID id,v.Rating rating,v.ReviewText text,v.ReviewDate date,r.RecipeID recipe_id,r.RecipeName recipe_name FROM Reviews v JOIN Recipes r ON r.RecipeID=v.RecipeID WHERE v.UserID=? ORDER BY v.ReviewID DESC",(uid,))]
        return {"user":user,"recipes":recipes,"favorites":favorites,"reviews":reviews}
    finally:db.close()
