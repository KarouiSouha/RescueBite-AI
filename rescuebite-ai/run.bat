@echo off
REM Lance l'application (Redis doit déjà tourner : voir README)
if not exist venv ( py -m venv venv )
call venv\Scripts\activate
pip install -r requirements.txt -q
if not exist .env copy .env.example .env >nul
if not exist data\model.joblib python scripts\train_model.py
python scripts\init_redis.py
python app.py
