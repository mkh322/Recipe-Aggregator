"""Проверка и инициализация SQLite-базы проекта.
Готовая база из комплекта поставки сохраняется без пересоздания.
"""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "database" / "recipes.sqlite3"
REQUIRED = {"Users", "Recipes", "Ingredients", "Units", "RecipeIngredients", "RecipeSteps", "Tags", "RecipeTags", "Reviews", "ShoppingLists", "ShoppingListRecipes", "ShoppingListItems", "UserPantry", "UserFavorites"}

def main():
    if not DB.exists():
        raise SystemExit(f"Не найдена готовая база: {DB}. Восстановите database/recipes.sqlite3 из комплекта поставки.")
    con = sqlite3.connect(DB)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        existing = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = REQUIRED - existing
        if missing:
            raise SystemExit("В базе отсутствуют таблицы: " + ", ".join(sorted(missing)))
        # Миграция отзывов: оставляем самый новый отзыв каждого пользователя
        # на каждый рецепт и запрещаем создавать дубликаты в дальнейшем.
        con.execute("""DELETE FROM Reviews
            WHERE ReviewID NOT IN (
                SELECT MAX(ReviewID) FROM Reviews GROUP BY RecipeID, UserID
            )""")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS UX_Reviews_Recipe_User ON Reviews(RecipeID, UserID)")
        con.commit()
        fk_errors = con.execute("PRAGMA foreign_key_check").fetchall()
        if fk_errors:
            print(f"Внимание: обнаружено нарушений внешних ключей: {len(fk_errors)}")
        print(f"База готова: {DB}")
        print(f"Таблиц проверено: {len(REQUIRED)}; рецептов: {con.execute('SELECT COUNT(*) FROM Recipes').fetchone()[0]}")
    finally:
        con.close()

if __name__ == "__main__":
    main()
