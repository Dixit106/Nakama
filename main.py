import sys 
from datetime import datetime
from PyQt6.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout, QLineEdit, QSystemTrayIcon 
from PyQt6.QtGui import QPixmap, QIcon 
from PyQt6.QtCore import Qt, QPoint, QTimer, QThread, pyqtSignal
from brain import ask_brain 
from voice import speak
from memory import init_db, is_first_boot, set_settings, get_setting, check_in_today

class BrainWorker(QThread):
    reply_ready = pyqtSignal(str)

    def __init__(self, prompt):
        super().__init__()
        self.prompt = prompt 

    def run(self):
        reply = ask_brain(self.prompt)
        self.reply_ready.emit(reply)

class VoiceWorker(QThread):
    started_speaking = pyqtSignal()
    mouth_changed = pyqtSignal(int)

    def __init__(self, text):
        super().__init__()
        self.text = text 

    def run(self):
        speak(
            self.text,
            on_start=self.started_speaking.emit,
            on_mouth=self.mouth_changed.emit
            )

class NakamaWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.drag_position = QPoint()

        #no titlebar, stay on top & enable transparency
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        #speech bubble above the sprite
        layout = QVBoxLayout(self)

        #speech bubble
        self.speech_bubble = QLabel("", self)
        self.speech_bubble.setFixedWidth(220)
        self.speech_bubble.setWordWrap(True)
        self.speech_bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.speech_bubble.setStyleSheet("""
            background-color: rgba(30,30,46,235);
            color: #cdd6f4;
            border: 2px solid #89b4fa;
            border-radius: 12px;
            padding: 8px 12px;
            font-size: 13px;
            font-weight: bold;
        """)
        self.speech_bubble.hide()

        #box to see and drag the window
        self.sprite_label = QLabel(self)
        self.sprite_label.setFixedSize(200,200)
        self.sprite_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        #hidden chatbox (toggls on right click)
        self.input_box = QLineEdit(self)
        self.input_box.setPlaceholderText("Talk to Magari")
        self.input_box.setStyleSheet("""
            background-color: rgba(30, 30, 46, 240);
            color: #cdd6f4;
            border: 2px solid #89b4fa;
            border-radius: 10px;
            padding: 6px 10px;
            font-size: 12px;
        """)
        input_policy = self.input_box.sizePolicy()
        input_policy.setRetainSizeWhenHidden(True)
        self.input_box.setSizePolicy(input_policy)
        self.input_box.hide()
        self.input_box.returnPressed.connect(self.handle_input)

        layout.addWidget(self.speech_bubble)
        layout.addWidget(self.sprite_label, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.input_box)

        #loading and scaleing pixel-art i made
        self.frames = self.load_frames([
            "assets/Magari.png"
        ])
        self.talk_frames = self.load_frames([
                "assets/Magari.png", #closed mouth
                "assets/Magari-02.png", #halfopen mouth
                "assets/Magari-03.png" #fullopen
        ])
        self.is_speaking = False
        self.current_frame = 0
        self.sprite_label.setPixmap(self.frames[self.current_frame])

        #loop for change 
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self.next_frame)
        self.anim_timer.start(600)

        #Auto hide timer for speech bubble
        self.bubble_timer = QTimer(self)
        self.bubble_timer.setSingleShot(True)
        self.bubble_timer.timeout.connect(self.hide_bubble)

        #Test greeting when start
        init_db()
        self.setup_step = 0 
        if is_first_boot():
            self.start_onboarding()
        else:
            streak, _ = check_in_today()
            name = get_setting("user_name", "friend")
            self.say(f"Welcome back, {name}! Day {streak} streak.")

        #active session track & backgrond reminders
        self.session_start = datetime.now()
        self.last_water_ping = datetime.now()
        self.last_sense_ping = None 
        self.is_thinking = False 

        self.sense_timer = QTimer(self)
        self.sense_timer.timeout.connect(self.check_senses)
        self.sense_timer.start(60 * 1000) #as 60000ms = 1min

        self.sense_timer.setTimerType(Qt.TimerType.PreciseTimer)
        #system tray icon so bg alert still notify when behind full screen apps
        self.tray_icon = QSystemTrayIcon(QIcon("assets/Magari.png"), self)
        self.tray_icon.setToolTip("Magari")
        self.tray_icon.activated.connect(self.on_tray_click)
        self.tray_icon.show()

    def on_tray_click(self, reason):
        self.show()
        self.raise_()
        self.activateWindow()

    def resize_keep_bottom(self):
        bottom_y = self.y() + self.height()
        self.layout().activate()
        self.adjustSize()
        if self.isVisible():
            new_y = max(0, bottom_y - self.height())
            self.move(self.x(), new_y)

    def say(self, text, duration=4000):
        self.speech_bubble.setText(text)
        self.speech_bubble.show()
        self.resize_keep_bottom()
        self.bubble_timer.start(duration)

    def hide_bubble(self):
        self.speech_bubble.hide()
        self.resize_keep_bottom()

    def toggle_input(self):
        if self.input_box.isVisible():
            self.input_box.hide()
        else:
            self.input_box.show()
            self.input_box.setFocus()

    def handle_input(self):
        text = self.input_box.text().strip()
        self.input_box.clear()
        if not text:
            self.input_box.hide()
            return 

        if self.setup_step > 0:
            self.handle_onboarding(text)
            return 
        
        self.input_box.hide()
        self.is_thinking = True
        self.say(f"Thinking...", duration=90000)
        self.worker = BrainWorker(text)
        self.worker.reply_ready.connect(self.on_brain_reply)
        self.worker.start()

    def start_onboarding(self):
        self.setup_step = 1 
        self.input_box.show()
        self.input_box.setFocus()
        self.say("Hey! First time booting up here. What should I call you?", duration=60000)

    def handle_onboarding(self, text):
        if self.setup_step == 1:
            set_settings("user_name", text)
            self.setup_step = 2
            self.say(f"Nice to meet you, {text}! How old are you?", duration=60000)

        elif self.setup_step == 2:
            age = "".join(ch for ch in text if ch.isdigit())
            if not age:
                self.say("Drop a number for your age so I can give better tips!", duration=60000)
                return 
            set_settings("user_age", age)
            name = get_setting("user_name", "friend")
            self.setup_step = 3
            self.say("Thinking...", duration=90000)

            prompt = (
                f"The user's name is {name} and they are {age} years old. "
                "Give a short, friendly general hydration suggestion for their age"
                "(daily water amount and a good reminder gap in minutes), "
                "then ask if they want water reminders turned on (yes/no)."
            )
            self.worker = BrainWorker(prompt)
            self.worker.reply_ready.connect(self.on_brain_reply)
            self.worker.start()

        elif self.setup_step == 3:
            if text.lower().startswith("y"):
                set_settings("water_reminder", "on")
                self.setup_step = 4
                self.say("Got it! Every how many minutes? (e.g. 60)", duration=60000)
            else: 
                set_settings("water_reminder", "off")
                self.setup_step = 5
                self.say("No problem! Want late-night or long-session check-ins? (yes/no)", duration=60000)

        elif self.setup_step == 4:
            mins = "".join(ch for ch in text if ch.isdigit()) or "60"
            set_settings("water_interval", mins)
            self.setup_step = 5
            self.say("Noted! Want late-night or long-session check-ins? (yes/no)", duration=60000)

        elif self.setup_step == 5:
            senses = "on" if text.lower().startswith("y") else "off"
            set_settings("desktop_senses", senses)
            set_settings("setup_done", "true")
            check_in_today()
            self.setup_step = 0
            self.input_box.hide()
            name = get_setting("user_name", "friend")
            self.say(f"All set, {name}! Right-click me anytime to chat.")
            
            

    def on_brain_reply(self, reply):
       self.is_thinking = False 
       self.voice_worker = VoiceWorker(reply)
       self.voice_worker.started_speaking.connect(lambda: self.start_speaking(reply))
       self.voice_worker.mouth_changed.connect(self.set_mouth_frame)
       self.voice_worker.finished.connect(self.stop_speaking)
       self.voice_worker.start()

    def trigger_proactive_ping(self, system_event: str):
        """Asks the AI brain to generate a short proactive check-in and speaks it"""
        if self.setup_step > 0 or self.is_speaking or self.is_thinking or self.input_box.isVisible():
            return 
        self.is_thinking = True 
        self.worker = BrainWorker(system_event)
        self.worker.reply_ready.connect(self.on_brain_reply)
        self.worker.start()

    def check_senses(self):
        #skip if user is typing, busy or something
        if self.setup_step > 0 or self.is_speaking or self.is_thinking or self.input_box.isVisible():
            return 

        now = datetime.now()

         #water reminder check (reads live settings so chat changes take effect immediately)
        if get_setting("water_reminder", "off") == "on":
            try:
                interval_mins = max(1, int(get_setting("water_interval", "60")))
            except ValueError:
                interval_mins = 60

            mins_since_water = (now - self.last_water_ping).total_seconds() / 60
            if mins_since_water >= interval_mins:
                self.last_water_ping = now 
                self.trigger_proactive_ping(
                    f"[SYSTEM EVENT: It has been {int(mins_since_water)} minutes since the last water reminder. "
                    "Give a short, casual reminder to take a sip of water.]"
                )
                return

        #Desktop senses: late-night check & continue... 2-hour session check
        if get_setting("desktop_senses", "off") == "on":
            mins_since_sense = (
                (now - self.last_sense_ping).total_seconds() / 60
                if self.last_sense_ping else 999
            )
            if mins_since_sense < 90: #cooldown
                return 

            session_mins = int((now - self.session_start).total_seconds() / 60)
            is_late_night = now.hour >= 23 or now.hour < 4

            if is_late_night:
                self.last_sense_ping = now
                self.trigger_proactive_ping(
                    f"[SYSTEM EVENT: Current local time is {now.strftime('%I:%M %p')}. "
                    "Notice it is getting late and give a cozy, non-pushy check-in about resting soon.]"
                )
            elif session_mins >= 120:
                self.last_sense_ping = now 
                self.trigger_proactive_ping(
                    f"[SYSTEM EVENT: The user has been active at their PC fo {session_mins} minutes straight. "
                    "Suggest a quick 2-minute eye or posture stretch.]"
                )


    def start_speaking(self, reply):
        self.is_speaking = True 
        duration = 60000 if self.setup_step > 0 else 12000
        self.say(reply, duration=duration)
        if not self.isActiveWindow():
            self.tray_icon.showMessage("Magari", reply, QSystemTrayIcon.MessageIcon.NoIcon, 6000)

    def set_mouth_frame(self, state):
        if self.is_speaking:
            self.sprite_label.setPixmap(self.talk_frames[state])

    def stop_speaking(self):
        self.is_speaking = False 
        self.sprite_label.setPixmap(self.frames[0])

    def load_frames(self, paths):
        loaded = []
        for path in paths:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                print(f"Warning: Could not load {path}")
            else:
                pixmap = pixmap.scaled(
                    200, 200,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.FastTransformation
                )
            loaded.append(pixmap)
        return loaded

    def next_frame(self):
        if not self.is_speaking:
            self.current_frame = (self.current_frame + 1) % len(self.frames)
            self.sprite_label.setPixmap(self.frames[self.current_frame])

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.say("Hey! Don't poke me, I will get angery now...")

    def mousePressEvent(self, event):
        #to record where we click inside the window
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self.toggle_input()
            event.accept()

    def mouseMoveEvent(self, event):
        #smooth movement of window with drag
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()

    def keyPressEvent(self, event):
        #Esc key to close as there is no title bar or other buttons
        if event.key() == Qt.Key.Key_Escape:
            if self.input_box.isVisible():
                self.input_box.hide()
            else:
                self.close()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = NakamaWindow()
    window.show()
    sys.exit(app.exec())