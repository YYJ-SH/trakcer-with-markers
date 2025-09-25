import tkinter as tk
import win32gui
import win32con
from pynput import mouse
import threading
import time

class SimpleOverlayTest:
    """가장 간단한 오버레이 테스트"""
    
    def __init__(self):
        self.root = None
        self.canvas = None
        self.running = False
        
    def test_basic_window(self):
        """1단계: 기본 창이 뜨는지 테스트"""
        print("=== 1단계: 기본 창 테스트 ===")
        
        root = tk.Tk()
        root.title("기본 창 테스트")
        root.geometry("300x200+100+100")
        root.configure(bg='red')
        
        label = tk.Label(root, text="기본 창이 보이나요?", bg='red', fg='white', font=('Arial', 16))
        label.pack(expand=True)
        
        print("✅ 빨간 창이 보이면 성공!")
        print("창을 닫고 다음 단계로...")
        
        root.mainloop()
        
    def test_fullscreen_window(self):
        """2단계: 전체화면 창 테스트"""
        print("=== 2단계: 전체화면 창 테스트 ===")
        
        root = tk.Tk()
        root.overrideredirect(True)  # 타이틀바 제거
        
        # 전체화면으로 설정
        width = root.winfo_screenwidth()
        height = root.winfo_screenheight()
        root.geometry(f"{width}x{height}+0+0")
        root.configure(bg='blue')
        
        # 중앙에 텍스트
        label = tk.Label(root, text="전체화면 파란 창\n3초 후 자동 종료", 
                        bg='blue', fg='white', font=('Arial', 20))
        label.place(relx=0.5, rely=0.5, anchor='center')
        
        print("✅ 전체화면 파란 창이 보이면 성공!")
        
        # 3초 후 자동 종료
        root.after(3000, root.quit)
        root.mainloop()
        root.destroy()
        
    def test_transparent_window(self):
        """3단계: 투명 창 테스트"""
        print("=== 3단계: 투명 창 테스트 ===")
        
        root = tk.Tk()
        root.overrideredirect(True)
        root.geometry("400x300+200+200")
        
        # 투명도 설정
        root.wm_attributes("-topmost", True)
        root.wm_attributes("-alpha", 0.7)  # 반투명
        root.configure(bg='green')
        
        label = tk.Label(root, text="반투명 초록 창\n뒤가 비쳐보이나요?", 
                        bg='green', fg='white', font=('Arial', 16))
        label.pack(expand=True)
        
        print("✅ 반투명 초록 창이 보이고 뒤가 비쳐보이면 성공!")
        
        # 5초 후 자동 종료
        root.after(5000, root.quit)
        root.mainloop()
        root.destroy()
        
    def test_mouse_passthrough(self):
        """4단계: 마우스 이벤트 통과 테스트"""
        print("=== 4단계: 마우스 이벤트 통과 테스트 ===")
        
        root = tk.Tk()
        root.overrideredirect(True)
        width = root.winfo_screenwidth()
        height = root.winfo_screenheight()
        root.geometry(f"{width}x{height}+0+0")
        
        # 투명 배경
        root.wm_attributes("-topmost", True)
        root.wm_attributes("-transparentcolor", "black")
        root.configure(bg='black')
        
        # 캔버스 생성
        canvas = tk.Canvas(root, bg='black', highlightthickness=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        
        # 중앙에 빨간 원 그리기
        center_x, center_y = width // 2, height // 2
        canvas.create_oval(center_x-50, center_y-50, center_x+50, center_y+50, 
                          fill='red', outline='white', width=3)
        canvas.create_text(center_x, center_y, text="TEST", fill='white', font=('Arial', 16))
        
        try:
            # Windows API로 마우스 이벤트 통과 설정
            hwnd = root.winfo_id()
            extended_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, 
                                  extended_style | win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT)
            print("✅ Windows API 설정 성공!")
        except Exception as e:
            print(f"❌ Windows API 설정 실패: {e}")
        
        print("화면 중앙에 빨간 원이 보이고, 클릭이 뒤로 통과되면 성공!")
        print("5초 후 자동 종료...")
        
        # 5초 후 자동 종료
        root.after(5000, root.quit)
        root.mainloop()
        root.destroy()
        
    def test_click_detection(self):
        """5단계: 클릭 감지 + 마커 표시 테스트"""
        print("=== 5단계: 클릭 감지 + 마커 표시 테스트 ===")
        
        self.running = True
        
        # 오버레이 창 생성
        def create_overlay():
            self.root = tk.Tk()
            self.root.overrideredirect(True)
            width = self.root.winfo_screenwidth()
            height = self.root.winfo_screenheight()
            self.root.geometry(f"{width}x{height}+0+0")
            
            self.root.wm_attributes("-topmost", True)
            self.root.wm_attributes("-transparentcolor", "black")
            self.root.configure(bg='black')
            
            self.canvas = tk.Canvas(self.root, bg='black', highlightthickness=0)
            self.canvas.pack(fill=tk.BOTH, expand=True)
            
            # Windows API 설정
            try:
                hwnd = self.root.winfo_id()
                extended_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, 
                                      extended_style | win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT)
                print("✅ 투명 오버레이 생성 성공!")
            except Exception as e:
                print(f"❌ 투명 설정 실패: {e}")
            
            # 10초 후 자동 종료
            self.root.after(10000, self.stop_test)
            self.root.mainloop()
        
        # 클릭 감지
        def on_click(x, y, button, pressed):
            if pressed and self.canvas:
                print(f"🖱️ 클릭 감지: ({x}, {y})")
                # 마커 추가
                self.root.after(0, self.add_marker, x, y)
        
        # 마커 추가 함수
        def add_marker_func(x, y):
            if self.canvas:
                # 빨간 원 마커
                marker = self.canvas.create_oval(x-10, y-10, x+10, y+10, 
                                               fill='red', outline='white', width=2)
                # 십자선
                cross1 = self.canvas.create_line(x-15, y, x+15, y, fill='white', width=1)
                cross2 = self.canvas.create_line(x, y-15, x, y+15, fill='white', width=1)
                
                print(f"🔴 마커 생성됨: ({x}, {y})")
                
                # 3초 후 제거
                self.root.after(3000, lambda: self.remove_marker(marker, cross1, cross2))
        
        self.add_marker = add_marker_func
        
        def remove_marker_func(marker, cross1, cross2):
            try:
                if self.canvas:
                    self.canvas.delete(marker)
                    self.canvas.delete(cross1)
                    self.canvas.delete(cross2)
                    print("🗑️ 마커 제거됨")
            except:
                pass
        
        self.remove_marker = remove_marker_func
        
        # 마우스 리스너 시작
        mouse_listener = mouse.Listener(on_click=on_click)
        mouse_listener.start()
        
        print("👆 아무 곳이나 클릭해보세요! 빨간 마커가 나타날 것입니다.")
        print("10초 후 자동 종료...")
        
        # 오버레이 스레드 시작
        overlay_thread = threading.Thread(target=create_overlay, daemon=True)
        overlay_thread.start()
        
        # 메인 스레드에서 대기
        time.sleep(11)
        self.stop_test()
        mouse_listener.stop()
        
    def stop_test(self):
        """테스트 종료"""
        self.running = False
        if self.root:
            try:
                self.root.quit()
            except:
                pass
        
    def run_all_tests(self):
        """모든 테스트 실행"""
        print("🧪 오버레이 테스트 시작!")
        print("각 단계별로 확인해보겠습니다.\n")
        
        try:
            # 1단계: 기본 창
            self.test_basic_window()
            input("\n다음 단계로 가려면 Enter를 누르세요...")
            
            # 2단계: 전체화면
            self.test_fullscreen_window()
            input("\n다음 단계로 가려면 Enter를 누르세요...")
            
            # 3단계: 투명도
            self.test_transparent_window()
            input("\n다음 단계로 가려면 Enter를 누르세요...")
            
            # 4단계: 마우스 통과
            self.test_mouse_passthrough()
            input("\n다음 단계로 가려면 Enter를 누르세요...")
            
            # 5단계: 최종 테스트
            self.test_click_detection()
            
        except Exception as e:
            print(f"❌ 테스트 중 오류: {e}")
        
        print("\n🎯 테스트 완료!")
        print("어느 단계에서 문제가 있었는지 알려주세요.")


if __name__ == "__main__":
    tester = SimpleOverlayTest()
    
    print("=" * 50)
    print("🔍 OVERLAY 기능 단계별 테스트")
    print("=" * 50)
    print("각 단계별로 문제점을 찾아보겠습니다.")
    print()
    
    tester.run_all_tests()