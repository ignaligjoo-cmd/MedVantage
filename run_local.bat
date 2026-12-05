@echo off
if not exist .venv (
  py -3.12 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
if not exist .env copy .env.example .env
echo.
echo Configure PostgreSQL and SECRET_KEY in .env, then run the migration commands in README.md.
pause
