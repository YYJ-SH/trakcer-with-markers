import sys
import json
import time
import threading
from datetime import datetime
from typing import Dict, Optional
import ctypes

# PySide6 (GUI 및 시그널)
from PySide6.QtCore import (
    Qt, QPoint, Signal, QObject, QPropertyAnimation, QEasingCurve, Property, QTimer
)
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QPainter, QColor, QBrush, QScreen, QCloseEvent

# 트래커 라이브러리
import pyperclip
import psutil
from pynput import keyboard, mouse

# Windows API 라이브러리
try:
    import win32gui
    import win32con
    import win32process
    import win32api
except ImportError:
    print("pywin32 라이브러리가 필요합니다. 'pip install pywin32'로 설치해주세요.")
    sys.exit(1)

try:
    import uiautomation as auto
    HAS_UIAUTOMATION = True
except ImportError:
    print("경고: uiautomation 라이브러리가 설치되지 않았습니다. UI 요소 추적이 비활성화됩니다.")
    print("'pip install uiautomation'으로 설치할 수 있습니다.")
    HAS_UIAUTOMATION = False


# --- 설정 값 ---
HIGHLIGHT_COLOR = QColor(255, 0, 0, 200)
HIGHLIGHT_RADIUS = 10
FADE_DURATION_MS = 600
EFFECT_DELAY_MS = 1

#====================================================================================
# 1. 하이라이터 (시각적 피드백) 관련 클래스
#====================================================================================

class HighlightCircle(QObject):
    """애니메이션 효과를 적용하기 위한 하이라이트 원 객체"""
    def __init__(self, pos, parent_widget):
        super().__init__()
        self.pos = pos
        self._opacity = 1.0
        self.parent_widget = parent_widget

    @Property(float)
    def opacity(self):
        return self._opacity

    @opacity.setter
    def opacity(self, value):
        self._opacity = value
        self.parent_widget.update()

class HighlighterWindow(QWidget):
    """화면 전체를 덮는 투명한 오버레이 창 (클릭 이펙트 표시)"""
    def __init__(self, tracker_instance):
        super().__init__()
        self.tracker = tracker_instance
        self.circles = []
        self.setup_ui()

    def setup_ui(self):
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        screens = QApplication.screens()
        virtual_geometry = QScreen.virtualSiblings(self.screen())[0].geometry()
        self.setGeometry(virtual_geometry)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        for circle in self.circles:
            color = QColor(HIGHLIGHT_COLOR)
            color.setAlphaF(circle.opacity)
            painter.setBrush(QBrush(color))
            painter.drawEllipse(circle.pos, HIGHLIGHT_RADIUS, HIGHLIGHT_RADIUS)

    def add_highlight(self, x, y):
        """클릭 시그널을 받으면 이펙트 그리기를 예약하는 슬롯"""
        QTimer.singleShot(EFFECT_DELAY_MS, lambda: self._create_circle_at_pos(x, y))

    def _create_circle_at_pos(self, x, y):
        pos = self.mapFromGlobal(QPoint(x, y))
        circle = HighlightCircle(pos, self)
        self.circles.append(circle)
        anim = QPropertyAnimation(circle, b"opacity", self)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setDuration(FADE_DURATION_MS)
        anim.setEasingCurve(QEasingCurve.OutQuad)
        anim.finished.connect(lambda: self.circles.remove(circle) if circle in self.circles else None)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self.update()
        
    def closeEvent(self, event: QCloseEvent):
        """창이 닫힐 때 트래커를 안전하게 중지"""
        print("Closing application and stopping tracker...")
        self.tracker.stop()
        event.accept()


#====================================================================================
# 2. 통합 활동 트래커 (백그라운드 로깅) 관련 클래스
#====================================================================================

class UnifiedActivityTracker(QObject):
    """
    사용자 활동을 통합 로깅하는 트래커 (PyQt 시그널 기능 추가)
    """
    # 하이라이터 창으로 클릭 좌표를 보내기 위한 시그널
    mouse_clicked_signal = Signal(int, int)

    KEYBOARD_TIMEOUT = 2.0
    SCROLL_TIMEOUT = 1.0
    CLIPBOARD_POLL_INTERVAL = 2.0

    def __init__(self, log_prefix: str = "unified_log"):
        super().__init__() # QObject 초기화
        timestamp = time.strftime('%Y%m%d_%H%M%S')
        self.log_file = f"{log_prefix}_{timestamp}.jsonl"
        self.running = False
        self.lock = threading.RLock()
        
        # ... (기존 트래커의 모든 상태 변수들) ...
        self.key_buffer = []
        self.last_input_time = time.time()
        self.modifier_state = {'ctrl': False}
        self.last_clipboard = ""
        self.scroll_session = {'active': False, 'start_time': None, 'direction': None}
        self.seen_processes = set()
        self.window_map: Dict[int, str] = {}
        self.last_focused_hwnd = 0
        self.window_id_counter = 0

    # ... (기존 트래커의 모든 메서드들, on_click만 수정) ...
    def on_click(self, x: int, y: int, button, pressed: bool):
        # ✨ 핵심 변경점: 클릭이 감지되면 로깅과 함께 시그널을 발생시킴
        if pressed:
            # 1. 하이라이터에 시각적 효과를 그리라고 알림
            self.mouse_clicked_signal.emit(x, y)
            
            # 2. 기존의 로깅 작업 수행
            self.flush_keyboard_buffer("click")
            hwnd = win32gui.GetForegroundWindow()
            window_info = self.get_window_info(hwnd)
            if not window_info:
                return
            
            win_id = self.window_map.get(hwnd) or self._log_focus_event(window_info)
            rect = window_info["rect"]
            rel_x, rel_y = x - rect["left"], y - rect["top"]
            ui_element = self.get_ui_element_info(x, y)
            ui_element['UI_untracked'] = self._is_ui_element_untracked(ui_element, window_info["title"])
            
            event = {
                "timestamp": datetime.now().isoformat(), "event_type": "click",
                "window_id": win_id, "window_title": window_info.get("title"),
                "button": str(button).split('.')[-1],
                "absolute_pos": [x, y], "relative_pos": [rel_x, rel_y],
                "ui_element": ui_element
            }
            self.log_event(event)
    
    # --- 아래는 UnifiedActivityTracker의 나머지 모든 메서드를 그대로 붙여넣기 ---
    # is_admin, get_keyboard_layout, get_window_info, get_ui_element_info, 
    # _get_content_type, _is_ui_element_untracked, log_event, flush_keyboard_buffer, 
    # on_key_press, on_key_release, monitor_clipboard, check_clipboard, 
    # log_paste_event, on_scroll, _end_scroll_session, _log_focus_event, 
    # monitor_windows, monitor_processes, keyboard_timeout_check
    def is_admin(self) -> bool:
        try:
            return ctypes.windll.shell32.IsUserAnAdmin()
        except Exception:
            return False

    def get_keyboard_layout(self, hwnd: int) -> str:
        try:
            thread_id = win32process.GetWindowThreadProcessId(hwnd)[0]
            klid = win32api.GetKeyboardLayout(thread_id)
            lang_id = klid & 0xFFFF
            return "KO" if lang_id == 0x0412 else "EN" if lang_id == 0x0409 else "OTHER"
        except Exception:
            return "UNKNOWN"

    def get_window_info(self, hwnd: int) -> Optional[Dict]:
        try:
            if not hwnd or not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
                return None
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            process = psutil.Process(pid)
            title = win32gui.GetWindowText(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            return {
                "title": title, "process": process.name(), "pid": pid, "hwnd": hwnd,
                "rect": {"left": rect[0], "top": rect[1], "right": rect[2], "bottom": rect[3]}
            }
        except (psutil.NoSuchProcess, win32gui.error, psutil.AccessDenied):
            return None

    def get_ui_element_info(self, x: int, y: int) -> Dict:
        if not HAS_UIAUTOMATION:
            return {"error": "uiautomation not installed"}
        try:
            with auto.UIAutomationInitializerInThread():
                element = auto.ControlFromPoint(x, y)
                if not element:
                    return {"name": "N/A", "control_type": "Unknown"}
                ui_info = {
                    "control_type": element.ControlTypeName, "automation_id": element.AutomationId,
                    "name": element.Name, "class_name": element.ClassName
                }
                parent = element.GetParentControl()
                if parent:
                    ui_info["parent"] = {"control_type": parent.ControlTypeName, "name": parent.Name}
                return ui_info
        except Exception as e:
            return {"error": str(e)}

    def _get_content_type(self, window_info: Optional[Dict]) -> str:
        if not window_info:
            return "text"
        COMMAND_PROCESSES = {"cmd.exe", "powershell.exe", "wt.exe", "WindowsTerminal.exe"}
        return "command" if window_info.get("process") in COMMAND_PROCESSES else "text"

    def _is_ui_element_untracked(self, ui_info: Dict, window_title: str) -> bool:
        if not ui_info or "error" in ui_info:
            return True
        has_id = bool(ui_info.get("automation_id"))
        has_meaningful_name = bool(ui_info.get("name") and ui_info.get("name") != "N/A" and ui_info.get("name") != window_title)
        return not (has_id or has_meaningful_name)

    def log_event(self, event: Dict):
        try:
            with self.lock:
                with open(self.log_file, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(event, ensure_ascii=False) + '\n')
        except Exception as e:
            print(f"Logging error: {e}")

    def flush_keyboard_buffer(self, trigger: str):
        with self.lock:
            if not self.key_buffer:
                return
            content = "".join(self.key_buffer)
            self.key_buffer.clear()
            hwnd = win32gui.GetForegroundWindow()
            window_info = self.get_window_info(hwnd)
            event = {
                "timestamp": datetime.now().isoformat(), "event_type": "input",
                "window": window_info, "content": content, "trigger": trigger,
                "keyboard_layout": self.get_keyboard_layout(hwnd),
                "content_type": self._get_content_type(window_info)
            }
            self.log_event(event)

    def on_key_press(self, key):
        self.last_input_time = time.time()
        with self.lock:
            if key in [keyboard.Key.ctrl_l, keyboard.Key.ctrl_r]:
                self.modifier_state['ctrl'] = True
            
            if self.modifier_state['ctrl'] and hasattr(key, 'char'):
                if key.char == 'c':
                    self.flush_keyboard_buffer("ctrl_c")
                    threading.Timer(0.1, self.check_clipboard).start()
                    return
                elif key.char == 'v':
                    self.flush_keyboard_buffer("ctrl_v")
                    self.log_paste_event()
                    return

            if key == keyboard.Key.enter:
                self.flush_keyboard_buffer("enter")
            elif hasattr(key, 'char') and key.char:
                self.key_buffer.append(key.char)
            elif key == keyboard.Key.space:
                self.key_buffer.append(' ')
            elif key == keyboard.Key.backspace and self.key_buffer:
                self.key_buffer.pop()

    def on_key_release(self, key):
        if key in [keyboard.Key.ctrl_l, keyboard.Key.ctrl_r]:
            self.modifier_state['ctrl'] = False

    def monitor_clipboard(self):
        while self.running:
            time.sleep(self.CLIPBOARD_POLL_INTERVAL)
            self.check_clipboard()

    def check_clipboard(self):
        try:
            current = pyperclip.paste()
            with self.lock:
                if current and current != self.last_clipboard:
                    self.last_clipboard = current
                    hwnd = self.last_focused_hwnd
                    window_info = self.get_window_info(hwnd)
                    event = {
                        "timestamp": datetime.now().isoformat(), "event_type": "clipboard", "action": "copy",
                        "window_id": self.window_map.get(hwnd),
                        "window_title": window_info.get("title") if window_info else "N/A",
                        "content": current[:1000]
                    }
                    self.log_event(event)
        except (pyperclip.PyperclipException, TypeError):
            pass

    def log_paste_event(self):
        try:
            content = pyperclip.paste()
            hwnd = self.last_focused_hwnd
            window_info = self.get_window_info(hwnd)
            event = {
                "timestamp": datetime.now().isoformat(), "event_type": "clipboard", "action": "paste",
                "window_id": self.window_map.get(hwnd),
                "window_title": window_info.get("title") if window_info else "N/A",
                "content": content[:1000]
            }
            self.log_event(event)
        except (pyperclip.PyperclipException, TypeError):
            pass

    def on_scroll(self, x: int, y: int, dx: int, dy: int):
        with self.lock:
            if not self.scroll_session['active']:
                self.scroll_session.update({
                    'active': True, 'start_time': time.time(),
                    'direction': 'down' if dy < 0 else 'up'
                })
                threading.Timer(self.SCROLL_TIMEOUT, self._end_scroll_session).start()

    def _end_scroll_session(self):
        with self.lock:
            if not self.scroll_session['active']:
                return
            duration = (time.time() - self.scroll_session['start_time']) * 1000
            self.scroll_session['active'] = False
            if duration < 100: return
            hwnd = self.last_focused_hwnd
            window_info = self.get_window_info(hwnd)
            event = {
                "timestamp": datetime.now().isoformat(), "event_type": "scroll_summary",
                "window_id": self.window_map.get(hwnd),
                "window_title": window_info.get("title") if window_info else "N/A",
                "duration_ms": int(duration), "direction": self.scroll_session['direction']
            }
            self.log_event(event)

    def _log_focus_event(self, window_info: Dict) -> str:
        with self.lock:
            hwnd = window_info["hwnd"]
            self.last_focused_hwnd = hwnd
            if hwnd not in self.window_map:
                self.window_id_counter += 1
                new_id = f"WID_{self.window_id_counter}"
                self.window_map[hwnd] = new_id
                event = {
                    "timestamp": datetime.now().isoformat(), "event_type": "window_focus",
                    "window_id": new_id, "window_info": window_info
                }
                self.log_event(event)
                return new_id
            return self.window_map[hwnd]

    def monitor_windows(self):
        while self.running:
            try:
                hwnd = win32gui.GetForegroundWindow()
                if hwnd and hwnd != self.last_focused_hwnd:
                    window_info = self.get_window_info(hwnd)
                    if window_info:
                        self._log_focus_event(window_info)
                time.sleep(0.2)
            except Exception:
                time.sleep(1)

    def monitor_processes(self):
        while self.running:
            try:
                current_procs = {p.info['name'] for p in psutil.process_iter(['name'])}
                if self.seen_processes:
                    new_procs = current_procs - self.seen_processes
                    for proc in new_procs:
                        if not proc: continue
                        active_hwnd = win32gui.GetForegroundWindow()
                        active_window_info = self.get_window_info(active_hwnd)
                        self.log_event({
                            "timestamp": datetime.now().isoformat(), "event_type": "process_start",
                            "process_name": proc, "window_id": self.window_map.get(active_hwnd),
                            "window_title": active_window_info.get("title") if active_window_info else "N/A"
                        })
                self.seen_processes = current_procs
                time.sleep(2)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                self.seen_processes = {p.info['name'] for p in psutil.process_iter(['name'])}
            except Exception as e:
                print(f"Process monitor error: {e}")
                time.sleep(5)

    def keyboard_timeout_check(self):
        while self.running:
            time.sleep(self.KEYBOARD_TIMEOUT / 2)
            if self.key_buffer and (time.time() - self.last_input_time > self.KEYBOARD_TIMEOUT):
                self.flush_keyboard_buffer("timeout")

    def start(self):
        self.running = True
        print(f"Unified activity tracker started. Log file: '{self.log_file}'")
        print(f"Admin privileges: {self.is_admin()}")

        self.mouse_listener = mouse.Listener(on_click=self.on_click, on_scroll=self.on_scroll)
        self.keyboard_listener = keyboard.Listener(on_press=self.on_key_press, on_release=self.on_key_release)
        
        self.mouse_listener.start()
        self.keyboard_listener.start()

        threads = [
            threading.Thread(target=self.monitor_windows, daemon=True),
            threading.Thread(target=self.monitor_processes, daemon=True),
            threading.Thread(target=self.keyboard_timeout_check, daemon=True),
            threading.Thread(target=self.monitor_clipboard, daemon=True),
        ]
        for t in threads:
            t.start()

    def stop(self):
        if not self.running: return
        self.running = False
        if hasattr(self, 'mouse_listener') and self.mouse_listener.is_alive():
            self.mouse_listener.stop()
        if hasattr(self, 'keyboard_listener') and self.keyboard_listener.is_alive():
            self.keyboard_listener.stop()
        self.flush_keyboard_buffer("shutdown")
        print("\nUnified activity tracker stopped.")


#====================================================================================
# 3. 메인 실행 부분
#====================================================================================

def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
        
    app = QApplication(sys.argv)

    # 1. 트래커와 하이라이터 인스턴스 생성
    tracker = UnifiedActivityTracker()
    highlighter_window = HighlighterWindow(tracker) # 트래커 인스턴스를 창에 전달
    
    # 2. 트래커의 '클릭' 시그널을 하이라이터의 '이펙트 추가' 슬롯에 연결
    tracker.mouse_clicked_signal.connect(highlighter_window.add_highlight)
    
    # 3. 백그라운드에서 트래커 시작
    tracker.start()

    # 4. 하이라이터 창 표시 및 Windows API로 클릭 통과 설정
    highlighter_window.show()
    hwnd = highlighter_window.winId()
    styles = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
    styles |= win32con.WS_EX_TRANSPARENT | win32con.WS_EX_LAYERED
    win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, styles)
    
    # 5. GUI 어플리케이션 실행
    sys.exit(app.exec())


if __name__ == "__main__":
    main()