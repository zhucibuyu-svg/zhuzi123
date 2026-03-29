from pynput import keyboard
import pyautogui
import threading
import time

# 控制变量
running = False

# 自动按下a键的函数
def press_a():
    global running
    # 启动10秒后自动停止的定时器
    timer = threading.Timer(10.0, stop_press_a)
    timer.start()
    
    while running:
        pyautogui.keyDown('a')
        pyautogui.keyUp('a')
        time.sleep(0.09)
# 停止自动按键的函数
def stop_press_a():
    global running
    if running:
        print("10秒时间到，自动停止按a键")
        running = False

# 键盘监听器回调
def on_press(key):
    global running
    try:
        if key.char == 'b' and not running:
            print("开始自动按a键，10秒后自动停止")
            running = True
            # 启动自动按a键的线程
            threading.Thread(target=press_a, daemon=True).start()
        elif key.char == 'b' and running:
            print("手动停止自动按a键")
            running = False
    except AttributeError:
        pass

# 键盘监听器
def start_listener():
    with keyboard.Listener(on_press=on_press) as listener:
        listener.join()

if __name__ == "__main__":
    print("按b键开始自动按a键，10秒后自动停止")
    start_listener()
