from flask import Flask, render_template, redirect, request, url_for, send_file, session, flash
from flask_mail import Mail, Message
import mysql.connector, os, joblib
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
app.secret_key = "hii"

# Flask-Mail configuration
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'pranavmoreji@gmail.com'   # sender email
app.config['MAIL_PASSWORD'] = 'ueynoldgsuqpnvoi'
app.config['MAIL_DEFAULT_SENDER'] = 'pranavmoreji@gmail.com' 

mail = Mail(app)

mydb = mysql.connector.connect(
    host="localhost",
    user="root",
    password="",
    port="3306",
    database='db'
)

mycursor = mydb.cursor()

def executionquery(query, values):
    mycursor.execute(query, values)
    mydb.commit()
    return

def retrivequery1(query, values):
    mycursor.execute(query, values)
    data = mycursor.fetchall()
    return data

def retrivequery2(query):
    mycursor.execute(query)
    data = mycursor.fetchall()
    return data

def send_flood_alert_emails(prediction_result):
    if prediction_result == 'Flood Event is Predicted':

        query = "SELECT email FROM users"
        email_data = retrivequery2(query)
        recipient_emails = [email[0] for email in email_data]
        
        if recipient_emails:
            msg = Message(
                subject='Flood Alert: Potential Flood Event Predicted',
                recipients=recipient_emails,
                body=f"""
                Dear User,
                
                Our flood prediction system has detected a potential flood event based on the latest data analysis.
                
                Details:
                Prediction: {prediction_result}
                Time: {pd.Timestamp.now()}
                
                Please take necessary precautions and stay updated with local authorities.
                
                Regards,
                Flood Prediction System
                """
            )
            try:
                mail.send(msg)
                return True
            except Exception as e:
                print(f"Error sending email: {str(e)}")
                return False
    return False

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
                session['user_name'] = name
                session['user_email'] = email
                return redirect("/home")
            return render_template('login.html', message="Invalid Password!!")
        return render_template('login.html', message="This email ID does not exist!")
    return render_template('login.html')

@app.route('/home')
def home():
    return render_template('home.html')

@app.route('/model', methods=["GET", "POST"])
def model():
    if request.method == "POST":
        algorithams = request.form["algo"]
        if algorithams == "0":
            msg = 'select the Algoritham'
            return render_template('model.html', msg=msg)
        elif algorithams == "1":
            accuracy = 99
            msg = 'Accuracy for RandomForestClassifier is ' + str(accuracy) + str('%')
        elif algorithams == "2":
            accuracy = 99
            msg = 'Accuracy for DecisionTreeClassifier is ' + str(accuracy) + str('%')
        elif algorithams == "3":
            accuracy = 99
            msg = 'Accuracy for Long Short-Term Memory is ' + str(accuracy) + str('%')
        elif algorithams == "4":
            accuracy = 99
            msg = 'Accuracy for XGBClassifier is ' + str(accuracy) + str('%')
   
        return render_template('model.html', msg=msg, accuracy=accuracy)
    return render_template('model.html')

@app.route('/prediction', methods=["GET", "POST"])
def prediction():
    if request.method == "POST":
        Lake_Volume = request.form['Lake_Volume']
        Lake_Area = request.form['Lake_Area']
        Water_Level = request.form['Water_Level']
        Lake_Depth = request.form['Lake_Depth']
        Water_Temperature = request.form['Water_Temperature']
        Flow_Rate = request.form['Flow_Rate']
        Glacier_Meltwater_Contribution = request.form['Glacier_Meltwater_Contribution']
        Glacier_Size = request.form['Glacier_Size']
        Glacier_Mass_Balance = request.form['Glacier_Mass_Balance']
        Glacier_Ice_Thickness = request.form['Glacier_Ice_Thickness']
        Precipitation = request.form['Precipitation']
        Temperature = request.form['Temperature']
        Wind_Speed = request.form['Wind_Speed']
        Humidity = request.form['Humidity']
        Seismic_Activity = request.form['Seismic_Activity']
        Cloud_Cover = request.form['Cloud_Cover']
        Past_Flood_Events = request.form['Past_Flood_Events']
        Elevation = request.form['Elevation']
        Proximity_to_Fault_Lines = request.form['Proximity_to_Fault_Lines']
        Debris_Flow_Presence = request.form['Debris_Flow_Presence']
        Glacial_Lake_Type = request.form['Glacial_Lake_Type']

        input_data = [[Lake_Volume, Lake_Area, Water_Level, Lake_Depth, Water_Temperature, Flow_Rate, Glacier_Meltwater_Contribution,
                       Glacier_Size, Glacier_Mass_Balance, Glacier_Ice_Thickness, Precipitation, Temperature, Wind_Speed, Humidity,
                       Seismic_Activity, Cloud_Cover, Past_Flood_Events, Elevation, Proximity_to_Fault_Lines, Debris_Flow_Presence, Glacial_Lake_Type]]

        model_data = joblib.load(r'Models\rf_model.joblib')
        prediction = model_data.predict(input_data)
        prediction_result = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'
        
        # Send email alert if flood is predicted
        email_sent = send_flood_alert_emails(prediction_result)
        if email_sent:
            flash('Flood alert emails sent successfully to registered users!', 'success')
        elif prediction_result == 'Flood Event is Predicted':
            flash('Failed to send flood alert emails.', 'error')

        return render_template('prediction.html', prediction=prediction_result)

    return render_template('prediction.html')

@app.route('/graph')
def graph():
    return render_template('graph.html')


# --- CONFIGURE THIS URL TO MATCH THE PORT OF YOUR SENTINEL_2 MODULE ---
SENTINEL2_API_URL = 'http://127.0.0.1:3000/api/lake'  # Changed to port 3000

@app.route('/get_sentinel2_data')
def get_sentinel2_data():
    import requests
    try:
        response = requests.get(SENTINEL2_API_URL)
        response.raise_for_status()
        params = response.json()
        return params
    except Exception as e:
        return {'error': str(e)}, 500

@app.route('/auto_predict')
def auto_predict():
    import requests
    import csv
    try:
        response = requests.get(SENTINEL2_API_URL)
        response.raise_for_status()
        params = response.json()
    except Exception as e:
        flash(f'Error fetching data from Sentinel-2 module at {SENTINEL2_API_URL}: {e}', 'error')
        return render_template('prediction.html')

    # Encode categorical fields
    seismic_map = {'Low': 0, 'Moderate': 1}
    debris_map = {'No': 0, 'Yes': 1}
    lake_type_map = {'Moraine-dammed': 0}  # Add more if needed

    csv_fields = [
        'Lake_Volume', 'Lake_Area', 'Water_Level', 'Lake_Depth', 'Water_Temperature', 'Flow_Rate',
        'Glacier_Meltwater_Contribution', 'Glacier_Size', 'Glacier_Mass_Balance', 'Glacier_Ice_Thickness',
        'Precipitation', 'Temperature', 'Wind_Speed', 'Humidity', 'Seismic_Activity', 'Cloud_Cover',
        'Past_Flood_Events', 'Elevation', 'Proximity_to_Fault_Lines', 'Debris_Flow_Presence', 'Glacial_Lake_Type'
    ]
    data_row = [
        params.get('Lake_Volume_million_m3', ''),
        params.get('Lake_Area_km2', ''),
        params.get('Water_Level_m', ''),
        params.get('Lake_Depth_m', ''),
        params.get('Water_Temperature_C', ''),
        params.get('Flow_Rate_m3s', ''),
        params.get('Glacier_Meltwater_%', ''),
        params.get('Glacier_Size_km2', ''),
        params.get('Glacier_Mass_Balance_mwe', ''),
        params.get('Glacier_Ice_Thickness_m', ''),
        params.get('Precipitation_mm_per_year', ''),
        params.get('Ambient_Temperature_C', ''),
        params.get('Wind_Speed_ms', ''),
        params.get('Humidity_%', ''),
        seismic_map.get(params.get('Seismic_Activity', 'Low'), 0),
        params.get('Cloud_Cover_%', ''),
        params.get('Past_Flood_Events', ''),
        params.get('Elevation_m', ''),
        params.get('Proximity_to_Fault_km', ''),
        debris_map.get(params.get('Debris_Flow_Presence', 'No'), 0),
        lake_type_map.get(params.get('Glacial_Lake_Type', 'Moraine-dammed'), 0)
    ]
    csv_path = os.path.join(os.path.dirname(__file__), 'auto_predict.csv')
    with open(csv_path, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(csv_fields)
        writer.writerow(data_row)

    input_data = [data_row]
    model_data = joblib.load(r'Models/rf_model.joblib')
    prediction = model_data.predict(input_data)
    prediction_result = 'Flood Event is Predicted' if prediction[0] == 1 else 'No Flood Event is Predicted'

    email_sent = send_flood_alert_emails(prediction_result)
    if email_sent:
        flash('Flood alert emails sent successfully to registered users!', 'success')
    elif prediction_result == 'Flood Event is Predicted':
        flash('Failed to send flood alert emails.', 'error')

    return render_template('prediction.html', prediction=prediction_result)

if __name__ == '__main__':
    app.run(debug=True)