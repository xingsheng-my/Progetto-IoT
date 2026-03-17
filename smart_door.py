import telepot
from telepot.namedtuple import ReplyKeyboardMarkup, KeyboardButton
from gpiozero import OutputDevice, Button, LED
import time
import subprocess
import os
import sys
import face_recognition
from datetime import datetime

# --- CONFIGURAZIONE PERCORSI ---
BASE_DIR = "/home/sheng/Progetto"
PATH_VOLTI = os.path.join(BASE_DIR, "Volti")
PATH_LOG = os.path.join(BASE_DIR, "accessi.log")
TOKEN = '8756052362:AAG9xZDkjeQyBeRfCNT6gE7e9GVEgPqgvsw'
MY_CHAT_ID = 8449698275

# --- INIZIALIZZAZIONE HARDWARE (RIPRISTINATA) ---
# active_high=False + initial_value=True garantisce LED spento e porta chiusa all'avvio
relay = OutputDevice(18, active_high=True, initial_value=False)
sensor_porta = Button(17, pull_up=True, bounce_time=0.1)
led_stato = LED(4)

# --- VARIABILI DI STATO ---
known_face_encodings = []
known_face_names = []
sistema_attivo = True 
porta_aperta_segnalata = False
attesa_nome = {} 

# --- FUNZIONI DI SERVIZIO ---
def registra_evento(evento):
    """Registra eventi con timestamp nel file log"""
    orario = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
    riga = f"[{orario}] {evento}\n"
    with open(PATH_LOG, "a") as f:
        f.write(riga)
    print(f"📝 {riga.strip()}")

def carica_database_volti():
    """Carica le immagini dalla cartella Volti per il riconoscimento"""
    global known_face_encodings, known_face_names
    known_face_encodings.clear()
    known_face_names.clear()
    print("🔄 Caricamento database volti...")
    if not os.path.exists(PATH_VOLTI):
        os.makedirs(PATH_VOLTI)
    for filename in os.listdir(PATH_VOLTI):
        if filename.lower().endswith((".jpg", ".png")):
            nome = os.path.splitext(filename)[0]
            try:
                img = face_recognition.load_image_file(os.path.join(PATH_VOLTI, filename))
                enc = face_recognition.face_encodings(img)
                if enc:
                    known_face_encodings.append(enc[0])
                    known_face_names.append(nome)
            except Exception as e:
                print(f"❌ Errore su {filename}: {e}")
    print(f"📊 Database pronto: {len(known_face_names)} volti.")

def chi_e_alla_porta():
    """Scatta una foto e prova a riconoscere il volto"""
    foto_snap = os.path.join(BASE_DIR, "snap.jpg")
    led_stato.on()
    time.sleep(0.5) # Tempo per stabilizzare la luminosità della camera
    subprocess.run(["rpicam-still", "-t", "10", "--width", "640", "--height", "480", "-o", foto_snap, "--immediate", "--nopreview"], stdout=subprocess.DEVNULL)
    try:
        faccia_ospite = face_recognition.load_image_file(foto_snap)
        encodings = face_recognition.face_encodings(faccia_ospite)
        if encodings:
            risultati = face_recognition.compare_faces(known_face_encodings, encodings[0], tolerance=0.5)
            if True in risultati:
                return known_face_names[risultati.index(True)]
    except:
        pass
    finally:
        led_stato.off()
    return None

def registra_e_invia_video(bot, chat_id, motivo):
    """Registra 5 secondi di video e li invia convertiti in MP4"""
    video_h264 = os.path.join(BASE_DIR, "video.h264")
    video_mp4 = os.path.join(BASE_DIR, "video.mp4")
    led_stato.on()
    subprocess.run(["rpicam-vid", "-t", "5000", "-o", video_h264, "--nopreview"], stdout=subprocess.DEVNULL)
    led_stato.off()
    # Conversione rapida tramite FFmpeg per compatibilità Telegram
    subprocess.run(["ffmpeg", "-y", "-i", video_h264, "-c", "copy", video_mp4], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(video_mp4, 'rb') as v:
        bot.sendVideo(chat_id, v, caption=f"🎬 {motivo}")

# --- GESTIONE COMANDI TELEGRAM ---
def gestisci_comandi(msg):
    global sistema_attivo, attesa_nome
    content_type, _, cid = telepot.glance(msg)
    if cid != MY_CHAT_ID: return

    # Aggiunta nuovi volti
    if content_type == 'photo':
        bot.download_file(msg['photo'][-1]['file_id'], os.path.join(BASE_DIR, 'temp.jpg'))
        bot.sendMessage(cid, "📸 Foto ricevuta! Inviami il NOME per registrarlo.")
        attesa_nome[cid] = True
        return

    if content_type == 'text':
        text = msg.get('text')
        
        if attesa_nome.get(cid):
            os.rename(os.path.join(BASE_DIR, 'temp.jpg'), os.path.join(PATH_VOLTI, f"{text}.jpg"))
            bot.sendMessage(cid, f"✅ {text} aggiunto al database!")
            carica_database_volti()
            attesa_nome[cid] = False
            return

        # Tastiera interattiva
        stato_t = '⏸️ Pausa' if sistema_attivo else '▶️ Attiva'
        menu = ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text='🔓 Apri'), KeyboardButton(text='📸 Face ID')],
            [KeyboardButton(text='📹 Video'), KeyboardButton(text='📜 Log')],
            [KeyboardButton(text=stato_t)]
        ], resize_keyboard=True)

        # Controllo stato sistema
        if not sistema_attivo and text not in ['/start', '▶️ Attiva', '📜 Log']:
            bot.sendMessage(cid, "⚠️ Sistema in PAUSA. Riattivalo per usare i comandi.", reply_markup=menu)
            return

        if text == '/start':
            bot.sendMessage(cid, "🛡️ Sistema Smart Door Online", reply_markup=menu)
        
        elif text == '🔓 Apri':
            bot.sendMessage(cid, "🔓 Apertura serratura...")
            relay.on(); time.sleep(3); relay.off()
            bot.sendMessage(cid, "🔒 Serratura bloccata.")
            registra_evento("APERTURA MANUALE TELEGRAM")

        elif text == '📸 Face ID':
            bot.sendMessage(cid, "🔍 Analisi volto in corso...")
            nome = chi_e_alla_porta()
            if nome:
                bot.sendMessage(cid, f"✅ Benvenuto {nome}! Sblocco porta...")
                relay.on(); time.sleep(3); relay.off()
                bot.sendMessage(cid, "🔒 Porta bloccata.")
                registra_evento(f"ACCESSO FACE ID: {nome}")
            else:
                bot.sendMessage(cid, "🚫 Sconosciuto! Registro video di sicurezza...")
                registra_evento("FACE ID FALLITO - AVVIO VIDEO")
                registra_e_invia_video(bot, cid, "Intruso al Face ID")

        elif text == '📹 Video':
            bot.sendMessage(cid, "📽️ Registro video richiesto...")
            registra_e_invia_video(bot, cid, "Video richiesto")

        elif text == '📜 Log':
            if os.path.exists(PATH_LOG):
                with open(PATH_LOG, "r") as f:
                    ultimi = "".join(f.readlines()[-8:])
                bot.sendMessage(cid, f"📋 Cronologia eventi:\n\n{ultimi}")

        elif text == '⏸️ Pausa':
            sistema_attivo = False
            bot.sendMessage(cid, "⏸️ SISTEMA IN PAUSA.", reply_markup=menu)
            registra_evento("SISTEMA IN PAUSA")

        elif text == '▶️ Attiva':
            sistema_attivo = True
            bot.sendMessage(cid, "▶️ SISTEMA ATTIVO.", reply_markup=menu)
            registra_evento("SISTEMA ATTIVATO")

# --- AVVIO SISTEMA ---
carica_database_volti()
bot = telepot.Bot(TOKEN)
bot.message_loop(gestisci_comandi)
bot.sendMessage(MY_CHAT_ID, "🚀 Sistema avviato e pronto!")
registra_evento("SISTEMA AVVIATO")

# --- LOOP SENSORI ---
try:
    while True:
        if sistema_attivo:
            # RILEVAMENTO ISTANTANEO (contatto magnetico interrotto)
            if not sensor_porta.is_pressed:
                if not porta_aperta_segnalata:
                    bot.sendMessage(MY_CHAT_ID, "🚨 PORTA APERTA! Controllo chi è...")
                    registra_evento("APERTURA PORTA RILEVATA")
                    
                    nome = chi_e_alla_porta()
                    if nome:
                        bot.sendMessage(MY_CHAT_ID, f"👤 La porta è stata aperta da: {nome}")
                    else:
                        bot.sendMessage(MY_CHAT_ID, "⚠️ SCONOSCIUTO! Registro video...")
                        registra_e_invia_video(bot, MY_CHAT_ID, "Allerta: apertura da sconosciuto")
                    
                    porta_aperta_segnalata = True
            else:
                # Reset segnalazione quando la porta torna chiusa
                if porta_aperta_segnalata:
                    bot.sendMessage(MY_CHAT_ID, "✅ Porta richiusa.")
                    registra_evento("PORTA RICHIUSA")
                porta_aperta_segnalata = False
                
        time.sleep(0.1) # Monitoraggio rapido per reattività immediata
except Exception as e:
    print(f"Errore critico: {e}")
finally:
    relay.off()