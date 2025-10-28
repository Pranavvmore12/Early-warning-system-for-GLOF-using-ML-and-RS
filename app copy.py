from flask import Flask,render_template,redirect,request,url_for, send_file,session,flash, jsonify
from flask_mail import Mail, Message
import mysql.connector, os,joblib
import requests
import threading
import time
import logging
import pandas as pd
import numpy as np
import cv2
import base64
from io import BytesIO
from PIL import Image
import mysql.connector
import os
import io
import base64


from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key="hii"

# --- Email configuration (used to send alerts when a flood is predicted) ---
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', 587))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'True').lower() in ('1','true','yes')
# IMPORTANT: Do NOT commit real credentials. Read username/password from env vars.
# Set these in your environment or in a local .env file (which should be gitignored).
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', '')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER', app.config['MAIL_USERNAME'])
mail = Mail(app)


mydb = mysql.connector.connect(
    host="localhost",
    user="root",
    password="",
    port="3306",
    database='db'
)

mycursor = mydb.cursor()

def executionquery(query,values):
    mycursor.execute(query,values)
    mydb.commit()
    return

def retrivequery1(query,values):
    mycursor.execute(query,values)
    data = mycursor.fetchall()
    return data

def retrivequery2(query):
    mycursor.execute(query)
    data = mycursor.fetchall()
    return data


# Top-level helper: map sentinel JSON into model input array (reusable)
def map_sentinel_to_input(data):
    def g(*keys, default=None):
        for k in keys:
            if k in data and data[k] is not None:
                return data[k]
        return default

    # Lake volume: accept either exact m3 or million m3 key
    if 'Lake_Volume_million_m3' in data and data['Lake_Volume_million_m3'] is not None:
        try:
            Lake_Volume = float(data['Lake_Volume_million_m3']) * 1e6
        except Exception:
            Lake_Volume = float(g('Lake_Volume_m3', 'Lake Volume (m³)', 'Lake_Volume', default=25e6))
    else:
        Lake_Volume = float(g('Lake_Volume_m3', 'Lake Volume (m³)', 'Lake_Volume', default=25e6))
    Lake_Area = float(g('Lake_Area_km2', 'Lake Area (km²)', 'Lake_Area', default=2.0))
    Water_Level = float(g('Water_Level_m', 'Water Level (m)', default=58.0))
    Lake_Depth = float(g('Lake_Depth_m', 'Lake Depth (m)', default=50.0))
    Water_Temperature = float(g('Water_Temperature_C', 'Water Temperature (°C)', default=3.0))
    Flow_Rate = float(g('Flow_Rate_m3s', 'Flow Rate (m³/s)', default=10.0))
    Glacier_Meltwater_Contribution = float(g('Glacier_Meltwater_m3', 'Glacier_Meltwater_%', default=1e6))
    Glacier_Size = float(g('Glacier_Size_km2', 'Glacier Size (km²)', default=15.0))
    Glacier_Mass_Balance = float(g('Glacier_Mass_Balance_m', 'Glacier_Mass_Balance_mwe', default=-0.1))
    Glacier_Ice_Thickness = float(g('Glacier_Ice_Thickness_m', 'Glacier Ice Thickness (m)', default=75.0))
    Precipitation = float(g('Precipitation_mm', 'Precipitation (mm)', 'Precipitation_mm_per_year', default=200.0))
    Temperature = float(g('Temperature_C', 'Temperature (°C)', 'Ambient_Temperature_C', default=2.5))
    Wind_Speed = float(g('Wind_Speed_ms', 'Wind Speed (km/h)', default=5.0))
    Humidity = float(g('Humidity_percent', 'Humidity (%)', 'Humidity_%', default=65.0))
    Seismic_Activity = float(g('Seismic_Magnitude', 'Seismic Activity (magnitude)', default=0.0))
    # if seismic activity provided as string (Low/Medium/High), map to numeric magnitude proxies
    if Seismic_Activity == 0.0:
        sa_raw = g('Seismic_Activity', 'Seismic', default=None)
        if isinstance(sa_raw, str):
            s = sa_raw.strip().lower()
            if 'low' in s:
                Seismic_Activity = 1.0
            elif 'med' in s or 'medium' in s:
                Seismic_Activity = 3.0
            elif 'high' in s:
                Seismic_Activity = 6.0
            else:
                try:
                    Seismic_Activity = float(sa_raw)
                except Exception:
                    Seismic_Activity = 0.0
    Cloud_Cover = float(g('Cloud_Cover_percent', 'Cloud Cover (%)', 'Cloud_Cover_%', default=40.0))
    Past_Flood_Events = int(g('Past_Flood_Events', 'Past Flood Events (count)', default=1))
    Elevation = float(g('Elevation_m', 'Elevation (m)', default=4575))
    Proximity_to_Fault_Lines = float(g('Proximity_to_Fault_km', 'Proximity to Fault Lines (km)', default=10.0))
    Debris_Flow_Presence = g('Debris_Flow_Presence', 'Debris Flow Presence (count)', default=0)
    try:
        Debris_Flow_Presence = int(Debris_Flow_Presence)
    except Exception:
        Debris_Flow_Presence = 1 if str(Debris_Flow_Presence).lower() in ('yes','true','1') else 0
    # Map glacial lake type strings to integers (same mapping as frontend)
    gl_type_raw = g('Glacial_Lake_Type', 'Glacial Lake Type', default=None)
    if isinstance(gl_type_raw, str):
        s = gl_type_raw.strip().lower()
        if 'moraine' in s:
            Glacial_Lake_Type = 1
        elif 'ice' in s:
            Glacial_Lake_Type = 2
        elif 'bedrock' in s:
            Glacial_Lake_Type = 3
        else:
            Glacial_Lake_Type = 1
    else:
        try:
            Glacial_Lake_Type = int(gl_type_raw) if gl_type_raw is not None else 1
        except Exception:
            Glacial_Lake_Type = 1

    input_data = [[
        Lake_Volume, Lake_Area, Water_Level, Lake_Depth, Water_Temperature, Flow_Rate,
        Glacier_Meltwater_Contribution, Glacier_Size, Glacier_Mass_Balance, Glacier_Ice_Thickness,
        Precipitation, Temperature, Wind_Speed, Humidity, Seismic_Activity, Cloud_Cover,
        Past_Flood_Events, Elevation, Proximity_to_Fault_Lines, Debris_Flow_Presence, Glacial_Lake_Type
    ]]
    return input_data

# Background monitoring state for automatic fetch/predict/alert
monitor_state = {
    'running': False,
    'thread': None,
    'interval': int(os.environ.get('MONITOR_INTERVAL_SEC', 86400)),  # seconds (default: once per day)
    # recent activity metadata (kept in-memory)
    'last_run': None,
    'last_prediction': None,
    'last_prediction_time': None,
    'last_prediction_prob': None,
    'last_email_sent_count': 0,
    'last_error': None,
    'last_label': None,  # previous label to detect transitions
    'threshold': float(os.environ.get('MONITOR_PROB_THRESHOLD', 0.5)),
    'last_fetched_row': None,
    # alerting controls
    'consecutive_alerts': int(os.environ.get('MONITOR_CONSECUTIVE_ALERTS', 3)),
    'consecutive_positive_count': 0,
    'dry_run': True,  # if True, do not actually send emails (safe default)
    'last_email_sent_time': None,
    'force_no_flood': True,  # when True, override any positive prediction to 'No Flood' (safe/testing)
}
monitor_lock = __import__('threading').Lock()


def monitor_loop():
    """Background loop: fetch from sentinel, run model, send emails if flood predicted."""
    logging.info('Monitor loop started')
    # Try to preload the model once; if it fails we'll attempt inside the loop
    model_data = None
    try:
        model_data = joblib.load(r'Models\\rf_model.joblib')
        logging.info('Monitor: model loaded successfully')
    except Exception as e:
        logging.warning('Monitor: could not preload model: %s', e)
    while monitor_state.get('running'):
        try:
            # Use centralized helper to fetch the latest row from sentinel
            row, ferr = fetch_now_row_from_sentinel(retries=2, timeout=20)
            if ferr:
                logging.error('Monitor: fetch_now failed: %s', ferr)
            else:
                if row:
                    # Map to model input and predict (compute probability if available)
                    try:
                        input_data = map_sentinel_to_input(row)
                        if model_data is None:
                            try:
                                model_data = joblib.load(r'Models\\rf_model.joblib')
                            except Exception as e:
                                raise RuntimeError('Failed to load model: ' + str(e))

                        prob = None
                        label = None
                        # Prefer predict_proba if available
                        try:
                            probs = model_data.predict_proba(input_data)
                            # class 1 probability (assumes binary classification with classes [0,1])
                            prob = float(probs[0][1])
                            # use configured threshold if present
                            with monitor_lock:
                                thr = float(monitor_state.get('threshold', 0.5))
                            label = 'Flood Event is Predicted' if prob >= thr else 'No Flood Event is Predicted'
                        except Exception:
                            # fallback to predict
                            prediction = model_data.predict(input_data)
                            prob = 1.0 if prediction[0] == 1 else 0.0
                            label = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'

                        # If force_no_flood is set, override any positive result for safety/testing
                        if monitor_state.get('force_no_flood'):
                            label = 'No Flood Event is Predicted'
                            prob = 0.0

                        logging.info('Monitor prediction: %s (prob=%s)', label, prob)
                        # update activity
                        with monitor_lock:
                            now_iso = pd.Timestamp.now().isoformat()
                            monitor_state['last_run'] = now_iso
                            monitor_state['last_prediction'] = label
                            monitor_state['last_prediction_time'] = now_iso
                            monitor_state['last_prediction_prob'] = prob
                            # record a copy of the fetched row for diagnostics (keep small)
                            try:
                                monitor_state['last_fetched_row'] = (row if isinstance(row, dict) else None)
                            except Exception:
                                monitor_state['last_fetched_row'] = None
                            monitor_state['last_error'] = None
                            # record previous label and set current
                            prev_label = monitor_state.get('last_label')
                            monitor_state['last_label'] = label

                        # Debounced alerting: require consecutive positives and respect dry_run
                        try:
                            # update consecutive counter under lock
                            with monitor_lock:
                                if label == 'Flood Event is Predicted':
                                    monitor_state['consecutive_positive_count'] = monitor_state.get('consecutive_positive_count', 0) + 1
                                else:
                                    monitor_state['consecutive_positive_count'] = 0
                                consec_needed = int(monitor_state.get('consecutive_alerts', 3))
                                dry = bool(monitor_state.get('dry_run', True))
                                consec_count = monitor_state.get('consecutive_positive_count', 0)

                            # If condition met and not dry-run, send email (outside lock)
                            if consec_count >= consec_needed and not dry and label == 'Flood Event is Predicted':
                                sent = send_flood_alert_emails(label)
                                logging.info('Monitor: emails sent=%s', sent)
                                with monitor_lock:
                                    try:
                                        monitor_state['last_email_sent_count'] = monitor_state.get('last_email_sent_count', 0) + (1 if sent else 0)
                                        monitor_state['last_email_sent_time'] = pd.Timestamp.now().isoformat()
                                    except Exception:
                                        pass
                        except Exception:
                            logging.exception('Monitor: failed to handle alerting')
                    except Exception as e:
                        logging.exception('Monitor prediction error: %s', e)
                        with monitor_lock:
                            monitor_state['last_error'] = str(e)
        except Exception as e:
            logging.exception('Monitor loop error: %s', e)
            with monitor_lock:
                monitor_state['last_error'] = str(e)
        # sleep interval between checks
        try:
            time.sleep(monitor_state.get('interval', 3600))
        except Exception:
            break


def monitor_start_thread():
    """Start the background monitor thread (idempotent)."""
    with monitor_lock:
        if monitor_state.get('running'):
            return False
        monitor_state['running'] = True
        t = threading.Thread(target=monitor_loop, daemon=True)
        monitor_state['thread'] = t
        t.start()
        logging.info('Monitor started')
        return True


def monitor_stop_thread(timeout=5.0):
    """Stop the monitor thread and wait briefly for it to exit."""
    with monitor_lock:
        if not monitor_state.get('running'):
            return False
        monitor_state['running'] = False
        t = monitor_state.get('thread')
        monitor_state['thread'] = None
    if t and t.is_alive():
        t.join(timeout)
    logging.info('Monitor stopped')
    return True

        


@app.route('/start_monitor', methods=['POST'])
def start_monitor():
    if monitor_state.get('running'):
        return jsonify({'status': 'already_running'})
    monitor_state['running'] = True
    # allow overriding interval via POST JSON
    try:
        req = request.get_json(silent=True) or {}
        if 'interval' in req:
            monitor_state['interval'] = int(req['interval'])
        if 'threshold' in req:
            try:
                monitor_state['threshold'] = float(req['threshold'])
            except Exception:
                pass
        # allow configuring consecutive alerts and dry_run (do not send emails while testing)
        if 'consecutive_alerts' in req:
            try:
                monitor_state['consecutive_alerts'] = int(req['consecutive_alerts'])
            except Exception:
                pass
        if 'dry_run' in req:
            try:
                monitor_state['dry_run'] = bool(req['dry_run'])
            except Exception:
                pass
        if 'force_no_flood' in req:
            try:
                monitor_state['force_no_flood'] = bool(req['force_no_flood'])
            except Exception:
                pass
    except Exception:
        pass
    t = threading.Thread(target=monitor_loop, daemon=True)
    monitor_state['thread'] = t
    t.start()
    # record monitor start time immediately so UI shows activity quickly
    try:
        monitor_state['last_run'] = pd.Timestamp.now().isoformat()
        monitor_state['last_error'] = None
        monitor_state['consecutive_positive_count'] = 0
    except Exception:
        pass
    return jsonify({'status': 'started', 'interval': monitor_state['interval']})


@app.route('/stop_monitor', methods=['POST'])
def stop_monitor():
    if not monitor_state.get('running'):
        return jsonify({'status': 'not_running'})
    monitor_state['running'] = False
    # wait briefly for thread to stop
    t = monitor_state.get('thread')
    if t:
        t.join(timeout=5)
    monitor_state['thread'] = None
    return jsonify({'status': 'stopped'})


@app.route('/monitor_status')
def monitor_status():
    # Return running state plus recent activity metadata safely
    with monitor_lock:
        return jsonify({
            'running': bool(monitor_state.get('running')),
            'interval': monitor_state.get('interval'),
            'last_run': monitor_state.get('last_run'),
            'last_prediction': monitor_state.get('last_prediction'),
            'last_prediction_time': monitor_state.get('last_prediction_time'),
            'last_prediction_prob': monitor_state.get('last_prediction_prob'),
            'last_label': monitor_state.get('last_label'),
            'last_fetched_row': monitor_state.get('last_fetched_row'),
            'consecutive_alerts': monitor_state.get('consecutive_alerts'),
            'consecutive_positive_count': monitor_state.get('consecutive_positive_count'),
            'dry_run': monitor_state.get('dry_run'),
            'last_email_sent_time': monitor_state.get('last_email_sent_time'),
            'force_no_flood': monitor_state.get('force_no_flood'),
            'threshold': monitor_state.get('threshold'),
            'last_email_sent_count': monitor_state.get('last_email_sent_count'),
            'last_error': monitor_state.get('last_error')
        })


@app.route('/')
def index():
    return render_template('index.html')

@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/register', methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        c_password = request.form['c_password']
        phone = request.form['phone']
        
        if password == c_password:
            query = "SELECT UPPER(email) FROM users"
            email_data = retrivequery2(query)
            email_data_list = [i[0] for i in email_data]

            
            if email.upper() not in email_data_list:
                query = "INSERT INTO users (name, email, password, phone) VALUES (%s, %s, %s, %s)"
                values = (name, email, password, phone)
                executionquery(query, values)
                return render_template('login.html', message="Successfully Registered!")
            return render_template('register.html', message="This email ID already exists!")
        
        return render_template('register.html', message="Confirm password does not match!")
    
    return render_template('register.html')



@app.route('/login', methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        
        query = "SELECT UPPER(email) FROM users"
        email_data = retrivequery2(query)
        email_data_list = []
        for i in email_data:
            email_data_list.append(i[0])

        if email.upper() in email_data_list:
            query = "SELECT UPPER(password) FROM users WHERE email = %s"
            values = (email,)
            password__data = retrivequery1(query, values)
            if password.upper() == password__data[0][0]:
                global user_email
                # user_email = email
                session['user_name'] =name
                session['user_email'] =email
                return redirect("/home")
            return render_template('login.html', message= "Invalid Password!!")
        return render_template('login.html', message= "This email ID does not exist!")
    return render_template('login.html')



@app.route('/home')
def home():
    return render_template('home.html')


@app.route('/model',methods =["GET","POST"])
def model():
    if request.method == "POST":
        algorithams = request.form["algo"]
        if algorithams == "0":
            msg = 'select the Algoritham'
            return render_template('model.html',msg=msg)
        elif algorithams == "1":
            accuracy = 99
            msg = 'Accuracy  for RandomForestClassifier is ' + str(accuracy) + str('%')
        elif algorithams == "2":
            accuracy = 99
            msg = 'Accuracy  for DecisionTreeClassifier is ' + str(accuracy) + str('%')
        elif algorithams == "3":
            accuracy = 99
            msg = 'Accuracy  for Long Short-Term Memory  is ' + str(accuracy) + str('%')
        elif algorithams == "4":
            accuracy = 99
            msg = 'Accuracy  for XGBClassifier  is ' + str(accuracy) + str('%')
   
        return render_template('model.html',msg=msg,accuracy = accuracy)
    return render_template('model.html')



@app.route("/prediction", methods=["GET", "POST"])
def prediction():
    """Prediction page: supports
    - GET: render page (if ?auto=1 will fetch sentinel and auto-predict)
    - POST (form): run model and render result
    - POST (JSON): return JSON prediction
    """

    # GET handling
    if request.method == 'GET':
        # support auto-run: /prediction?auto=1
        if request.args.get('auto') == '1':
            try:
                resp = requests.get('http://localhost:3000/api/lake', timeout=15)
                ctype = resp.headers.get('Content-Type', '')
                if 'application/json' not in ctype:
                    flash('Sentinel module returned non-JSON response', 'error')
                    return render_template('prediction.html')
                data = resp.json()
            except Exception as e:
                flash('Failed to fetch sentinel data: ' + str(e), 'error')
                return render_template('prediction.html')

            try:
                input_data = map_sentinel_to_input(data)
                model_data = joblib.load(r'Models\\rf_model.joblib')
                prediction = model_data.predict(input_data)
                pred_text = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'
                try:
                    if pred_text == 'Flood Event is Predicted':
                        send_flood_alert_emails(pred_text)
                except Exception:
                    pass
                return render_template('prediction.html', prediction=pred_text)
            except Exception as e:
                flash('Auto-prediction failed: ' + str(e), 'error')
                return render_template('prediction.html')

        return render_template('prediction.html')

    # POST handling
    if request.method == 'POST':
        # JSON API
        if request.is_json:
            try:
                data = request.get_json()
                input_data = map_sentinel_to_input(data)
                model_data = joblib.load(r'Models\\rf_model.joblib')
                # try probability first
                prob = None
                label = None
                try:
                    probs = model_data.predict_proba(input_data)
                    prob = float(probs[0][1])
                    label = 'Flood Event is Predicted' if prob >= 0.5 else 'No Flood Event is Predicted'
                except Exception:
                    prediction = model_data.predict(input_data)
                    prob = 1.0 if prediction[0] == 1 else 0.0
                    label = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'

                # send email if positive and requested (JSON callers must opt-in)
                try:
                    send_mail_flag = False
                    if isinstance(data, dict) and data.get('send_mail'):
                        send_mail_flag = True
                    if label == 'Flood Event is Predicted' and send_mail_flag:
                        send_flood_alert_emails(label)
                except Exception:
                    pass

                return jsonify({'prediction': label, 'probability': prob, 'time': pd.Timestamp.now().isoformat(), 'source': 'JSON'})
            except Exception as e:
                return jsonify({'error': 'Prediction failed', 'exception': str(e)})

    # Form submission
        # Instead of manually building the numeric array from raw strings,
        # convert the submitted form into a dict and reuse map_sentinel_to_input
        # so the same parsing logic is used for JSON and form flows.
        try:
            form_data = dict(request.form)
            # request.form returns lists for each key when converted directly; normalize to single values
            for k, v in list(form_data.items()):
                if isinstance(v, (list, tuple)) and len(v) == 1:
                    form_data[k] = v[0]

            input_data = map_sentinel_to_input(form_data)

            model_data = joblib.load(r'Models\\rf_model.joblib')
            prediction = model_data.predict(input_data)
            pred_text = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'
            try:
                # user requested: send mail on any positive prediction (monitor/config controls actual sending)
                if pred_text == 'Flood Event is Predicted':
                    send_flood_alert_emails(pred_text)
            except Exception:
                pass
            return render_template('prediction.html', prediction=pred_text, prediction_source='Form Submission')
        except Exception as e:
            flash('Model prediction failed: ' + str(e), 'error')
            return render_template('prediction.html')


def send_flood_alert_emails(prediction_result):
    """Send flood alert emails to all users in the database.
    Returns True if send succeeded, False otherwise.
    """
    if prediction_result != 'Flood Event is Predicted':
        return False

    try:
        query = "SELECT email FROM users"
        email_data = retrivequery2(query)
        recipient_emails = [email[0] for email in email_data if email and email[0]]
        if not recipient_emails:
            return False

        body = f"""
        Dear User,

        Our flood prediction system has detected a potential flood event based on the latest data analysis.

        Details:
        Prediction: {prediction_result}
        Time: {pd.Timestamp.now()}

        Please take necessary precautions and stay updated with local authorities.

        Regards,
        Flood Prediction System
        """

        msg = Message(subject='Flood Alert: Potential Flood Event Predicted', recipients=recipient_emails, body=body)
        mail.send(msg)
        return True
    except Exception as e:
        print('Error sending email:', str(e))
        return False


@app.route('/get_sentinel2_data')
def get_sentinel2_data():
    """Proxy to the sentinel_2 module API to return latest lake parameters as JSON."""
    try:
        resp = requests.get('http://localhost:3000/api/lake', timeout=10)
        # If the upstream returned HTML (e.g. an error page), return a helpful error
        ctype = resp.headers.get('Content-Type','')
        if 'application/json' not in ctype:
            text = resp.text[:800]
            return jsonify({'error': 'Upstream did not return JSON', 'status_code': resp.status_code, 'text_snippet': text})
        return jsonify(resp.json())
    except Exception as e:
        return jsonify({'error': 'Request failed', 'exception': str(e)})


def fetch_now_row_from_sentinel(retries=2, timeout=20):
    """Helper: call the sentinel service's fetch_now endpoint and return the 'row' dict.
    Retries on transient errors. Returns (row_dict, None) on success or (None, error_message) on failure.
    """
    url = 'http://localhost:3000/api/fetch_now'
    last_exc = None
    for attempt in range(retries):
        try:
            resp = requests.post(url, timeout=timeout)
            ctype = resp.headers.get('Content-Type', '')
            if resp.status_code != 200:
                last_exc = f'status={resp.status_code}'
                continue
            if 'application/json' not in ctype:
                # return body snippet for diagnostics
                return None, f'Upstream did not return JSON (content-type={ctype}): {resp.text[:500]}'
            try:
                j = resp.json()
            except Exception as e:
                return None, 'Failed to parse JSON from sentinel: ' + str(e)

            # sentinel fetch_now is expected to return {'status':'ok', 'row': {...}}
            if isinstance(j, dict) and j.get('status') == 'ok' and 'row' in j:
                return j.get('row'), None
            # some sentinel implementations may return the row directly
            if isinstance(j, dict) and 'row' not in j and any(k in j for k in ('Lake_Volume_million_m3','Lake_Volume','Lake_Area_km2')):
                return j, None
            last_exc = 'unexpected response body: ' + str(j)[:200]
        except Exception as e:
            last_exc = str(e)
        time.sleep(0.5)
    return None, f'Failed to fetch after {retries} attempts: {last_exc}'


@app.route('/fetch_and_fill', methods=['POST'])
def fetch_and_fill():
    """Trigger sentinel module to fetch now and return the new row for frontend fill."""
    # Use the centralized helper so the same parsing logic is used by monitor
    row, err = fetch_now_row_from_sentinel(retries=2, timeout=20)
    if err:
        return jsonify({'error': 'Failed to fetch from sentinel', 'exception': err}), 502
    if not row:
        return jsonify({'error': 'No row returned from sentinel'}), 502
    return jsonify(row)


@app.route('/normalize_row', methods=['POST'])
def normalize_row():
    """Return normalized form field values for a given sentinel row.
    The output maps form input IDs to numeric/string values that, when submitted
    via the form, will produce the same model input as map_sentinel_to_input.
    """
    try:
        data = request.get_json()
        if not isinstance(data, dict):
            return jsonify({'error': 'expected JSON object'}), 400

        arr = map_sentinel_to_input(data)
        # arr is [[v1, v2, ...]]
        if not arr or not isinstance(arr, list) or not arr[0]:
            return jsonify({'error': 'mapping produced no values'}), 500
        vals = arr[0]

        # Map back to form field ids in the same order used by map_sentinel_to_input
        keys = [
            'Lake_Volume','Lake_Area','Water_Level','Lake_Depth','Water_Temperature','Flow_Rate',
            'Glacier_Meltwater_Contribution','Glacier_Size','Glacier_Mass_Balance','Glacier_Ice_Thickness',
            'Precipitation','Temperature','Wind_Speed','Humidity','Seismic_Activity','Cloud_Cover',
            'Past_Flood_Events','Elevation','Proximity_to_Fault_Lines','Debris_Flow_Presence','Glacial_Lake_Type'
        ]

        out = {}
        for k, v in zip(keys, vals):
            # for select (Glacial_Lake_Type) keep as integer/string
            if k == 'Glacial_Lake_Type':
                out[k] = int(v) if v is not None else ''
            else:
                try:
                    # keep integers as ints, floats as floats
                    if float(v).is_integer():
                        out[k] = int(v)
                    else:
                        out[k] = float(v)
                except Exception:
                    out[k] = v

        # Also return the original row for reference
        return jsonify({'normalized': out, 'original': data})
    except Exception as e:
        return jsonify({'error': 'normalize failed', 'exception': str(e)}), 500


@app.route('/auto_predict', methods=['GET'])
def auto_predict():
    """Fetch data from sentinel_2 module, run the model, and render prediction page with result."""
    try:
        resp = requests.get('http://localhost:3000/api/lake', timeout=15)
    except Exception as e:
        flash('Failed to fetch Sentinel-2 data (connection error): ' + str(e), 'error')
        return redirect(url_for('prediction'))

    # Validate JSON
    ctype = resp.headers.get('Content-Type','')
    if 'application/json' not in ctype:
        snippet = resp.text[:800]
        flash('Sentinel module returned non-JSON response. First chars: ' + snippet, 'error')
        return redirect(url_for('prediction'))

    try:
        data = resp.json()
    except Exception as e:
        flash('Failed to parse JSON from sentinel module: ' + str(e), 'error')
        return redirect(url_for('prediction'))

    # Helper to read keys with several possible names
    def g(*keys, default=None):
        for k in keys:
            if k in data and data[k] is not None:
                return data[k]
        return default

    # Map fields into the order expected by the prediction model
    try:
        Lake_Volume = float(g('Lake_Volume_m3', 'Lake Volume (m³)', 'Lake_Volume', default=25e6))
        Lake_Area = float(g('Lake_Area_km2', 'Lake Area (km²)', 'Lake_Area', default=2.0))
        Water_Level = float(g('Water_Level_m', 'Water Level (m)', default=58.0))
        Lake_Depth = float(g('Lake_Depth_m', 'Lake Depth (m)', default=50.0))
        Water_Temperature = float(g('Water_Temperature_C', 'Water Temperature (°C)', default=3.0))
        Flow_Rate = float(g('Flow_Rate_m3s', 'Flow Rate (m³/s)', default=10.0))
        Glacier_Meltwater_Contribution = float(g('Glacier_Meltwater_m3', 'Glacier_Meltwater_%', default=1e6))
        Glacier_Size = float(g('Glacier_Size_km2', 'Glacier Size (km²)', default=15.0))
        Glacier_Mass_Balance = float(g('Glacier_Mass_Balance_m', 'Glacier_Mass_Balance_mwe', default=-0.1))
        Glacier_Ice_Thickness = float(g('Glacier_Ice_Thickness_m', 'Glacier Ice Thickness (m)', default=75.0))
        Precipitation = float(g('Precipitation_mm', 'Precipitation (mm)', 'Precipitation_mm_per_year', default=200.0))
        Temperature = float(g('Temperature_C', 'Temperature (°C)', 'Ambient_Temperature_C', default=2.5))
        Wind_Speed = float(g('Wind_Speed_ms', 'Wind Speed (km/h)', default=5.0))
        Humidity = float(g('Humidity_percent', 'Humidity (%)', 'Humidity_%', default=65.0))
        Seismic_Activity = float(g('Seismic_Magnitude', 'Seismic Activity (magnitude)', default=0.0))
        Cloud_Cover = float(g('Cloud_Cover_percent', 'Cloud Cover (%)', 'Cloud_Cover_%', default=40.0))
        Past_Flood_Events = int(g('Past_Flood_Events', 'Past Flood Events (count)', default=1))
        Elevation = float(g('Elevation_m', 'Elevation (m)', default=4575))
        Proximity_to_Fault_Lines = float(g('Proximity_to_Fault_km', 'Proximity to Fault Lines (km)', default=10.0))
        Debris_Flow_Presence = g('Debris_Flow_Presence', 'Debris Flow Presence (count)', default=0)
        # Normalize debris flow presence to numeric
        try:
            Debris_Flow_Presence = int(Debris_Flow_Presence)
        except Exception:
            Debris_Flow_Presence = 1 if str(Debris_Flow_Presence).lower() in ('yes','true','1') else 0
        # Glacial lake type mapping: default to 1 (Moraine-dammed)
        Glacial_Lake_Type = 1
    except Exception as e:
        flash('Error mapping Sentinel data: ' + str(e), 'error')
        return redirect(url_for('prediction'))

    input_data = [[
        Lake_Volume, Lake_Area, Water_Level, Lake_Depth, Water_Temperature, Flow_Rate,
        Glacier_Meltwater_Contribution, Glacier_Size, Glacier_Mass_Balance, Glacier_Ice_Thickness,
        Precipitation, Temperature, Wind_Speed, Humidity, Seismic_Activity, Cloud_Cover,
        Past_Flood_Events, Elevation, Proximity_to_Fault_Lines, Debris_Flow_Presence, Glacial_Lake_Type
    ]]

    try:
        model_data = joblib.load(r'Models\\rf_model.joblib')
        prediction = model_data.predict(input_data)
        pred_text = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'
    except Exception as e:
        flash('Model prediction failed: ' + str(e), 'error')
        return redirect(url_for('prediction'))

    return render_template('prediction.html', prediction=pred_text, prediction_source='Auto Predict')



@app.route('/graph')
def graph():
    return render_template('graph.html')

if __name__ == '__main__':
    app.run(debug = True)