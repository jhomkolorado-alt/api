import sqlite3
from datetime import datetime, timedelta
from flask import Flask, redirect, render_template, request, session
import requests
from apscheduler.schedulers.background import BackgroundScheduler

app = Flask(__name__)
app.secret_key = "clave_secreta_para_el_hospital_boarding_school"

TELEGRAM_TOKEN = "8355707527:AAGvXue1Ja0fhdk8v6BuLkzv8uNyKX1haDY"


# ==========================================
# LÓGICA DE TELEGRAM Y ROBOT INTELIGENTE DE FONDO
# ==========================================

def enviar_alerta_telegram(medicamento, dosis, chat_id_destino):
    mensaje = f"""
\U0001F6A8 *¡ATENCIÓN! HORA DE TU MEDICAMENTO* \U0001F6A8 

\U0001F475 Es momento de tomar: *{medicamento}*
\U00001F48A Dosis: *{dosis}*
\U000023F0 Hora programada: {datetime.now().strftime('%H:%M')}
    """
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id_destino, "text": mensaje, "parse_mode": "Markdown"}
    try:
        requests.post(url, data=payload)
    except Exception as e:
        print(f"Error enviando Telegram: {e}")


def revisar_y_enviar_alertas():
    hora_actual = datetime.now().strftime("%H:%M")
    fecha_hoy = datetime.now().date()
    
    conexion = sqlite3.connect("hospital_multiusuario.db")
    cursor = conexion.cursor()
    
    cursor.execute("""
        SELECT r.medicamento, r.dosis, p.telegram_chat_id, r.fecha_inicio, r.duracion_dias 
        FROM recetas r
        JOIN pacientes p ON r.paciente_dpi = p.dpi
        WHERE r.hora_alerta = ?
    """, (hora_actual,))
    
    alertas_candidatas = cursor.fetchall()
    conexion.close()
    
    for alerta in alertas_candidatas:
        medicamento = alerta[0]
        dosis = alerta[1]
        chat_id = alerta[2]
        fecha_inicio_str = alerta[3]
        duracion_dias = int(alerta[4])
        
        fecha_inicio = datetime.strptime(fecha_inicio_str, "%Y-%m-%d").date()
        fecha_fin = fecha_inicio + timedelta(days=duracion_dias)
        
        if fecha_inicio <= fecha_hoy <= fecha_fin:
            print(f"Receta vigente. Enviando Telegram para {medicamento}...")
            enviar_alerta_telegram(medicamento, dosis, chat_id)


def inicializar_base_datos():
    conexion = sqlite3.connect("hospital_multiusuario.db")
    cursor = conexion.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            usuario TEXT UNIQUE NOT NULL,
            clave TEXT NOT NULL
        )
    """)
    
    # MODIFICACIÓN: El DPI ahora es la Clave Primaria (TEXT para evitar que colapse con números grandes)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pacientes (
            dpi TEXT PRIMARY KEY,
            doctor_id INTEGER NOT NULL,
            nombre_paciente TEXT NOT NULL,
            telegram_chat_id TEXT NOT NULL,
            FOREIGN KEY(doctor_id) REFERENCES usuarios(id)
        )
    """)

    # MODIFICACIÓN: Cambiamos paciente_id por paciente_dpi para mantener la relación intacta
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS recetas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paciente_dpi TEXT NOT NULL,
            medicamento TEXT NOT NULL,
            dosis TEXT NOT NULL,
            hora_alerta TEXT NOT NULL,
            fecha_inicio TEXT NOT NULL,
            duracion_dias INTEGER NOT NULL,
            FOREIGN KEY(paciente_dpi) REFERENCES pacientes(dpi)
        )
    """)
    conexion.commit()
    conexion.close()


# ==========================================
# RUTAS DE CONTROL DE FLASK
# ==========================================

@app.route("/")
def home():
    if "doctor_id" in session:
        conexion = sqlite3.connect("hospital_multiusuario.db")
        cursor = conexion.cursor()
        
        # 1. Lista de pacientes usando el DPI como identificador del elemento
        cursor.execute("SELECT dpi, nombre_paciente FROM pacientes WHERE doctor_id = ?", (session["doctor_id"],))
        mis_pacientes = cursor.fetchall()
        
        opciones_pacientes_html = ""
        for pac in mis_pacientes:
            opciones_pacientes_html += f'<option value="{pac[0]}">{pac[1]} (DPI: {pac[0]})</option>'

        # 2. Lista de recetas ordenadas por el nombre del Paciente
        cursor.execute("""
            SELECT r.id, p.nombre_paciente, r.medicamento, r.dosis, r.hora_alerta, r.fecha_inicio, r.duracion_dias, p.telegram_chat_id, p.dpi
            FROM recetas r
            JOIN pacientes p ON r.paciente_dpi = p.dpi
            WHERE p.doctor_id = ?
            ORDER BY p.nombre_paciente ASC
        """, (session["doctor_id"],))
        recetas_programadas = cursor.fetchall()
        conexion.close()
        
        # Construimos las filas dinámicas incluyendo el campo DPI visible
        filas_html = ""
        for r in recetas_programadas:
            filas_html += f"""
            <tr align="center" class="fila-paciente" data-buscar="{r[1].lower()} {r[8]}" data-paciente-id="{r[8]}">
                <td><code>{r[8]}</code></td>
                <td><b>{r[1]}</b></td>
                <td align="left">{r[2]}</td>
                <td align="left"><mark>{r[3]}</mark></td>
                <td><b>{r[4]} hs</b></td>
                <td>{r[5]}</td>
                <td><b>{r[6]} días</b></td>
                <td>
                    <button type="button" onclick="cargarEdicion('{r[0]}', '{r[2]}', '{r[3]}', '{r[4]}', '{r[6]}')">✏️ Modificar</button>
                </td>
            </tr>
            """
        if not recetas_programadas:
            filas_html = "<tr><td colspan='8' align='center'>No hay fórmulas médicas asignadas todavía.</td></tr>"
            
        return render_template("index.html", 
                               logueado=True, 
                               nombre_doctor=session["doctor_nombre"], 
                               opciones_pacientes=opciones_pacientes_html, 
                               tabla_pacientes=filas_html)
    
    return render_template("index.html", logueado=False)


@app.route("/registrar_doctor", methods=["POST"])
def registrar_doctor():
    nombre = request.form.get("nombre").strip()
    usuario = request.form.get("usuario").strip()
    clave = request.form.get("clave").strip()
    
    if nombre and usuario and clave:
        try:
            conexion = sqlite3.connect("hospital_multiusuario.db")
            cursor = conexion.cursor()
            cursor.execute("INSERT INTO usuarios (nombre, usuario, clave) VALUES (?, ?, ?)", (nombre, usuario, clave))
            conexion.commit()
            conexion.close()
        except sqlite3.IntegrityError:
            return "<h3>El usuario ya existe.</h3><a href='/'>Volver</a>"
    return redirect("/")


@app.route("/login", methods=["POST"])
def login():
    usuario = request.form.get("usuario").strip()
    clave = request.form.get("clave").strip()
    
    conexion = sqlite3.connect("hospital_multiusuario.db")
    cursor = conexion.cursor()
    cursor.execute("SELECT id, nombre FROM usuarios WHERE usuario = ? AND clave = ?", (usuario, clave))
    doctor = cursor.fetchone()
    conexion.close()
    
    if doctor:
        session["doctor_id"] = doctor[0]
        session["doctor_nombre"] = doctor[1]
    return redirect("/")


@app.route("/registrar_paciente_puro", methods=["POST"])
def registrar_paciente_puro():
    if "doctor_id" not in session:
        return redirect("/")
        
    dpi = request.form.get("dpi").strip()
    nombre_p = request.form.get("nombre_paciente").strip()
    chat_id = request.form.get("chat_id").strip()
    
    if dpi and nombre_p and chat_id:
        try:
            conexion = sqlite3.connect("hospital_multiusuario.db")
            cursor = conexion.cursor()
            cursor.execute("INSERT INTO pacientes (dpi, doctor_id, nombre_paciente, telegram_chat_id) VALUES (?, ?, ?, ?)", 
                           (dpi, session["doctor_id"], nombre_p, chat_id))
            conexion.commit()
            conexion.close()
        except sqlite3.IntegrityError:
            return "<h3>Error: Ya existe un paciente registrado con ese número de DPI.</h3><a href='/'>Volver</a>"
    return redirect("/")


@app.route("/asignar_receta", methods=["POST"])
def asignar_receta():
    if "doctor_id" not in session:
        return redirect("/")
        
    paciente_dpi = request.form.get("paciente_dpi")
    med = request.form.get("medicamento").strip()
    dos = request.form.get("dosis").strip()
    hora = request.form.get("hora_alerta").strip()
    duracion = request.form.get("duracion_dias")
    fecha_hoy = datetime.now().strftime("%Y-%m-%d")
    
    if paciente_dpi and med and dos and hora and duracion:
        conexion = sqlite3.connect("hospital_multiusuario.db")
        cursor = conexion.cursor()
        cursor.execute("""
            INSERT INTO recetas (paciente_dpi, medicamento, dosis, hora_alerta, fecha_inicio, duracion_dias) 
            VALUES (?, ?, ?, ?, ?, ?)
        """, (paciente_dpi, med, dos, hora, fecha_hoy, duracion))
        conexion.commit()
        conexion.close()
    return redirect("/")


@app.route("/actualizar_receta", methods=["POST"])
def actualizar_receta():
    if "doctor_id" not in session:
        return redirect("/")
        
    receta_id = request.form.get("receta_id")
    med = request.form.get("medicamento").strip()
    dos = request.form.get("dosis").strip()
    hora = request.form.get("hora_alerta").strip()
    duracion = request.form.get("duracion_dias")
    
    if receta_id and med and dos and hora and duracion:
        conexion = sqlite3.connect("hospital_multiusuario.db")
        cursor = conexion.cursor()
        cursor.execute("""
            UPDATE recetas 
            SET medicamento = ?, dosis = ?, hora_alerta = ?, duracion_dias = ? 
            WHERE id = ?
        """, (med, dos, hora, duracion, receta_id))
        conexion.commit()
        conexion.close()
    return redirect("/")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


scheduler = BackgroundScheduler()
scheduler.add_job(func=revisar_y_enviar_alertas, trigger="interval", minutes=1)
scheduler.start()

if __name__ == "__main__":
    inicializar_base_datos()
    app.run(debug=True, use_reloader=False)
