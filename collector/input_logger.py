from __future__ import annotations

import threading
from dataclasses import dataclass

from pynput import keyboard, mouse


@dataclass(frozen=True)
class ActionSample:
    keys: list[int]
    mouse_dx: int
    mouse_dy: int
    mouse_lmb: bool
    mouse_rmb: bool
    wheel: int
    weapon_slot: int


class InputLogger:
    KEY_ORDER = [
        "w",
        "a",
        "s",
        "d",
        "space",
        "ctrl",
        "shift",
        "r",
        "e",
        "q",
        "f",
        "g",
        "1",
        "2",
        "3",
        "4",
    ]

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pressed: set[str] = set()
        self._mouse_lmb = False
        self._mouse_rmb = False
        self._mouse_dx = 0
        self._mouse_dy = 0
        self._wheel = 0
        self._weapon_slot = 0

        self._last_x: int | None = None
        self._last_y: int | None = None

        self._kb_listener = keyboard.Listener(on_press=self._on_key_press, on_release=self._on_key_release)
        self._ms_listener = mouse.Listener(on_move=self._on_move, on_click=self._on_click, on_scroll=self._on_scroll)

    def start(self) -> None:
        self._kb_listener.start()
        self._ms_listener.start()

    def stop(self) -> None:
        self._kb_listener.stop()
        self._ms_listener.stop()

    def _normalize_key(self, key: keyboard.Key | keyboard.KeyCode) -> str | None:
        if isinstance(key, keyboard.KeyCode):
            if key.char is None:
                return None
            c = key.char.lower()
            if c in {"1", "2", "3", "4"}:
                self._weapon_slot = int(c)
            return c

        if key == keyboard.Key.space:
            return "space"
        if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            return "ctrl"
        if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
            return "shift"
        return None

    def _on_key_press(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        normalized = self._normalize_key(key)
        if normalized is None:
            return
        with self._lock:
            self._pressed.add(normalized)

    def _on_key_release(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        normalized = self._normalize_key(key)
        if normalized is None:
            return
        with self._lock:
            self._pressed.discard(normalized)

    def _on_move(self, x: int, y: int) -> None:
        with self._lock:
            if self._last_x is not None and self._last_y is not None:
                self._mouse_dx += int(x - self._last_x)
                self._mouse_dy += int(y - self._last_y)
            self._last_x = x
            self._last_y = y

    def _on_click(self, _x: int, _y: int, button: mouse.Button, pressed: bool) -> None:
        with self._lock:
            if button == mouse.Button.left:
                self._mouse_lmb = pressed
            elif button == mouse.Button.right:
                self._mouse_rmb = pressed

    def _on_scroll(self, _x: int, _y: int, _dx: int, dy: int) -> None:
        with self._lock:
            self._wheel += int(dy)

    def sample(self) -> ActionSample:
        with self._lock:
            keys_vector = [1 if key in self._pressed else 0 for key in self.KEY_ORDER]
            sample = ActionSample(
                keys=keys_vector,
                mouse_dx=self._mouse_dx,
                mouse_dy=self._mouse_dy,
                mouse_lmb=self._mouse_lmb,
                mouse_rmb=self._mouse_rmb,
                wheel=max(-127, min(127, self._wheel)),
                weapon_slot=self._weapon_slot,
            )
            self._mouse_dx = 0
            self._mouse_dy = 0
            self._wheel = 0
            return sample
