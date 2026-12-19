import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
import backend.database as database
from backend.main import app

@pytest.fixture
def client(tmp_path, monkeypatch):
    test_db = tmp_path / "recipes_test.sqlite3"
    shutil.copy(database.DB_PATH, test_db)
    monkeypatch.setattr(database, "DB_PATH", test_db)
    with TestClient(app) as test_client:
        yield test_client

def register(client, login):
    response = client.post("/api/register", json={
        "login": login,
        "email": f"{login}@example.test",
        "password": "secret123",
        "first_name": "Тест",
        "last_name": "Пользователь",
    })
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}

def recipe_payload(name, ingredient_name="Тестовая мука", quantity=100):
    return {
        "name": name,
        "category": "Тестовые блюда",
        "description": "Тестовый рецепт",
        "cooking_time": 15,
        "servings": 2,
        "ingredients": [{"name": ingredient_name, "quantity": quantity, "unit": "г"}],
        "steps": ["Подготовить ингредиенты", "Приготовить блюдо"],
        "tags": ["тест"],
    }

def test_guest_can_search_catalog(client):
    response = client.get("/api/recipes", params={"q": "паста"})
    assert response.status_code == 200
    assert "items" in response.json()
    assert response.json()["per_page"] == 20

def test_create_recipe_and_reject_invalid_quantity(client):
    headers = register(client, "cook_one")
    response = client.post("/api/recipes", headers=headers, json=recipe_payload("Мой рецепт"))
    assert response.status_code == 201
    recipe_id = response.json()["id"]
    assert client.get(f"/api/recipes/{recipe_id}").status_code == 200
    invalid = recipe_payload("Некорректный рецепт")
    invalid["ingredients"][0]["quantity"] = "пять"
    assert client.post("/api/recipes", headers=headers, json=invalid).status_code == 400

def test_cannot_edit_another_users_recipe(client):
    owner = register(client, "recipe_owner")
    other = register(client, "other_user")
    created = client.post("/api/recipes", headers=owner, json=recipe_payload("Чужой рецепт"))
    recipe_id = created.json()["id"]
    denied = client.put(f"/api/recipes/{recipe_id}", headers=other, json=recipe_payload("Попытка изменения"))
    assert denied.status_code == 403

def test_shopping_list_merges_same_ingredient(client):
    headers = register(client, "shopping_user")
    first = client.post("/api/recipes", headers=headers, json=recipe_payload("Первый рецепт", "Общая мука", 100)).json()["id"]
    second = client.post("/api/recipes", headers=headers, json=recipe_payload("Второй рецепт", "Общая мука", 200)).json()["id"]
    list_id = client.post("/api/shopping", headers=headers, json={"name": "Тестовый список"}).json()["id"]
    assert client.post(f"/api/shopping/{list_id}/recipes", headers=headers, json={"recipe_id": first}).status_code == 200
    assert client.post(f"/api/shopping/{list_id}/recipes", headers=headers, json={"recipe_id": second}).status_code == 200
    detail = client.get(f"/api/shopping/{list_id}", headers=headers).json()
    flour = next(item for item in detail["items"] if item["name"] == "Общая мука")
    assert flour["quantity"] == 300
    updated = client.patch(f"/api/shopping/{list_id}/items/{flour['id']}", headers=headers, json={"purchased": True, "at_home": True})
    assert updated.status_code == 200

def test_review_and_favorite(client):
    headers = register(client, "review_user")
    recipe_id = client.post("/api/recipes", headers=headers, json=recipe_payload("Рецепт для отзыва")).json()["id"]
    assert client.post(f"/api/recipes/{recipe_id}/favorite", headers=headers).status_code == 200
    assert client.post(f"/api/recipes/{recipe_id}/reviews", headers=headers, json={"rating": 5, "text": "Отлично"}).status_code == 201
