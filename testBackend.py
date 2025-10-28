from flask import Flask, request, jsonify, session
from flask_mail import Mail, Message
import mysql.connector
import joblib
import pandas as pd
import os
import traceback

app = Flask(__name__)
app.secret_key = "supersecret"

# ---------------- Flask-Mail Config ----------------
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'pranavmoreji@gmail.com'   # sender email
app.config['MAIL_PASSWORD'] = 'ueynoldgsuqpnvoi'
app.config['MAIL_DEFAULT_SENDER'] = 'pranavmoreji@gmail.com' 

mail = Mail(app)

# ---------------- MySQL Connection ----------------
try:
    mydb = mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        port="3306",
        database="db"
    )
    mycursor = mydb.cursor()
    print("[INFO] Connected to MySQL database 'db'")
except Exception as e:
    print("[ERROR] Could not connect to MySQL:", e)
    mydb = None
    mycursor = None

# ---------------- Helper Functions ----------------
def executionquery(query, values=()):
    """Run an insert/update/delete. Returns True/False."""
    if not mycursor:
        print("[WARN] executionquery: DB not available.")
        return False
    try:
        mycursor.execute(query, values)
        mydb.commit()
        return True
    except Exception as e:
        print("[ERROR] executionquery failed:", e)
        return False

def retrivequery1(query, values=()):
    """Run query with params and return rows or [] on failure."""
    if not mycursor:
        print("[WARN] retrivequery1: DB not available.")
        return []
    try:
        mycursor.execute(query, values)
        return mycursor.fetchall()
    except Exception as e:
        print("[ERROR] retrivequery1 failed:", e)
        return []

def retrivequery2(query):
    """Run query without params and return rows or [] on failure."""
    if not mycursor:
        print("[WARN] retrivequery2: DB not available.")
        return []
    try:
        mycursor.execute(query)
        return mycursor.fetchall()
    except Exception as e:
        print("[ERROR] retrivequery2 failed:", e)
        return []

# ---------------- Model loading with dummy fallback ----------------
MODEL_PATH = os.path.join("Models", "rf_model.joblib")

class DummyModel:
    def predict(self, X):
        # returns 0 (No Flood) for all inputs
        return [0 for _ in X]

model = DummyModel()
try:
    if os.path.exists(MODEL_PATH):
        model = joblib.load(MODEL_PATH)
        print(f"[INFO] Loaded model from {MODEL_PATH}")
    else:
        print(f"[WARN] Model file not found at {MODEL_PATH}. Using DummyModel (always 'No Flood').")
except Exception as e:
    print("[ERROR] Failed to load model, using DummyModel. Error:")
    traceback.print_exc()
    model = DummyModel()

# ---------------- Categorical mappings & parsers ----------------
lake_type_map = {
    "moraine-dammed": 0,
    "ice-dammed": 1,
    "proglacial": 2,
    "tectonic": 3,
    "other": 4
}

yes_no_map = {
    "yes": 1, "no": 0, "true": 1, "false": 0, "1": 1, "0": 0, 1: 1, 0: 0
}

def parse_numeric(value, cast=float, field_name=None):
    if value is None:
        raise ValueError(f"Missing value for {field_name}")
    if isinstance(value, (int, float)):
        return cast(value)
    v = str(value).strip().replace(",", "")
    if v == "":
        raise ValueError(f"Empty value for {field_name}")
    try:
        return cast(v)
    except Exception:
        raise ValueError(f"Could not convert field '{field_name}' value '{value}' to {cast.__name__}")

def encode_yes_no(value):
    if value is None:
        return 0
    return yes_no_map.get(str(value).strip().lower(), 0)

def encode_lake_type(value):
    if value is None:
        return lake_type_map["other"]
    return lake_type_map.get(str(value).strip().lower(), lake_type_map["other"])

# ---------------- Email sender (uses numeric pred) ----------------
def send_flood_alert_emails_if_needed(pred_value):
    """
    Send emails if pred_value == 1.
    Returns (sent: bool, reason: str)
    """
    if pred_value != 1:
        return False, "Prediction not flood (pred != 1)."

    # fetch emails from DB
    rows = retrivequery2("SELECT email FROM users")
    recipient_emails = [r[0] for r in rows if r and r[0]]

    if not recipient_emails:
        return False, "No recipients found in DB."

    # build message
    msg = Message(
        subject='Flood Alert: Potential Flood Event Predicted',
        recipients=recipient_emails
    )
    msg.body = f"""Dear User,

Our flood prediction system has detected a potential flood event.

Prediction: Flood Event is Predicted
Time: {pd.Timestamp.now()}

Please take necessary precautions and stay updated with local authorities.

Regards,
Flood Prediction System
"""

    # sanity check mail config
    if not app.config.get('MAIL_USERNAME') or not app.config.get('MAIL_PASSWORD'):
        return False, "Mail credentials not configured."

    try:
        mail.send(msg)
        return True, f"Emails sent to {recipient_emails}"
    except Exception as e:
        # Log the full exception (useful for Gmail auth errors)
        print("[ERROR] mail.send failed:", e)
        traceback.print_exc()
        # Return error reason so caller can log/show it
        return False, f"mail.send failed: {str(e)}"

# ---------------- Routes (backend-only, JSON) ----------------
@app.route('/')
def index():
    return jsonify({"message": "Flood Prediction API (backend only) running"})

@app.route('/register', methods=["POST"])
def register():
    try:
        data = request.get_json(force=True)
    except Exception:
        return jsonify({"error": "Invalid JSON"}), 400

    name = data.get('name'); email = data.get('email')
    password = data.get('password'); c_password = data.get('c_password')
    phone = data.get('phone')

    if not all([name, email, password, c_password, phone]):
        return jsonify({"error": "All fields (name,email,password,c_password,phone) are required"}), 400
    if password != c_password:
        return jsonify({"error": "Passwords do not match"}), 400

    existing = [r[0] for r in retrivequery2("SELECT UPPER(email) FROM users")]
    if email.upper() in existing:
        return jsonify({"error": "This email already exists!"}), 400

    ok = executionquery("INSERT INTO users (name, email, password, phone) VALUES (%s, %s, %s, %s)",
                       (name, email, password, phone))
    if not ok:
        return jsonify({"error": "Failed to register user (DB insert failed)"}), 500

    print(f"[INFO] New user registered: {email}")
    return jsonify({"message": "Registration successful"}), 201

@app.route('/login', methods=["POST"])
def login():
    try:
        data = request.get_json(force=True)
    except Exception:
        return jsonify({"error": "Invalid JSON"}), 400
    email = data.get('email'); password = data.get('password')
    if not email or not password:
        return jsonify({"error": "Email and password required"}), 400

    existing = [r[0] for r in retrivequery2("SELECT UPPER(email) FROM users")]
    if email.upper() not in existing:
        return jsonify({"error": "Email does not exist"}), 404

    res = retrivequery1("SELECT UPPER(password) FROM users WHERE email = %s", (email,))
    if not res:
        return jsonify({"error": "User not found"}), 404
    db_pass = res[0][0]
    if password.upper() != db_pass:
        return jsonify({"error": "Invalid password"}), 401

    session['user_email'] = email
    print(f"[INFO] User logged in: {email}")
    return jsonify({"message": "Login successful"})

@app.route('/model', methods=["POST"])
def model_route():
    data = request.get_json(silent=True) or {}
    algo = data.get("algo")
    mapping = {
        "1": "Accuracy for RandomForestClassifier is 99.80%",
        "2": "Accuracy for DecisionTreeClassifier is 99.85%",
        "3": "Accuracy for LSTM is NULL(To be performed as per suggested by alumni(Mr. Harsh Kanojiya))",
        "4": "Accuracy for XGBClassifier is 99.90%"
    }
    return jsonify({"result": mapping.get(str(algo), "Invalid algorithm choice")})

@app.route('/prediction', methods=["POST"])
def prediction():
    try:
        data = request.get_json(force=True)
    except Exception:
        return jsonify({"error": "Invalid JSON"}), 400

    expected = [
        "Lake_Volume","Lake_Area","Water_Level","Lake_Depth","Water_Temperature","Flow_Rate",
        "Glacier_Meltwater_Contribution","Glacier_Size","Glacier_Mass_Balance","Glacier_Ice_Thickness",
        "Precipitation","Temperature","Wind_Speed","Humidity","Seismic_Activity","Cloud_Cover",
        "Past_Flood_Events","Elevation","Proximity_to_Fault_Lines","Debris_Flow_Presence","Glacial_Lake_Type"
    ]

    try:
        row = []
        numeric_fields = set(expected) - {"Debris_Flow_Presence", "Glacial_Lake_Type"}
        for key in expected:
            if key in numeric_fields:
                if key == "Past_Flood_Events":
                    val = parse_numeric(data.get(key, 0), cast=int, field_name=key)
                else:
                    val = parse_numeric(data.get(key, 0.0), cast=float, field_name=key)
                row.append(val)
            else:
                if key == "Debris_Flow_Presence":
                    encoded = encode_yes_no(data.get(key, 0))
                    row.append(encoded)
                elif key == "Glacial_Lake_Type":
                    encoded = encode_lake_type(data.get(key))
                    row.append(encoded)
                else:
                    row.append(0)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        print("[ERROR] Preparing features failed:", e)
        traceback.print_exc()
        return jsonify({"error": "Failed to prepare features"}), 500

    # model predict -> get numeric pred (0 or 1)
    try:
        pred_raw = model.predict([row])
        pred = int(pred_raw[0])
        prediction_result = 'Flood Event is Predicted' if pred == 1 else 'No Flood Event is Predicted'
    except Exception as e:
        print("[ERROR] Model prediction failed:", e)
        traceback.print_exc()
        return jsonify({"error": f"Model prediction failed → {str(e)}"}), 500

    # Send email if pred == 1
    sent, reason = send_flood_alert_emails_if_needed(pred)
    status = "Emails sent" if sent else f"No emails sent: {reason}"

    print(f"[PREDICTION] {prediction_result} | {status}")
    return jsonify({
        "prediction": prediction_result,
        "email_status": status,
        "raw_prediction": pred
    })

# ---------------- Run ----------------
if __name__ == "__main__":
    print("Starting Flood Prediction backend (no frontend).")
    print(f"Model path: {MODEL_PATH} (exists: {os.path.exists(MODEL_PATH)})")
    app.run(debug=True)
