#!/usr/bin/env python3
"""Import the four source XLSX files into a 14-table SQLite database."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import posixpath
import re
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
import zipfile

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE Users (
 UserID INTEGER PRIMARY KEY, Login TEXT NOT NULL UNIQUE COLLATE NOCASE,
 Email TEXT NOT NULL UNIQUE COLLATE NOCASE, PasswordHash TEXT NOT NULL,
 LastName TEXT NOT NULL, FirstName TEXT NOT NULL, MiddleName TEXT,
 RoleName TEXT NOT NULL, RegistrationDate TEXT NOT NULL
);
CREATE TABLE Recipes (
 RecipeID INTEGER PRIMARY KEY, RecipeName TEXT NOT NULL,
 AuthorUserID INTEGER NOT NULL REFERENCES Users(UserID),
 CategoryName TEXT NOT NULL, Description TEXT, PhotoURL TEXT,
 CookingTimeMinutes INTEGER CHECK(CookingTimeMinutes >= 0),
 Servings INTEGER CHECK(Servings > 0), UNIQUE(RecipeName, AuthorUserID)
);
CREATE TABLE Ingredients (
 IngredientID INTEGER PRIMARY KEY, IngredientName TEXT NOT NULL UNIQUE,
 ProductCategoryName TEXT
);
CREATE TABLE Units (UnitID INTEGER PRIMARY KEY, UnitName TEXT NOT NULL UNIQUE);
CREATE TABLE RecipeIngredients (
 RecipeID INTEGER NOT NULL REFERENCES Recipes(RecipeID),
 IngredientID INTEGER NOT NULL REFERENCES Ingredients(IngredientID),
 Quantity REAL NOT NULL CHECK(Quantity > 0),
 UnitID INTEGER NOT NULL REFERENCES Units(UnitID),
 PRIMARY KEY(RecipeID, IngredientID)
);
CREATE TABLE RecipeSteps (
 RecipeID INTEGER NOT NULL REFERENCES Recipes(RecipeID),
 StepNumber INTEGER NOT NULL CHECK(StepNumber > 0), StepText TEXT NOT NULL,
 PRIMARY KEY(RecipeID, StepNumber)
);
CREATE TABLE Tags (TagID INTEGER PRIMARY KEY, TagName TEXT NOT NULL UNIQUE);
CREATE TABLE RecipeTags (
 RecipeID INTEGER NOT NULL REFERENCES Recipes(RecipeID),
 TagID INTEGER NOT NULL REFERENCES Tags(TagID), PRIMARY KEY(RecipeID, TagID)
);
CREATE TABLE Reviews (
 ReviewID INTEGER PRIMARY KEY, RecipeID INTEGER NOT NULL REFERENCES Recipes(RecipeID),
 UserID INTEGER NOT NULL REFERENCES Users(UserID),
 Rating INTEGER NOT NULL CHECK(Rating BETWEEN 1 AND 5),
 ReviewText TEXT, ReviewDate TEXT NOT NULL
);
CREATE TABLE ShoppingLists (
 ShoppingListID INTEGER PRIMARY KEY, ListName TEXT NOT NULL,
 OwnerUserID INTEGER NOT NULL REFERENCES Users(UserID), CreationDate TEXT NOT NULL,
 UNIQUE(ListName, OwnerUserID, CreationDate)
);
CREATE TABLE ShoppingListRecipes (
 ShoppingListID INTEGER NOT NULL REFERENCES ShoppingLists(ShoppingListID),
 RecipeID INTEGER NOT NULL REFERENCES Recipes(RecipeID),
 PRIMARY KEY(ShoppingListID, RecipeID)
);
CREATE TABLE ShoppingListItems (
 ShoppingListID INTEGER NOT NULL REFERENCES ShoppingLists(ShoppingListID),
 IngredientID INTEGER NOT NULL REFERENCES Ingredients(IngredientID),
 Quantity REAL NOT NULL CHECK(Quantity > 0), UnitID INTEGER NOT NULL REFERENCES Units(UnitID),
 IsPurchased INTEGER NOT NULL CHECK(IsPurchased IN (0,1)),
 IsAtHome INTEGER NOT NULL CHECK(IsAtHome IN (0,1)),
 PRIMARY KEY(ShoppingListID, IngredientID)
);
CREATE TABLE UserPantry (
 UserID INTEGER NOT NULL REFERENCES Users(UserID),
 IngredientID INTEGER NOT NULL REFERENCES Ingredients(IngredientID),
 Quantity REAL NOT NULL CHECK(Quantity >= 0), UnitID INTEGER NOT NULL REFERENCES Units(UnitID),
 PRIMARY KEY(UserID, IngredientID)
);
CREATE TABLE UserFavorites (
 UserID INTEGER NOT NULL REFERENCES Users(UserID),
 RecipeID INTEGER NOT NULL REFERENCES Recipes(RecipeID), PRIMARY KEY(UserID, RecipeID)
);
CREATE VIEW RecipeRatings AS
 SELECT r.RecipeID, r.RecipeName, COUNT(v.ReviewID) AS ReviewCount,
        AVG(v.Rating) AS AverageRating
 FROM Recipes r LEFT JOIN Reviews v ON v.RecipeID = r.RecipeID
 GROUP BY r.RecipeID, r.RecipeName;
"""

HEADERS = {
    "Recipes": ["Название рецепта", "Автор (логин / ФИО)", "Категория", "Теги",
                "Описание", "Ссылка на фото", "Время готовки (мин)", "Порции",
                "Ингредиенты (Продукт - Количество - Ед. изм. - Категория продукта)",
                "Шаги приготовления (№: текст)", "Средний рейтинг"],
    "Reviews": ["ID отзыва", "Рецепт", "Автор рецепта", "Пользователь (логин)",
                "Email пользователя", "Оценка (1-5)", "Текст отзыва", "Дата и время отзыва"],
    "Shopping_Lists": ["Название списка", "Владелец (логин)", "Дата создания",
                       "Связанные рецепты", "Продукт", "Категория продукта",
                       "Требуемое количество", "Ед. изм.", "Статус: Куплено", "Статус: Есть дома"],
    "Users": ["Логин", "Email", "Пароль (хэш)", "ФИО", "Роль", "Дата регистрации",
              "Избранные рецепты", "Продукты дома (название: кол-во ед.)"],
}


def norm(value):
    return " ".join(str(value).split()).casefold()


def read_sheet_values(filename, sheet_name):
    """Read values from the named worksheet using the XLSX standard library parts."""
    with zipfile.ZipFile(filename) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.findall(".//m:t", NS))
                      for si in root.findall("m:si", NS)]
        book = ET.fromstring(archive.read("xl/workbook.xml"))
        props = book.find("m:workbookPr", NS)
        if props is not None and props.get("date1904") in ("1", "true"):
            raise ValueError(f"{filename.name}: date1904 workbooks are not supported")
        sheet = next((s for s in book.findall("m:sheets/m:sheet", NS)
                      if s.get("name") == sheet_name), None)
        if sheet is None:
            raise ValueError(f"{filename.name}: worksheet {sheet_name} not found")
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels
                      if r.get("Id") == sheet.get("{" + NS["r"] + "}id"))
        target = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
        root = ET.fromstring(archive.read(target))
        rows = []
        for row in root.findall("m:sheetData/m:row", NS):
            cells = {}
            for cell in row.findall("m:c", NS):
                col = re.match(r"[A-Z]+", cell.get("r", "")).group()
                node = cell.find("m:v", NS)
                value = node.text if node is not None else None
                typ = cell.get("t")
                if typ == "s" and value is not None:
                    value = shared[int(value)]
                elif typ == "inlineStr":
                    value = "".join(t.text or "" for t in cell.findall(".//m:t", NS))
                elif typ == "e":
                    raise ValueError(f"{filename.name}: Excel error at {cell.get('r')}")
                elif typ == "b" and value is not None:
                    value = bool(int(value))
                elif value is not None and typ not in ("str", "s"):
                    try:
                        value = float(value) if any(c in value for c in ".eE") else int(value)
                    except ValueError:
                        pass
                if value is not None:
                    cells[col] = value
            if cells:
                rows.append((int(row.get("r", len(rows) + 1)), cells))
        if not rows:
            raise ValueError(f"{filename.name}: empty sheet")
        return rows


def read_xlsx(filename, sheet_name):
    rows = read_sheet_values(filename, sheet_name)
    headers = rows[0][1]
    expected = HEADERS["Shopping_Lists" if sheet_name == "ShoppingLists" else sheet_name]
    columns = [chr(65 + i) for i in range(len(expected))]
    if [headers.get(c) for c in columns] != expected:
        raise ValueError(f"{filename.name}: unexpected headers in {sheet_name}")
    return [(n, [cells.get(c) for c in columns]) for n, cells in rows[1:]]


def pieces(value):
    return [p.strip() for p in str(value or "").split(";") if p.strip()]


def as_date(value, timestamp=False):
    if isinstance(value, (int, float)):
        parsed = dt.datetime(1899, 12, 30) + dt.timedelta(days=value)
    else:
        parsed = dt.datetime.fromisoformat(str(value).strip())
    return parsed.isoformat(sep=" ") if timestamp else parsed.date().isoformat()


def distinct(rows, key_fn, label):
    seen = {}
    for number, row in rows:
        key = key_fn(row)
        if key in seen:
            if seen[key] != row:
                raise ValueError(f"{label} row {number}: conflicting duplicate")
            continue
        seen[key] = row
        yield number, row


def import_data(connection, files):
    source = {name: read_xlsx(files[name], name.replace("_", "")) for name in HEADERS}
    users, recipes, ingredients, units, tags = {}, {}, {}, {}, {}
    ingredient_categories = {}
    unresolved = []
    original_ratings = {}

    def insert(table, columns, values):
        marks = ",".join("?" for _ in values)
        connection.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({marks})", values)

    def lookup(mapping, value, label):
        if norm(value) not in mapping:
            raise ValueError(f"Unknown {label}: {value}")
        return mapping[norm(value)]

    def unit(name):
        k = norm(name)
        if not k:
            raise ValueError("Empty unit")
        if k not in units:
            uid = len(units) + 1
            insert("Units", ["UnitID", "UnitName"], [uid, str(name).strip()])
            units[k] = uid
        return units[k]

    def ingredient(name, category=None):
        k = norm(name)
        if not k:
            raise ValueError("Empty ingredient")
        if k in ingredients:
            old = ingredient_categories[k]
            if category and old and norm(old) != norm(category):
                raise ValueError(f"Conflicting product categories: {name}")
            if category and not old:
                connection.execute("UPDATE Ingredients SET ProductCategoryName=? WHERE IngredientID=?",
                                   (category, ingredients[k]))
                ingredient_categories[k] = category
            return ingredients[k]
        iid = len(ingredients) + 1
        insert("Ingredients", ["IngredientID", "IngredientName", "ProductCategoryName"],
               [iid, str(name).strip(), category or None])
        ingredients[k], ingredient_categories[k] = iid, category
        return iid

    def tag(name):
        k = norm(name)
        if k not in tags:
            tid = len(tags) + 1
            insert("Tags", ["TagID", "TagName"], [tid, name.strip()])
            tags[k] = tid
        return tags[k]

    for n, r in distinct(source["Users"], lambda x: norm(x[0]), "Users"):
        login, email, password, full_name, role, registered, _, _ = r
        names = str(full_name).split()
        if len(names) not in (2, 3):
            raise ValueError(f"Users row {n}: expected surname, first name and optional patronymic")
        uid = len(users) + 1
        insert("Users", ["UserID", "Login", "Email", "PasswordHash", "LastName", "FirstName",
                         "MiddleName", "RoleName", "RegistrationDate"],
               [uid, login, email, password, names[0], names[1],
                names[2] if len(names) == 3 else None, role, as_date(registered)])
        users[norm(login)] = uid

    for n, r in distinct(source["Recipes"], lambda x: norm(x[0]), "Recipes"):
        name, author, category, tag_text, description, photo, minutes, servings, items, steps, avg = r
        match = re.fullmatch(r"(.+?)\s*\((.+)\)", str(author).strip())
        if not match:
            raise ValueError(f"Recipes row {n}: invalid author")
        uid = lookup(users, match[1].strip(), "author")
        source_user = next(row for _, row in source["Users"] if norm(row[0]) == norm(match[1]))
        if norm(source_user[3]) != norm(match[2]):
            raise ValueError(f"Recipes row {n}: author name mismatch")
        rid = len(recipes) + 1
        insert("Recipes", ["RecipeID", "RecipeName", "AuthorUserID", "CategoryName", "Description",
                           "PhotoURL", "CookingTimeMinutes", "Servings"],
               [rid, name, uid, category, description, photo, minutes, servings])
        recipes[norm(name)] = rid
        original_ratings[rid] = (name, avg)
        for tid in dict.fromkeys(tag(t.strip()) for t in str(tag_text or "").split(",") if t.strip()):
            insert("RecipeTags", ["RecipeID", "TagID"], [rid, tid])
        seen_items = {}
        for item in pieces(items):
            parts = [p.strip() for p in item.split(" - ")]
            if len(parts) != 4:
                raise ValueError(f"Recipes row {n}: invalid ingredient format")
            iid, qty, uid_unit = ingredient(parts[0], parts[3]), float(parts[1]), unit(parts[2])
            value = (qty, uid_unit)
            if iid in seen_items:
                if seen_items[iid] != value:
                    raise ValueError(f"Recipes row {n}: conflicting ingredient")
                continue
            seen_items[iid] = value
            insert("RecipeIngredients", ["RecipeID", "IngredientID", "Quantity", "UnitID"],
                   [rid, iid, qty, uid_unit])
        for step in re.split(r";\s*(?=\d+:\s*)", str(steps)):
            m = re.fullmatch(r"\s*(\d+):\s*([\s\S]+)", step)
            if not m:
                raise ValueError(f"Recipes row {n}: invalid step")
            insert("RecipeSteps", ["RecipeID", "StepNumber", "StepText"], [rid, int(m[1]), m[2].strip()])

    for n, r in distinct(source["Reviews"], lambda x: x[0], "Reviews"):
        review_id, name, author, login, email, rating, text, when = r
        rid, uid = lookup(recipes, name, "review recipe"), lookup(users, login, "review user")
        author_id = connection.execute("SELECT AuthorUserID FROM Recipes WHERE RecipeID=?", (rid,)).fetchone()[0]
        user_email = connection.execute("SELECT Email FROM Users WHERE UserID=?", (uid,)).fetchone()[0]
        if lookup(users, author, "review recipe author") != author_id or norm(email) != norm(user_email):
            raise ValueError(f"Reviews row {n}: author or email mismatch")
        insert("Reviews", ["ReviewID", "RecipeID", "UserID", "Rating", "ReviewText", "ReviewDate"],
               [review_id, rid, uid, rating, text, as_date(when, True)])

    lists, list_items = {}, {}
    for n, r in source["Shopping_Lists"]:
        name, login, created, linked, product, category, qty, measure, purchased, at_home = r
        owner = lookup(users, login, "list owner")
        created = as_date(created)
        key = (norm(name), owner, created)
        linked_ids = frozenset(lookup(recipes, x, "list recipe") for x in pieces(linked))
        if key not in lists:
            lid = len(lists) + 1
            lists[key] = (lid, linked_ids)
            insert("ShoppingLists", ["ShoppingListID", "ListName", "OwnerUserID", "CreationDate"],
                   [lid, name, owner, created])
            for rid in sorted(linked_ids):
                insert("ShoppingListRecipes", ["ShoppingListID", "RecipeID"], [lid, rid])
        lid, previous_ids = lists[key]
        if linked_ids != previous_ids:
            raise ValueError(f"Shopping_Lists row {n}: inconsistent linked recipes")
        if purchased not in ("Да", "Нет") or at_home not in ("Да", "Нет"):
            raise ValueError(f"Shopping_Lists row {n}: invalid status")
        iid = ingredient(product, category)
        values = (float(qty), unit(measure), int(purchased == "Да"), int(at_home == "Да"))
        ikey = (lid, iid)
        if ikey in list_items:
            if list_items[ikey] != values:
                raise ValueError(f"Shopping_Lists row {n}: conflicting product")
            continue
        list_items[ikey] = values
        insert("ShoppingListItems", ["ShoppingListID", "IngredientID", "Quantity", "UnitID",
                                     "IsPurchased", "IsAtHome"], [lid, iid, *values])

    pantry = {}
    favorites = set()
    for n, r in distinct(source["Users"], lambda x: norm(x[0]), "Users"):
        uid = lookup(users, r[0], "user")
        for name in pieces(r[6]):
            rid = recipes.get(norm(name))
            if rid is None:
                unresolved.append({"user_id": uid, "recipe_name": name, "source_row": n})
            elif (uid, rid) not in favorites:
                favorites.add((uid, rid))
                insert("UserFavorites", ["UserID", "RecipeID"], [uid, rid])
        for item in pieces(r[7]):
            m = re.fullmatch(r"(.+?):\s*(\d+(?:[.,]\d+)?)\s*(.+)", item)
            if not m:
                raise ValueError(f"Users row {n}: invalid pantry item")
            iid = ingredient(m[1].strip())
            values = (float(m[2].replace(",", ".")), unit(m[3].strip()))
            if (uid, iid) in pantry:
                if pantry[uid, iid] != values:
                    raise ValueError(f"Users row {n}: conflicting pantry item")
                continue
            pantry[uid, iid] = values
            insert("UserPantry", ["UserID", "IngredientID", "Quantity", "UnitID"], [uid, iid, *values])

    rating_differences = []
    for rid, (name, source_avg) in original_ratings.items():
        count, average = connection.execute(
            "SELECT COUNT(*), AVG(Rating) FROM Reviews WHERE RecipeID=?", (rid,)).fetchone()
        if average is None or source_avg is None or abs(float(source_avg) - average) > 1e-9:
            rating_differences.append({"recipe_id": rid, "recipe_name": name,
                                       "source_average": source_avg, "review_count": count,
                                       "calculated_average": average})
    tables = [r[0] for r in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    counts = {name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in tables}
    return {"table_counts": counts, "unresolved_favorites": unresolved,
            "rating_differences": rating_differences,
            "ingredients_without_category": connection.execute(
                "SELECT COUNT(*) FROM Ingredients WHERE ProductCategoryName IS NULL").fetchone()[0]}


TABLE_ORDER = [
    "Users", "Ingredients", "Units", "Recipes", "Tags", "RecipeIngredients",
    "RecipeSteps", "RecipeTags", "Reviews", "ShoppingLists", "ShoppingListRecipes",
    "ShoppingListItems", "UserPantry", "UserFavorites",
]
DATE_FIELDS = {"RegistrationDate", "CreationDate", "ReviewDate"}


def import_normalized(connection, filename):
    """Rebuild the database from the 14 data sheets of the normalized workbook."""
    counts = {}
    for table in TABLE_ORDER:
        info = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        names = [c[1] for c in info]
        rows = read_sheet_values(filename, table)
        columns = [chr(65 + i) for i in range(len(names))]
        if [rows[0][1].get(c) for c in columns] != names:
            raise ValueError(f"{table}: headers must match the database schema")
        if any(c not in columns and v not in (None, "") for c, v in rows[0][1].items()):
            raise ValueError(f"{table}: unexpected extra columns")
        marks = ",".join("?" for _ in names)
        sql = f'INSERT INTO "{table}" ({",".join(names)}) VALUES ({marks})'
        count = 0
        for number, cells in rows[1:]:
            values = []
            for col, field in zip(columns, info):
                name, typ, required = field[1], field[2], bool(field[3] or field[5])
                value = cells.get(col)
                if value in (None, ""):
                    if required:
                        raise ValueError(f"{table} row {number}: missing {name}")
                    value = None
                elif name in DATE_FIELDS:
                    if isinstance(value, (int, float)):
                        value = dt.datetime(1899, 12, 30) + dt.timedelta(seconds=round(value * 86400))
                    else:
                        value = dt.datetime.fromisoformat(str(value))
                    value = value.isoformat(sep=" ") if name == "ReviewDate" else value.date().isoformat()
                elif name in ("IsPurchased", "IsAtHome"):
                    if value not in (0, 1, False, True):
                        raise ValueError(f"{table} row {number}: invalid {name}")
                    value = int(value)
                elif typ == "INTEGER":
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
                        raise ValueError(f"{table} row {number}: invalid integer {name}")
                    value = int(value)
                elif typ == "REAL":
                    value = float(value)
                elif typ == "TEXT" and not isinstance(value, str):
                    raise ValueError(f"{table} row {number}: expected text in {name}")
                values.append(value)
            connection.execute(sql, values)
            count += 1
        counts[table] = count
    return {"source_mode": "normalized", "table_counts": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normalized", type=Path, help="Normalized workbook with 14 data sheets")
    parser.add_argument("--source-dir", type=Path,
                        help="Directory containing the four source workbooks")
    for name in HEADERS:
        parser.add_argument("--" + name.lower().replace("_", "-"), type=Path,
                            help=f"Explicit path to {name} workbook")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "recipes.sqlite3")
    parser.add_argument("--replace", action="store_true", help="Replace an existing database and report")
    args = parser.parse_args()
    explicit_sources = args.source_dir is not None or any(getattr(args, n.lower()) for n in HEADERS)
    if args.normalized and explicit_sources:
        parser.error("Choose either --normalized or the four source workbooks")
    home = Path(__file__).resolve().parent
    normalized = args.normalized
    if not explicit_sources and normalized is None and (home / "Recipe_DB_14_tables.xlsx").is_file():
        normalized = home / "Recipe_DB_14_tables.xlsx"
    if normalized and not normalized.is_file():
        parser.error("Normalized workbook not found")
    files = {}
    if not normalized:
        source_dir = args.source_dir or (home / "sources" if (home / "sources").is_dir() else home)
        for name in HEADERS:
            supplied = getattr(args, name.lower())
            matches = [supplied] if supplied else sorted(source_dir.glob(name + "_import*.xlsx"))
            if len(matches) != 1 or not matches[0].is_file():
                parser.error(f"Specify --{name.lower().replace('_', '-')} with one existing XLSX file")
            files[name] = matches[0]
    output = args.output.resolve()
    report_path = output.with_suffix(".report.json")
    if not args.replace and (output.exists() or report_path.exists()):
        parser.error("Output already exists. Choose another --output or use --replace")
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(suffix=".sqlite3", dir=output.parent)
    os.close(fd)
    try:
        connection = sqlite3.connect(temporary)
        try:
            connection.executescript(SCHEMA)
            with connection:
                report = import_normalized(connection, normalized) if normalized else import_data(connection, files)
                if connection.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Foreign key check failed")
                if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Database integrity check failed")
        finally:
            connection.close()
        os.replace(temporary, output)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Database: {output}\nReport: {report_path}\nTables: {len(report['table_counts'])}")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


if __name__ == "__main__":
    main()
