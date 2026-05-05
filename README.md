# backend

Simple Flask backend for EHR demo.

## Running

```bash
python -m venv venv
# activate environment
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Endpoints:
- `POST /login` ({username,password})
- `GET/POST /appointments`
- `GET /patient_history/<id>`
