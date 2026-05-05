from flask import Flask, jsonify, request, g
from flask_cors import CORS
from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    Float,
    String,
    Text,
    DateTime,
    ForeignKey,
    or_,
    text,
)
from sqlalchemy.orm import sessionmaker, declarative_base, relationship
from datetime import datetime, timedelta
import jwt
import re

# configuration
SECRET_KEY = "supersecret"
DATABASE_URL = "sqlite:///ehr.db"

# setup flask
app = Flask(__name__)
app.config["SECRET_KEY"] = SECRET_KEY
CORS(app)

# setup database
engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False)
    name = Column(String)
    phone = Column(String)
    city = Column(String)
    address = Column(Text)

class Patient(Base):
    __tablename__ = "patients"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    city = Column(String)
    mobile = Column(String)
    register_number = Column(String)
    health_issues = Column(Text)
    previous_surgery = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

class Appointment(Base):
    __tablename__ = "appointments"
    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey('patients.id'), nullable=False)
    patient = relationship('Patient')
    mobile = Column(String)
    register_number = Column(String)
    date = Column(String, nullable=False)
    time = Column(String, nullable=False)
    reflexologist_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    reflexologist = relationship('User')
    prescription = Column(Text)
    status = Column(String, default='open')
    drawing_notes = Column(Text)
    body_issues = Column(Text)
    foot_issues = Column(Text)
    analysis = Column(Text)
    created_by = Column(String)
    checkup_charge = Column(Float, default=0)
    prescription_total = Column(Float, default=0)
    total_charge = Column(Float, default=0)
    charged_by = Column(String)
    charged_at = Column(DateTime)

class HistoryEntry(Base):
    __tablename__ = "history"
    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey('patients.id'), index=True)
    patient = relationship('Patient')
    entry = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

class Medicine(Base):
    __tablename__ = "medicines"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    quantity = Column(Integer, default=0)
    reflexologist_price = Column(Float, default=0)
    patient_price = Column(Float, default=0)

Base.metadata.create_all(bind=engine)


def serialize_patient(patient):
    return {
        'id': patient.id,
        'name': patient.name,
        'city': patient.city,
        'mobile': patient.mobile,
        'register_number': patient.register_number,
        'health_issues': patient.health_issues,
        'previous_surgery': patient.previous_surgery,
    }


def serialize_user(user):
    return {
        'id': user.id,
        'username': user.username,
        'role': user.role,
        'name': user.name,
        'phone': user.phone,
        'city': user.city,
        'address': user.address,
    }


def serialize_appointment(appointment):
    return {
        'id': appointment.id,
        'token': f"TKN-{appointment.id}",
        'patient': appointment.patient.name,
        'patient_id': appointment.patient_id,
        'mobile': appointment.mobile,
        'register_number': appointment.register_number,
        'date': appointment.date,
        'time': appointment.time,
        'reflexologist': appointment.reflexologist.username,
        'reflexologist_name': appointment.reflexologist.name,
        'reflexologist_id': appointment.reflexologist_id,
        'prescription': appointment.prescription,
        'status': appointment.status,
        'drawing_notes': appointment.drawing_notes,
        'body_issues': appointment.body_issues,
        'foot_issues': appointment.foot_issues,
        'analysis': appointment.analysis,
        'created_by': appointment.created_by,
        'checkup_charge': appointment.checkup_charge,
        'prescription_total': appointment.prescription_total,
        'total_charge': appointment.total_charge,
        'charged_by': appointment.charged_by,
        'charged_at': appointment.charged_at.isoformat() if appointment.charged_at else None,
    }


def serialize_history_entry(entry):
    return {
        'id': entry.id,
        'entry': entry.entry,
        'created_at': entry.created_at.isoformat(),
    }


def serialize_medicine(medicine):
    return {
        'id': medicine.id,
        'name': medicine.name,
        'quantity': medicine.quantity,
        'reflexologist_price': medicine.reflexologist_price,
        'patient_price': medicine.patient_price,
    }


def parse_prescription_items(prescription):
    if not prescription:
        return []

    import json as _json
    try:
        parsed = _json.loads(prescription)
        if isinstance(parsed, list):
            normalized = []
            for item in parsed:
                if isinstance(item, dict):
                    name = str(item.get('name', '')).strip()
                    qty = int(item.get('qty', 1) or 1)
                else:
                    name = str(item).strip()
                    qty = 1
                if name:
                    normalized.append({'name': name, 'qty': max(1, qty)})
            return normalized
    except Exception:
        pass

    return [
        {'name': med.strip(), 'qty': 1}
        for med in prescription.split(';')
        if med.strip()
    ]


def calculate_prescription_total(db, prescription):
    total = 0.0
    for item in parse_prescription_items(prescription):
        med = db.query(Medicine).filter(Medicine.name.ilike(item['name'])).first()
        if med:
            total += float(med.patient_price or 0) * int(item['qty'])
    return total


def build_appointment_history_entry(appt):
    parts = [f"Appointment {f'TKN-{appt.id}'} completed on {appt.date} at {appt.time}."]
    if appt.analysis:
        parts.append(f"Analysis: {appt.analysis}")
    if appt.prescription:
        parts.append(f"Prescription: {appt.prescription}")
    if appt.body_issues:
        parts.append(f"Body issues: {appt.body_issues}")
    if appt.foot_issues:
        parts.append(f"Foot issues: {appt.foot_issues}")
    if appt.drawing_notes:
        parts.append(f"Notes: {appt.drawing_notes}")
    return "\n".join(parts)

# Ensure new columns exist when upgrading an existing sqlite database
with engine.connect() as conn:
    existing_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(patients)"))]
    if "mobile" not in existing_cols:
        conn.execute(text("ALTER TABLE patients ADD COLUMN mobile VARCHAR"))
    if "register_number" not in existing_cols:
        conn.execute(text("ALTER TABLE patients ADD COLUMN register_number VARCHAR"))
    
    existing_appointment_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(appointments)"))]
    if "body_issues" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN body_issues TEXT"))
    if "foot_issues" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN foot_issues TEXT"))
    if "analysis" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN analysis TEXT"))
    if "checkup_charge" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN checkup_charge FLOAT DEFAULT 0"))
    if "prescription_total" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN prescription_total FLOAT DEFAULT 0"))
    if "total_charge" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN total_charge FLOAT DEFAULT 0"))
    if "charged_by" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN charged_by VARCHAR"))
    if "charged_at" not in existing_appointment_cols:
        conn.execute(text("ALTER TABLE appointments ADD COLUMN charged_at DATETIME"))

    existing_medicine_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(medicines)"))]
    if "reflexologist_price" not in existing_medicine_cols:
        conn.execute(text("ALTER TABLE medicines ADD COLUMN reflexologist_price FLOAT DEFAULT 0"))
    if "patient_price" not in existing_medicine_cols:
        conn.execute(text("ALTER TABLE medicines ADD COLUMN patient_price FLOAT DEFAULT 0"))

# helper

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def token_required(f):
    from functools import wraps

    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth = request.headers.get("Authorization")
        if auth and auth.startswith("Bearer "):
            token = auth.split()[1]
        if not token:
            return jsonify({"error": "token is missing"}), 401
        try:
            data = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
            g.user = data
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "token expired"}), 401
        except Exception:
            return jsonify({"error": "token invalid"}), 401
        return f(*args, **kwargs)

    return decorated

# seed users if empty
with SessionLocal() as db:
    if db.query(User).count() == 0:
        db.add_all([
            User(username="reflexologist", password="pass", role="reflexologist", name="Reflexologist One", phone="1234567890", city="City1", address="Address1"),
            User(username="frontoffice", password="pass", role="front_office", name="Front Office One", phone="0987654321", city="City2", address="Address2"),
            User(username="superadmin", password="pass", role="super_admin", name="Super Admin", phone="1111111111", city="City3", address="Address3"),
        ])
        db.commit()

@app.route('/login', methods=['POST'])
def login():
    data = request.json
    username = data.get('username')
    password = data.get('password')
    with SessionLocal() as db:
        user = db.query(User).filter_by(username=username, password=password).first()
        if not user:
            return jsonify({'error': 'invalid credentials'}), 401
        token = jwt.encode(
            {
                'id': user.id,
                'username': user.username,
                'role': user.role,
                'exp': datetime.utcnow() + timedelta(hours=1),
            },
            SECRET_KEY,
            algorithm='HS256',
        )
        return jsonify({
            'id': user.id,
            'token': token,
            'username': user.username,
            'role': user.role,
            'name': user.name,
        })

@app.route('/patients', methods=['GET', 'POST'])
@token_required
def manage_patients():
    with SessionLocal() as db:
        if request.method == 'GET':
            search_name = request.args.get('name')
            search_mobile = request.args.get('mobile')
            search_register = request.args.get('register_number')

            query = db.query(Patient)
            if search_name:
                query = query.filter(Patient.name.ilike(f"%{search_name}%"))
            if search_mobile:
                query = query.filter(Patient.mobile.ilike(f"%{search_mobile}%"))
            if search_register:
                query = query.filter(Patient.register_number.ilike(f"%{search_register}%"))

            patients = query.order_by(Patient.created_at.desc(), Patient.id.desc()).all()
            return jsonify([serialize_patient(p) for p in patients])
        else:
            data = request.json
            patient = Patient(
                name=data.get('name'),
                city=data.get('city'),
                mobile=data.get('mobile'),
                register_number=data.get('register_number'),
                health_issues=data.get('health_issues'),
                previous_surgery=data.get('previous_surgery'),
            )
            db.add(patient)
            db.commit()
            return jsonify(serialize_patient(patient)), 201

@app.route('/users', methods=['GET'])
@token_required
def get_users():
    role = request.args.get('role')
    with SessionLocal() as db:
        query = db.query(User)
        if role:
            query = query.filter_by(role=role)
        users = query.all()
        return jsonify([serialize_user(u) for u in users])

@app.route('/reflexologists', methods=['GET', 'POST'])
@token_required
def manage_reflexologists():
    user = g.user
    if user['role'] not in ['front_office', 'super_admin']:
        return jsonify({'error': 'unauthorized'}), 403
    with SessionLocal() as db:
        if request.method == 'GET':
            reflexologists = db.query(User).filter_by(role='reflexologist').all()
            return jsonify([serialize_user(u) for u in reflexologists])
        else:
            data = request.json
            reflexologist = User(
                username=data.get('username'),
                password=data.get('password', 'pass'),  # default password
                role='reflexologist',
                name=data.get('name'),
                phone=data.get('phone'),
                city=data.get('city'),
                address=data.get('address'),
            )
            db.add(reflexologist)
            db.commit()
            return jsonify(serialize_user(reflexologist)), 201

@app.route('/reflexologists/<int:user_id>', methods=['PUT', 'DELETE'])
@token_required
def manage_reflexologist(user_id):
    user = g.user
    if user['role'] not in ['front_office', 'super_admin']:
        return jsonify({'error': 'unauthorized'}), 403
    with SessionLocal() as db:
        reflexologist = db.query(User).get(user_id)
        if not reflexologist or reflexologist.role != 'reflexologist':
            return jsonify({'error': 'not found'}), 404
        if request.method == 'PUT':
            data = request.json
            reflexologist.name = data.get('name', reflexologist.name)
            reflexologist.phone = data.get('phone', reflexologist.phone)
            reflexologist.city = data.get('city', reflexologist.city)
            reflexologist.address = data.get('address', reflexologist.address)
            db.commit()
            return jsonify(serialize_user(reflexologist))
        else:
            db.delete(reflexologist)
            db.commit()
            return jsonify({'message': 'deleted'})

@app.route('/appointments', methods=['GET', 'POST'])
@token_required
def manage_appointments():
    user = g.user
    with SessionLocal() as db:
        if request.method == 'GET':
            # support filtering
            search_date = request.args.get('date')
            search_token = request.args.get('token')
            search_mobile = request.args.get('mobile')
            search_register = request.args.get('register')
            search_reflexologist = request.args.get('reflexologist')
            search_patient_id = request.args.get('patient_id')
            search_status = request.args.get('status')
            search_view = request.args.get('view')
            today = datetime.utcnow().strftime('%Y-%m-%d')
            
            query = db.query(Appointment).join(Patient).join(User, Appointment.reflexologist_id == User.id)
            if user['role'] == 'reflexologist':
                reflexologist_id = user.get('id')
                if reflexologist_id is None:
                    return jsonify({'error': 'invalid token: id missing'}), 401
                query = query.filter(Appointment.reflexologist_id == reflexologist_id)
            if search_date:
                query = query.filter(Appointment.date == search_date)
            if search_token:
                digits = re.findall(r"\d+", search_token)
                if digits:
                    token_id = int(''.join(digits))
                    query = query.filter(Appointment.id == token_id)
            if search_mobile:
                query = query.filter(Appointment.mobile == search_mobile)
            if search_register:
                query = query.filter(Appointment.register_number == search_register)
            if search_reflexologist:
                query = query.filter(Appointment.reflexologist_id == int(search_reflexologist))
            if search_patient_id:
                query = query.filter(Appointment.patient_id == int(search_patient_id))
            if search_view == 'today_open':
                query = query.filter(or_(Appointment.status == 'open', Appointment.date == today))
            if search_status and search_status != 'all':
                query = query.filter(Appointment.status == search_status)
            elif user['role'] == 'reflexologist' and search_view != 'today_open':
                query = query.filter(Appointment.status == 'open')
            
            appts = query.order_by(Appointment.date.desc(), Appointment.time.desc(), Appointment.id.desc()).all()
            for appt in appts:
                if appt.status != 'completed':
                    appt.prescription_total = calculate_prescription_total(db, appt.prescription)
                    appt.total_charge = float(appt.prescription_total or 0) + float(appt.checkup_charge or 0)
            return jsonify([serialize_appointment(a) for a in appts])
        else:
            appt_data = request.json
            patient = db.query(Patient).get(appt_data.get('patient_id'))
            reflexologist = db.query(User).get(appt_data.get('reflexologist_id'))
            if not patient or not reflexologist or reflexologist.role != 'reflexologist':
                return jsonify({'error': 'invalid patient or reflexologist'}), 400
            appt = Appointment(
                patient_id=appt_data.get('patient_id'),
                mobile=appt_data.get('mobile') or patient.mobile,
                register_number=appt_data.get('register_number') or patient.register_number,
                date=appt_data.get('date'),
                time=appt_data.get('time'),
                reflexologist_id=appt_data.get('reflexologist_id'),
                created_by=user['username'],
            )
            db.add(appt)
            db.commit()
            # Fetch the created appointment with joins
            appt = db.query(Appointment).join(Patient).join(User, Appointment.reflexologist_id == User.id).filter(Appointment.id == appt.id).first()
            return jsonify(serialize_appointment(appt)), 201

@app.route('/appointments/<int:appt_id>/complete', methods=['POST'])
@token_required
def complete_appointment(appt_id):
    user = g.user
    with SessionLocal() as db:
        appt = db.query(Appointment).get(appt_id)
        if not appt:
            return jsonify({'error': 'appointment not found'}), 404
        if user['role'] not in ['super_admin', 'front_office']:
            return jsonify({'error': 'unauthorized'}), 403
        if appt.status == 'completed':
            return jsonify({
                'id': appt.id,
                'status': appt.status,
                'prescription_total': appt.prescription_total,
                'checkup_charge': appt.checkup_charge,
                'total_charge': appt.total_charge,
            })

        data = request.json or {}
        checkup_charge = float(data.get('checkup_charge') or 0)
        if checkup_charge < 0:
            return jsonify({'error': 'checkup_charge must be non-negative'}), 400

        prescription_total = calculate_prescription_total(db, appt.prescription)
        appt.status = 'completed'
        appt.checkup_charge = checkup_charge
        appt.prescription_total = prescription_total
        appt.total_charge = prescription_total + checkup_charge
        appt.charged_by = user.get('username')
        appt.charged_at = datetime.utcnow()

        # Deduct medicine stock
        for item in parse_prescription_items(appt.prescription):
            med = db.query(Medicine).filter(Medicine.name.ilike(item['name'])).first()
            if med:
                med.quantity = max(0, int(med.quantity or 0) - int(item['qty']))

        db.add(HistoryEntry(
            patient_id=appt.patient_id,
            entry=(
                f"{build_appointment_history_entry(appt)}\n"
                f"Prescription total: {appt.prescription_total:.2f}\n"
                f"Checkup charge: {appt.checkup_charge:.2f}\n"
                f"Grand total: {appt.total_charge:.2f}"
            ),
        ))
        db.commit()
        return jsonify({
            'id': appt.id,
            'status': appt.status,
            'prescription_total': appt.prescription_total,
            'checkup_charge': appt.checkup_charge,
            'total_charge': appt.total_charge,
        })

@app.route('/appointments/<int:appt_id>/update', methods=['POST'])
@token_required
def update_appointment(appt_id):
    user = g.user
    data = request.json
    with SessionLocal() as db:
        appt = db.query(Appointment).get(appt_id)
        if not appt:
            return jsonify({'error': 'appointment not found'}), 404
        if appt.reflexologist_id != user['id'] and user['role'] != 'super_admin':
            return jsonify({'error': 'unauthorized'}), 403
        appt.prescription = data.get('prescription', appt.prescription)
        appt.drawing_notes = data.get('drawing_notes', appt.drawing_notes)
        appt.body_issues = data.get('body_issues', appt.body_issues)
        appt.foot_issues = data.get('foot_issues', appt.foot_issues)
        appt.analysis = data.get('analysis', appt.analysis)
        db.commit()
        return jsonify({'id': appt.id, 'prescription': appt.prescription, 'drawing_notes': appt.drawing_notes, 'body_issues': appt.body_issues, 'foot_issues': appt.foot_issues, 'analysis': appt.analysis})

@app.route('/medicines', methods=['GET', 'POST'])
@token_required
def manage_medicines():
    user = g.user
    with SessionLocal() as db:
        if request.method == 'GET':
            q = request.args.get('q', '').strip()
            query = db.query(Medicine)
            if q:
                query = query.filter(Medicine.name.ilike(f"%{q}%"))
            medicines_list = query.order_by(Medicine.name).all()
            return jsonify([serialize_medicine(m) for m in medicines_list])
        else:
            if user['role'] not in ['front_office', 'super_admin']:
                return jsonify({'error': 'unauthorized'}), 403
            data = request.json
            name = (data.get('name') or '').strip()
            if not name:
                return jsonify({'error': 'name is required'}), 400
            existing = db.query(Medicine).filter(Medicine.name.ilike(name)).first()
            if existing:
                return jsonify({'error': 'medicine already exists'}), 409
            reflex_price = float(data.get('reflexologist_price') or 0) if user['role'] == 'super_admin' else 0.0
            patient_price = float(data.get('patient_price') or 0) if user['role'] == 'super_admin' else 0.0
            medicine = Medicine(
                name=name,
                quantity=int(data.get('quantity') or 0),
                reflexologist_price=reflex_price,
                patient_price=patient_price,
            )
            db.add(medicine)
            db.commit()
            return jsonify(serialize_medicine(medicine)), 201


@app.route('/medicines/<int:med_id>', methods=['PUT', 'DELETE'])
@token_required
def manage_medicine(med_id):
    user = g.user
    if user['role'] not in ['front_office', 'super_admin']:
        return jsonify({'error': 'unauthorized'}), 403
    with SessionLocal() as db:
        medicine = db.query(Medicine).get(med_id)
        if not medicine:
            return jsonify({'error': 'not found'}), 404
        if request.method == 'PUT':
            data = request.json
            medicine.name = (data.get('name') or medicine.name).strip()
            medicine.quantity = int(data.get('quantity') if data.get('quantity') is not None else medicine.quantity)
            if user['role'] == 'super_admin':
                if data.get('reflexologist_price') is not None:
                    medicine.reflexologist_price = float(data.get('reflexologist_price'))
                if data.get('patient_price') is not None:
                    medicine.patient_price = float(data.get('patient_price'))
            db.commit()
            return jsonify(serialize_medicine(medicine))
        else:
            db.delete(medicine)
            db.commit()
            return jsonify({'message': 'deleted'})


@app.route('/patient_history/<int:patient_id>', methods=['GET', 'POST'])
@token_required
def patient_history(patient_id):
    with SessionLocal() as db:
        if request.method == 'GET':
            entries = db.query(HistoryEntry).filter_by(patient_id=patient_id).order_by(HistoryEntry.created_at.desc()).all()
            return jsonify([serialize_history_entry(e) for e in entries])
        else:
            data = request.json
            entry = data.get('entry')
            if not entry:
                return jsonify({'error': 'missing entry'}), 400
            hist = HistoryEntry(patient_id=patient_id, entry=entry)
            db.add(hist)
            db.commit()
            return jsonify({'entry': hist.entry, 'created_at': hist.created_at.isoformat()}), 201

if __name__ == '__main__':
    app.run(debug=True)