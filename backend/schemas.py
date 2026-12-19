from pydantic import BaseModel, Field, field_validator
import re

class RegisterData(BaseModel):
    login: str = Field(min_length=3, max_length=40)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    middle_name: str | None = Field(default=None, max_length=60)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Некорректный адрес электронной почты")
        return value

class LoginData(BaseModel):
    login: str
    password: str

class IngredientData(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    quantity: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=40)

class RecipeData(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    category: str = Field(min_length=1, max_length=80)
    description: str = ""
    photo_url: str | None = None
    cooking_time: int = Field(default=0, ge=0, le=1440)
    servings: int = Field(default=1, ge=1, le=100)
    ingredients: list[IngredientData] = []
    steps: list[str] = []
    tags: list[str] = []

class ReviewData(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=2000)

class ListData(BaseModel):
    name: str = Field(min_length=1, max_length=100)

class AddRecipeToList(BaseModel):
    recipe_id: int
