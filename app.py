import streamlit as st  
import os  
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd  
import base64
import requests
import psycopg2
from psycopg2.extras import RealDictCursor

# Carga de variables de entorno seguras (Render / .env local)
from dotenv import load_dotenv
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
BREVO_API_KEY = os.getenv("BREVO_API_KEY")
CLAVE_CANCELACION = os.getenv("CLAVE_CANCELACION")
ZONA_HORARIA = ZoneInfo("America/Argentina/Buenos_Aires")

AULAS_RECURSOS = [  
    "Equipo de Sonido Grande", "Equipo de Sonido Chico",  
    "Laboratorio", "Salón de Usos Múltiples (SUM)",   
    "Proyector Móvil A", "Proyector Móvil B", 
    "Biblioteca", "Notebooks", "Biblioteca + Notebooks",
    "Tablets"  
]  

TURNOS = [  
    # --- TURNO MAÑANA ---  
    "07:00 AM - 08:20 AM (Módulos 1 y 2 - Mañana)",  
    "08:30 AM - 09:50 AM (Módulos 3 y 4 - Mañana)",  
    "10:00 AM - 11:20 AM (Módulos 5 y 6 - Mañana)",  
    "11:20 AM - 12:00 PM (Módulos 7 y 8 - Mañana)",  
    "12:00 PM - 12:40 PM (Módulo 9 Final - Mañana)",  
    # --- TURNO TARDE ---  
    "01:00 PM - 02:20 PM (Módulos 1 y 2 - Tarde)",  
    "02:30 PM - 03:50 PM (Módulos 3 y 4 - Tarde)",  
    "04:00 PM - 05:20 PM (Módulos 5 y 6 - Tarde)",  
    "05:20 PM - 06:00 PM (Módulos 7 y 8 - Tarde)",  
    "06:00 PM - 06:40 PM (Módulo 9 Final - Tarde)"  
]  

def obtener_hoy_ar():
    """Devuelve la fecha actual en Argentina (YYYY-MM-DD)"""
    return datetime.now(ZONA_HORARIA).date()

def obtener_conexion():
    """Crea una conexión directa a PostgreSQL usando DATABASE_URL"""
    if not DATABASE_URL:
        return None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode='require')
        return conn
    except Exception as e:
        print(f"Error conectando a la base de datos: {e}")
        return None

def inicializar_tabla():
    """Asegura que la tabla reservas exista en Postgres con campos en formato TEXT para evitar conflictos"""
    conn = obtener_conexion()
    if conn:
        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS reservas (
                        id SERIAL PRIMARY KEY,
                        profesor TEXT,
                        email TEXT,
                        fecha TEXT,
                        recurso TEXT,
                        turno TEXT,
                        registro TEXT
                    );
                """)
                conn.commit()
        except Exception as e:
            print(f"Error al inicializar la tabla: {e}")
        finally:
            conn.close()

# Inicializar tabla al arrancar
inicializar_tabla()

def cargar_reservas():  
    """Elimina reservas de fechas pasadas y carga las vigentes de hoy en adelante"""
    conn = obtener_conexion()
    if not conn:
        return []
    hoy_str = obtener_hoy_ar().strftime("%Y-%m-%d")
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("DELETE FROM reservas WHERE fecha < %s;", (hoy_str,))
            conn.commit()
            cursor.execute("SELECT * FROM reservas WHERE fecha >= %s ORDER BY fecha ASC;", (hoy_str,))
            return cursor.fetchall()
    except Exception as e:
        st.error(f"Error al leer la base de datos: {e}")
        return []
    finally:
        conn.close()

def guardar_reserva_db(nueva_reserva):  
    """Inserta una nueva reserva en PostgreSQL"""
    conn = obtener_conexion()
    if not conn:
        return False
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO reservas (profesor, email, fecha, recurso, turno, registro)
                VALUES (%s, %s, %s, %s, %s, %s);
            """, (
                nueva_reserva["profesor"],
                nueva_reserva["email"],
                str(nueva_reserva["fecha"]),
                nueva_reserva["recurso"],
                nueva_reserva["turno"],
                str(nueva_reserva["registro"])
            ))
            conn.commit()
            return True
    except Exception as e:
        st.error(f"Error al guardar en la base de datos: {e}")
        return False
    finally:
        conn.close()

def eliminar_reserva_db(reserva_id):
    """Elimina una reserva por su ID único"""
    conn = obtener_conexion()
    if not conn:
        return False
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM reservas WHERE id = %s;", (reserva_id,))
            conn.commit()
            return True
    except Exception as e:
        st.error(f"Error al eliminar de la base de datos: {e}")
        return False
    finally:
        conn.close()

def get_base64_image(image_path):
    if os.path.exists(image_path):
        with open(image_path, "rb") as img_file:
            return base64.b64encode(img_file.read()).decode()
    return None

def enviar_correo_brevo(destinatario, docente, recurso, fecha, turno):
    """Envía el correo de confirmación utilizando la API HTTP de Brevo"""
    if not destinatario or "@" not in destinatario or not BREVO_API_KEY:
        return
    
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; color: #1e293b; padding: 20px; border: 1px solid #e2e8f0; border-radius: 8px;">
        <h2 style="color: #0b1c3c; margin-top: 0;">Instituto Inmaculada Concepción</h2>
        <h3 style="color: #d97706;">Confirmación de Reserva de Recurso</h3>
        <p>Estimado/a <strong>{docente}</strong>,</p>
        <p>Su solicitud ha sido registrada con éxito en el sistema digital institucional.</p>
        <ul style="line-height: 1.6;">
            <li><strong>Recurso / Espacio:</strong> {recurso}</li>
            <li><strong>Fecha:</strong> {fecha}</li>
            <li><strong>Bloque Horario:</strong> {turno}</li>
            <li><strong>Estado:</strong> SOLICITADO</li>
        </ul>
        <p style="font-size: 0.85rem; color: #64748b; margin-top: 20px;">Este es un mensaje automático del sistema de reservas escolares.</p>
    </div>
    """
    
    payload = {
        "sender": {"name": "Sistema de Reservas IIC", "email": "alanaco374@gmail.com"},
        "to": [{"email": destinatario, "name": docente}],
        "subject": f"Reserva Confirmada: {recurso} ({fecha})",
        "htmlContent": html_content
    }
    
    try:
        requests.post(url, json=payload, headers=headers, timeout=10)
    except Exception as e:
        print(f"Error al conectar con la API de Brevo: {e}")

def verificar_conflicto_recurso(recurso_solicitado, recurso_existente):
    """Comprueba si dos recursos entran en conflicto (incluyendo Biblioteca + Notebooks)"""
    if recurso_solicitado == recurso_existente:
        return True
    
    grupo_biblio = {"Biblioteca", "Notebooks", "Biblioteca + Notebooks"}
    if recurso_solicitado in grupo_biblio and recurso_existente in grupo_biblio:
        if "Biblioteca + Notebooks" in (recurso_solicitado, recurso_existente):
            return True
            
    return False

# Configuración de página  
st.set_page_config(page_title="Gestión de Espacios - IIC", page_icon="🏫", layout="centered")  

# Estilos CSS avanzados para fondo claro, tipografía nítida y pestañas oscuras legibles
st.markdown("""
<style>
    @import url('https://googleapis.com');
    
    .stApp {
        background-color: #f8fafc !important;
        color: #1e293b !important;
        font-family: 'Plus Jakarta Sans', sans-serif !important;
    }
    
    .header-container {
        display: flex;
        align-items: center;
        gap: 20px;
        background: #ffffff;
        padding: 20px;
        border-radius: 12px;
        border-bottom: 3px solid #E6C653;
        box-shadow: 0 2px 10px rgba(0,0,0,0.04);
        margin-bottom: 25px;
    }
    
    .header-logo {
        height: 85px;
        width: auto;
        image-rendering: -webkit-optimize-contrast;
        image-rendering: crisp-edges;
    }

    .stTabs [data-baseweb="tab"] {
        color: #0b1c3c !important;
        font-weight: 700 !important;
    }
    
    .stTabs [data-baseweb="tab"] p {
        color: #0b1c3c !important;
    }

    div[data-testid="stVerticalBlock"] > div[data-testid="stContainer"] {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.02);
    }

    label, .stTextInput label, .stSelectbox label, .stDateInput label {
        color: #1e293b !important;
        font-weight: 600 !important;
    }

    .stButton>button {
        font-weight: 600;
        border-radius: 8px;
    }
</style>
""", unsafe_allow_html=True)

hoy_ar = obtener_hoy_ar()
reservas_actuales = cargar_reservas()  

# --- ENCABEZADO INSTITUCIONAL CON LOGO NÍTIDO ---
logo_b64 = get_base64_image("LOGO.png")

if logo_b64:
    header_html = f"""
    <div class="header-container">
        <img src="data:image/png;base64,{logo_b64}" class="header-logo" alt="Logo Instituto Inmaculada Concepción">
        <div>
            <h2 style="color: #0b1c3c; margin: 0; font-weight: 700; font-size: 1.6rem; letter-spacing: -0.5px;">INSTITUTO INMACULADA CONCEPCIÓN</h2>
            <p style="color: #64748b; font-weight: 600; font-size: 0.85rem; margin-top: 4px; letter-spacing: 0.5px; text-transform: uppercase;">Sistema Digital de Reserva de Espacios</p>
        </div>
    </div>
    """
else:
    header_html = """
    <div class="header-container" style="justify-content: center; text-align: center;">
        <div>
            <h2 style="color: #0b1c3c; margin: 0; font-weight: 700; font-size: 1.6rem;">INSTITUTO INMACULADA CONCEPCIÓN</h2>
            <p style="color: #64748b; font-weight: 600; font-size: 0.85rem; margin-top: 4px; text-transform: uppercase;">SISTEMA DIGITAL DE RESERVA DE ESPACIOS</p>
        </div>
    </div>
    """

st.markdown(header_html, unsafe_allow_html=True)

# --- CARTEL DE CONFIRMACIÓN PERSISTENTE TRAS RECARGAR ---
if "reserva_exitosa" in st.session_state:
    datos_ok = st.session_state.pop("reserva_exitosa")
    st.success(
        f"✅ **¡Reserva guardada con éxito!**\n\n"
        f"- **Recurso:** {datos_ok['recurso']}\n"
        f"- **Fecha:** {datos_ok['fecha']}\n"
        f"- **Horario:** {datos_ok['turno']}\n"
        f"- **Docente:** {datos_ok['profesor']}"
    )
    st.balloons()

# --- NAVEGACIÓN POR PESTAÑAS ---  
tab_nueva, tab_planilla, tab_cancelar = st.tabs(["📝 Nueva Reserva", "📋 Planilla y Disponibilidad", "❌ Cancelar Reserva"])  

# ==========================================  
# PESTAÑA 1: NUEVA RESERVA  
# ==========================================  
with tab_nueva:  
    st.markdown("<h4 style='color: #0b1c3c; font-weight: 600; margin-bottom: 15px;'>Registrar Solicitud de Espacio</h4>", unsafe_allow_html=True)  
    
    with st.container():  
        nombre_profesor = st.text_input("Nombre y Apellido del Docente:")  
        email_docente = st.text_input("Correo electrónico de notificación (Docente):")
        
        col1, col2 = st.columns(2)  
        with col1:  
            fecha_seleccionada = st.date_input("Fecha:", value=hoy_ar, min_value=hoy_ar, format="DD/MM/YYYY")  
            fecha_str = fecha_seleccionada.strftime("%Y-%m-%d")  
        with col2:  
            recurso_seleccionado = st.selectbox("Aula o Recurso requerido:", AULAS_RECURSOS)  
        
        turno_seleccionado = st.selectbox("Bloque Horario Escolar:", TURNOS)  
        
        es_fin_de_semana = fecha_seleccionada.weekday() in [5, 6]  
        
        if es_fin_de_semana:  
            st.error("🔒 El establecimiento se encuentra cerrado los fines de semana. Seleccione días de Lunes a Viernes.")  
        else:  
            if st.button("Confirmar y Bloquear Horario", type="primary", use_container_width=True):  
                if not nombre_profesor.strip():  
                    st.toast("⚠️ Complete su nombre para continuar.", icon="👤")  
                else:  
                    conflicto = False  
                    profesor_ocupante = ""
                    recurso_ocupado = ""
                    for r in reservas_actuales:  
                        if r.get("fecha") == fecha_str and r.get("turno") == turno_seleccionado:
                            if verificar_conflicto_recurso(recurso_seleccionado, r.get("recurso")):
                                conflicto = True  
                                profesor_ocupante = r.get("profesor")  
                                recurso_ocupado = r.get("recurso")
                                break  
                    
                    if conflicto:  
                        st.error(f"❌ **Conflicto de reserva:** Ya existe una reserva de **{recurso_ocupado}** asignada al/la Prof. {profesor_ocupante} para este día y horario.")  
                    else:  
                        nueva_reserva = {  
                            "profesor": nombre_profesor.strip().title(),  
                            "email": email_docente.strip(),
                            "fecha": fecha_str,  
                            "recurso": recurso_seleccionado,  
                            "turno": turno_seleccionado,  
                            "registro": datetime.now(ZONA_HORARIA).strftime("%d/%m/%Y %H:%M")  
                        }  
                        
                        exito = guardar_reserva_db(nueva_reserva)
                        
                        if exito:
                            if email_docente.strip():
                                enviar_correo_brevo(email_docente.strip(), nombre_profesor, recurso_seleccionado, fecha_str, turno_seleccionado)

                            st.session_state["reserva_exitosa"] = nueva_reserva
                            st.rerun()  

# ==========================================  
# PESTAÑA 2: PLANILLA Y DISPONIBILIDAD  
# ==========================================  
with tab_planilla:  
    st.markdown("<h4 style='color: #0b1c3c; font-weight: 600; margin-bottom: 15px;'>Planilla de Ocupación Vigente (Hoy en adelante)</h4>", unsafe_allow_html=True)  
    
    if not reservas_actuales:  
        st.info("No se registran turnos ocupados de hoy en adelante.")  
    else:  
        df = pd.DataFrame(reservas_actuales)  
        columnas_renombrar = {  
            "fecha": "Fecha", "recurso": "Espacio / Recurso",  
            "turno": "Bloque Horario", "profesor": "Docente a Cargo",  
            "registro": "Alta en Sistema"  
        }
        if "email" in df.columns:
            columnas_renombrar["email"] = "Correo Notificación"

        df_visualizacion = df.rename(columns=columnas_renombrar)  
        
        if "id" in df_visualizacion.columns:
            df_visualizacion = df_visualizacion.drop(columns=["id"])

        df_visualizacion = df_visualizacion.sort_values(by="Fecha")  
        columnas_ordenadas = [c for c in ["Fecha", "Espacio / Recurso", "Bloque Horario", "Docente a Cargo", "Correo Notificación", "Alta en Sistema"] if c in df_visualizacion.columns]  
        df_visualizacion = df_visualizacion[columnas_ordenadas]  
        
        with st.expander("🔍 Herramientas de filtrado y búsqueda", expanded=True):  
            col_f1, col_f2 = st.columns(2)
            with col_f1:
                fecha_filtro = st.date_input("Filtrar por fecha específica:", value=None, min_value=hoy_ar, format="DD/MM/YYYY")
            with col_f2:
                busqueda = st.text_input("Filtrar por apellido o aula:")  
            
            if fecha_filtro:
                fecha_filtro_str = fecha_filtro.strftime("%Y-%m-%d")
                df_visualizacion = df_visualizacion[df_visualizacion["Fecha"] == fecha_filtro_str]

            if busqueda:  
                df_visualizacion = df_visualizacion[  
                    df_visualizacion.astype(str).apply(lambda x: x.str.contains(busqueda, case=False)).any(axis=1)  
                ]  
        
        if df_visualizacion.empty:
            st.warning("No se encontraron reservas para los filtros seleccionados.")
        else:
            st.dataframe(  
                df_visualizacion,  
                use_container_width=True,  
                hide_index=True  
            )  
        
        csv = df_visualizacion.to_csv(index=False).encode('utf-8')  
        st.download_button(  
            label="📥 Descargar Reporte Vigente (CSV)",  
            data=csv,  
            file_name=f"reservas_inmaculada_{hoy_ar.strftime('%Y%m%d')}.csv",  
            mime="text/csv",  
            use_container_width=True  
        )  

# ==========================================  
# PESTAÑA 3: CANCELAR RESERVA  
# ==========================================  
with tab_cancelar:  
    st.markdown("<h4 style='color: #0b1c3c; font-weight: 600; margin-bottom: 15px;'>Anulación de Turnos Asignados</h4>", unsafe_allow_html=True)  
    
    if not reservas_actuales:  
        st.info("No hay reservas vigentes registradas en el sistema para poder cancelar.")  
    else:  
        st.write("Seleccioná la reserva que deseas eliminar del sistema:")  
        
        opciones_cancelar = []  
        for r in reservas_actuales:  
            res_id = r.get("id")
            texto_reserva = f"{r.get('fecha')} | {r.get('recurso')} | {r.get('turno')} (Prof. {r.get('profesor')})"  
            opciones_cancelar.append((res_id, texto_reserva))  
        
        reserva_a_eliminar_id = st.selectbox(  
            "Seleccionar turno a dar de baja:",  
            options=[opt[0] for opt in opciones_cancelar],  
            format_func=lambda x: next(opt[1] for opt in opciones_cancelar if opt[0] == x)  
        )  
        
        with st.container():  
            clave_input = st.text_input("Ingresar Clave de Seguridad Institucional:", type="password")  
            
            if st.button("Proceder a la Eliminación", type="primary", use_container_width=True):  
                if clave_input == CLAVE_CANCELACION:  
                    exito = eliminar_reserva_db(reserva_a_eliminar_id)
                    
                    if exito:
                        st.toast("Se eliminó con éxito el turno.", icon="🗑️")  
                        st.success("✅ La reserva ha sido removida de la base de datos correctamente.")  
                        st.rerun()  
                elif not clave_input:  
                    st.toast("⚠️ Por favor, introduzca la clave de seguridad.", icon="🔑")  
                else:  
                    st.error("🔒 Clave incorrecta. No tiene los permisos requeridos para modificar la agenda.")
