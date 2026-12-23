import os
import shutil
import subprocess
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
import backend.database as database
from backend import auth
from backend.auth import ROLE_ADMIN, ROLE_CLIENT, ROLE_MODERATOR
from backend.main import app
from itsdangerous import SignatureExpired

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

def register_as(client, login, role):
    headers = register(client, login)
    db = database.get_db()
    try:
        db.execute("UPDATE Users SET RoleName=? WHERE Login=?", (role, login))
        db.commit()
    finally:
        db.close()
    return headers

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
    denied_delete = client.delete(f"/api/recipes/{recipe_id}", headers=other)
    assert denied_delete.status_code == 403
    assert client.get(f"/api/recipes/{recipe_id}").json()["name"] == "Чужой рецепт"

def test_admin_can_crud_recipes_and_dictionary_records(client):
    admin = register_as(client, "recipe_admin", "администратор")
    owner = register(client, "recipe_owner_for_admin")

    assert client.get("/api/admin/recipes", headers=owner).status_code == 403

    created = client.post("/api/recipes", headers=owner, json=recipe_payload("Рецепт владельца"))
    recipe_id = created.json()["id"]
    assert client.get("/api/admin/recipes", headers=admin).status_code == 200
    assert client.get(f"/api/admin/recipes/{recipe_id}", headers=admin).status_code == 200

    updated = recipe_payload("Рецепт изменён администратором")
    assert client.put(f"/api/admin/recipes/{recipe_id}", headers=admin, json=updated).status_code == 200
    assert client.get(f"/api/recipes/{recipe_id}").json()["name"] == updated["name"]

    admin_created = client.post("/api/admin/recipes", headers=admin, json=recipe_payload("Рецепт администратора"))
    assert admin_created.status_code == 201
    admin_recipe_id = admin_created.json()["id"]
    assert client.delete(f"/api/admin/recipes/{admin_recipe_id}", headers=admin).status_code == 200
    assert client.get(f"/api/recipes/{admin_recipe_id}").status_code == 404

    dictionary_name = "Административный продукт"
    added = client.post("/api/admin/ingredients", headers=admin, json={"name": dictionary_name, "category": "Тест"})
    assert added.status_code == 201
    ingredients = client.get("/api/admin/ingredients", headers=admin).json()
    ingredient_id = next(item["id"] for item in ingredients if item["name"] == dictionary_name)
    assert client.put(f"/api/admin/ingredients/{ingredient_id}", headers=admin, json={"name": dictionary_name + " обновлён", "category": "Тест 2"}).status_code == 200
    assert client.delete(f"/api/admin/ingredients/{ingredient_id}", headers=admin).status_code == 200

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


@pytest.mark.parametrize("path", ["/api/me", "/api/shopping", "/api/profile", "/api/admin/users"])
def test_protected_endpoints_require_authentication(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("payload", [{"uid": "not-a-number"}, {"uid": None}, {"other": 1}, ["uid", 1]])
def test_malformed_token_returns_401(client, payload):
    token = auth.serializer.dumps(payload)
    response = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_expired_token_returns_401(client, monkeypatch):
    class ExpiredSerializer:
        @staticmethod
        def loads(*args, **kwargs):
            raise SignatureExpired("expired")

    monkeypatch.setattr(auth, "serializer", ExpiredSerializer())
    response = client.get("/api/me", headers={"Authorization": "Bearer expired-token"})
    assert response.status_code == 401


def test_role_boundaries_and_moderator_recipe_moderation(client):
    admin = register_as(client, "role_admin", ROLE_ADMIN)
    moderator = register_as(client, "role_moderator", ROLE_MODERATOR)
    regular = register(client, "role_client")
    regular_id = client.get("/api/me", headers=regular).json()["UserID"]

    assert client.get("/api/admin/recipes", headers=moderator).status_code == 403
    assert client.get("/api/admin/users", headers=moderator).status_code == 403
    assert client.get("/api/admin/ingredients", headers=moderator).status_code == 403
    assert client.patch(f"/api/admin/users/{regular_id}/role", headers=moderator, json={"role": ROLE_ADMIN}).status_code == 403
    assert client.patch(f"/api/admin/users/{regular_id}/role", headers=regular, json={"role": ROLE_MODERATOR}).status_code == 403

    owner = register(client, "moderated_recipe_owner")
    recipe_id = client.post("/api/recipes", headers=owner, json=recipe_payload("Рецепт до модерации")).json()["id"]
    moderated = client.put(f"/api/recipes/{recipe_id}", headers=moderator, json=recipe_payload("Рецепт после модерации"))
    assert moderated.status_code == 200
    assert client.get(f"/api/recipes/{recipe_id}").json()["name"] == "Рецепт после модерации"

    assert client.patch(f"/api/admin/users/{regular_id}/role", headers=admin, json={"role": "неизвестная роль"}).status_code == 400
    assert client.patch(f"/api/admin/users/{regular_id}/role", headers=admin, json={"role": ROLE_MODERATOR}).status_code == 200


def test_last_administrator_cannot_be_demoted(client):
    admin = register_as(client, "last_admin_candidate", ROLE_ADMIN)
    last_admin_id = client.get("/api/me", headers=admin).json()["UserID"]
    db = database.get_db()
    try:
        existing_admin_id = db.execute("SELECT UserID FROM Users WHERE RoleName=? AND UserID<>? ORDER BY UserID LIMIT 1", (ROLE_ADMIN, last_admin_id)).fetchone()[0]
    finally:
        db.close()

    assert client.patch(f"/api/admin/users/{existing_admin_id}/role", headers=admin, json={"role": ROLE_CLIENT}).status_code == 200
    blocked = client.patch(f"/api/admin/users/{last_admin_id}/role", headers=admin, json={"role": ROLE_CLIENT})
    assert blocked.status_code == 400

    db = database.get_db()
    try:
        assert db.execute("SELECT RoleName FROM Users WHERE UserID=?", (last_admin_id,)).fetchone()[0] == ROLE_ADMIN
    finally:
        db.close()


def test_user_cannot_access_or_modify_foreign_shopping_list(client):
    owner = register(client, "shopping_owner_isolated")
    other = register(client, "shopping_other_isolated")
    recipe_id = client.post("/api/recipes", headers=owner, json=recipe_payload("Рецепт для чужого списка")).json()["id"]
    list_id = client.post("/api/shopping", headers=owner, json={"name": "Приватный список"}).json()["id"]
    assert client.post(f"/api/shopping/{list_id}/recipes", headers=owner, json={"recipe_id": recipe_id}).status_code == 200
    detail = client.get(f"/api/shopping/{list_id}", headers=owner).json()
    ingredient_id = detail["items"][0]["id"]

    assert client.get(f"/api/shopping/{list_id}", headers=other).status_code == 404
    assert client.patch(f"/api/shopping/{list_id}/items/{ingredient_id}", headers=other, json={"purchased": True}).status_code == 404
    assert client.delete(f"/api/shopping/{list_id}", headers=other).status_code == 404
    assert client.get(f"/api/shopping/{list_id}", headers=owner).status_code == 200


def _run_auth_import(environment=None, secret_marker=None, app_environment=None):
    env = os.environ.copy()
    for key in ("RECIPE_ENV", "APP_ENV", "RECIPE_SECRET"):
        env.pop(key, None)
    if environment is not None:
        env["RECIPE_ENV"] = environment
    if app_environment is not None:
        env["APP_ENV"] = app_environment
    if secret_marker is not None:
        env["RECIPE_SECRET"] = secret_marker
    return subprocess.run(
        [sys.executable, "-c", "import backend.auth"],
        cwd=Path(__file__).parents[1],
        env=env,
        capture_output=True,
        text=True,
    )


def test_production_secret_configuration():
    missing = _run_auth_import("production")
    assert missing.returncode != 0
    assert "RECIPE_SECRET" in missing.stderr
    assert "CHANGE-THIS-SECRET-BEFORE-DEPLOYMENT" not in missing.stderr

    default = _run_auth_import("production", "CHANGE-THIS-SECRET-BEFORE-DEPLOYMENT")
    assert default.returncode != 0

    weak = _run_auth_import("production", "short-secret")
    assert weak.returncode != 0

    valid = _run_auth_import("production", "test-production-secret-that-is-not-default")
    assert valid.returncode == 0, valid.stderr

    app_env_valid = _run_auth_import(None, "test-production-secret-that-is-not-default", "production")
    assert app_env_valid.returncode == 0, app_env_valid.stderr

    conflicting = _run_auth_import("development", "test-production-secret-that-is-not-default", "production")
    assert conflicting.returncode != 0

    local = _run_auth_import("development")
    assert local.returncode == 0, local.stderr


def test_unknown_role_is_not_authorized(client):
    headers = register(client, "unknown_role_user")
    user_id = client.get("/api/me", headers=headers).json()["UserID"]
    db = database.get_db()
    try:
        db.execute("UPDATE Users SET RoleName=? WHERE UserID=?", ("неизвестная роль", user_id))
        db.commit()
    finally:
        db.close()

    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.get("/api/shopping", headers=headers).status_code == 401


def test_unknown_api_returns_json_404_without_breaking_frontend_routes(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"detail": "API route not found"}

    frontend_route = client.get("/some-frontend-route")
    assert frontend_route.status_code == 200
    assert "text/html" in frontend_route.headers.get("content-type", "")


def test_cors_uses_explicit_local_origins(client):
    allowed = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:8000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:8000"

    blocked = client.options(
        "/api/health",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers
