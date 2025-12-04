# SQL Agent

Інтелектуальний агент на основі LLM для відповідей на запитання про працівників компанії та їх роботу над проектами. Агент використовує SQL-запити для отримання даних з бази даних та аналізу інформації з різних систем (Tracker, Journal, ClickUp).

## Особливості

- **Автоматична генерація SQL-запитів**: Агент самостійно генерує SQL-запити на основі питань користувача
- **Самовиправлення помилок**: Здатність виправляти помилки в SQL-запитах автоматично
- **Декомпозиція завдань**: Може розбивати складні завдання на послідовність простіших запитів
- **Захист від переповнення**: Автоматичне обмеження кількості рядків у запитах `SELECT *` (захист від витрати токенів)
- **Інтеграція з ClickUp**: Підтримка роботи з відпустками через JSON-інструмент
- **Відповіді українською мовою**: Агент формує фінальні відповіді українською

## Вимоги

- Python >= 3.12
- PostgreSQL база даних
- OpenRouter API key для доступу до LLM

## Встановлення

### 1. Клонуйте репозиторій

```bash
git clone <repository-url>
cd SQL-agent
```

### 2. Створіть віртуальне середовище

```bash
python3 -m venv venv
```

### 3. Активуйте віртуальне середовище

**На Linux/Mac:**
```bash
source venv/bin/activate
```

**На Windows:**
```bash
venv\Scripts\activate
```

### 4. Встановіть залежності

```bash
pip install pydantic psycopg[binary] httpx python-dotenv
```

або використовуючи pyproject.toml:

```bash
pip install -e .
```

### 5. Налаштуйте базу даних

Імпортуйте дані з SQL-дампа:

```bash
psql -U your_username -d your_database < database.sql
```

### 6. Налаштуйте змінні оточення

Створіть файл `.env` на основі `.env.example`:

```bash
cp .env.example .env
```

Відредагуйте `.env` файл і вкажіть:

```env
DATABASE_DSN=postgresql://user:password@localhost:5432/sql_agent
OPENROUTER_API_KEY=your_api_key_here
```

Для отримання API ключа зареєструйтеся на [OpenRouter](https://openrouter.ai/).

## Структура проекту

```
SQL-agent/
├── sql_agent/              # Основний пакет агента
│   ├── __init__.py        # Ініціалізація пакету
│   ├── agent.py           # Головна логіка SQL-агента
│   ├── llm_client.py      # Клієнт для взаємодії з LLM
│   ├── db.py              # Робота з базою даних
│   ├── models.py          # Pydantic моделі
│   ├── sql_security.py    # Захист від небезпечних SQL-запитів
│   └── vacation_tool.py   # Інструмент роботи з відпустками
├── main.py                # Точка входу в додаток
├── database.sql           # SQL-дамп бази даних
├── vacation_requests.json # Дані про відпустки з ClickUp
├── vacation_requests.py   # Pydantic схеми для JSON
├── pyproject.toml         # Конфігурація проекту
├── .env.example           # Приклад змінних оточення
└── README.md              # Документація
```

## Використання

### Запуск агента

```bash
python main.py
```

Після запуску введіть своє питання і агент згенерує відповідь на основі даних з бази.

### Приклади запитань

1. **Активність проектів:**
   ```
   Який найбільш активний проект в команді Fusion за кількістю внесених годин за попередній тиждень?
   ```

2. **Склад команд:**
   ```
   Опиши композицію кожної команди за спеціалізацією розробників
   ```

3. **Відпустки:**
   ```
   Скільки днів провів у відпустці кожен член команди Alpha починаючи з нового року, з переліком усіх періодів відпусток?
   ```

## Як це працює

### Архітектура агента

Агент використовує підхід з явним плануванням:

1. **Планування**: LLM створює план з кількох кроків (PlanStep)
2. **Виконання**: Для кожного кроку:
   - `sql` - генерує і виконує SQL-запит, при помилці автоматично виправляє
   - `vacations` - викликає інструмент роботи з відпустками
   - `final` - формує фінальну відповідь на основі всіх результатів

### Схема бази даних

```sql
-- Працівники
employee(employee_id uuid, name text, email text,
         corporative_code text, clickup_id text,
         clickup_role text, team_id uuid, ...)

-- Команди
team(team_id uuid, name text, tracker_id int,
     teamlead_id uuid)

-- Проекти
project(project_id uuid, name text, clickup_id text,
        status text, team text, url text,
        time_spent bigint, date_created timestamptz,
        date_updated timestamptz)

-- Розробники
developer(developer_id uuid, name text, position text,
          specialization text, clickup_id text)

-- Синхронізація
synchronization(id uuid, synchronized_at timestamptz)
```

### Захист від переповнення токенів

Агент автоматично додає `LIMIT 200` до запитів `SELECT * FROM table`, які не мають явного обмеження. Це запобігає витраті великої кількості токенів при обробці необмеженої кількості рядків.

## Налаштування

### Вибір моделі LLM

За замовчуванням використовується `openai/gpt-4.1-mini`. Щоб змінити модель, встановіть змінну оточення:

```env
OPENROUTER_MODEL=anthropic/claude-3-sonnet
```

### Налаштування безпеки SQL

У файлі `sql_agent/sql_security.py` можна налаштувати:

```python
@dataclass
class SqlSecurityConfig:
    default_limit: int = 200  # Ліміт для SELECT *
    enable_select_star_blocking: bool = True
```

## Розробка

### Запуск тестів

```bash
python -m pytest tests/
```

### Додавання нових функцій

1. **Нові типи кроків**: Розширте `PlanStep.kind` у `models.py`
2. **Нові інструменти**: Додайте обробку у `_execute_plan()` в `agent.py`
3. **Нові правила безпеки**: Розширте `rewrite_sql()` у `sql_security.py`

## Troubleshooting

### Помилка: "OPENROUTER_API_KEY is not set"

Переконайтеся, що ви створили `.env` файл і встановили `OPENROUTER_API_KEY`.

### Помилка: "DATABASE_DSN env var is not set"

Встановіть змінну оточення `DATABASE_DSN` з валідним DSN для PostgreSQL.

### Помилка підключення до бази даних

Перевірте:
- Чи запущений PostgreSQL сервер
- Чи правильні credentials у DSN
- Чи існує база даних
- Чи імпортовані дані з `database.sql`

### Агент генерує некоректні SQL-запити

Агент автоматично виправляє помилки (до 3 спроб). Якщо проблема залишається:
- Перевірте чи правильно описана схема у `SCHEMA_HINT` в `agent.py`
- Спробуйте іншу модель LLM
- Додайте додаткові підказки у промпти

## Ліцензія

MIT

## Автор

Проект створено в рамках завдання LLM scaffolding курсу.
